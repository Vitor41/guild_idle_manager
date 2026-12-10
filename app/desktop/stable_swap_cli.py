"""Standalone entry point invoked by the signed stable Setup."""

import argparse
import hashlib
import json
import msvcrt
import os
import re
import shutil
import winreg
from pathlib import Path

from app.desktop.stable_runtime_swap import StableRuntimeSwap, _attributes, _tree_entries, fingerprint_tree


def _inventory(transaction):
    return transaction.root / "runtime-inventory.json"


def _read_inventory(transaction):
    path = _inventory(transaction)
    if _attributes(path) is None:
        return None
    return path.read_text(encoding="utf-8")


def _write_inventory(transaction, content):
    path = _inventory(transaction)
    pending = path.with_suffix(".next")
    if _attributes(pending) is None:
        transaction._publish(pending, content)
    if pending.read_text(encoding="utf-8") != content:
        raise ValueError("Inventário intermediário divergente.")
    pending.replace(path)


def remove_known_runtime(transaction, inventory):
    """Only remove paths observed in the runtime and matching the inventory."""
    known = {tuple(entry) for entry in json.loads(inventory)}
    entries = _tree_entries(transaction.active) or []
    for entry in reversed(entries):
        if entry not in known:
            continue
        kind, name, *digest = entry
        path = transaction.active / name
        for parent in path.parents:
            if parent == transaction.root:
                break
            _attributes(parent)
        _attributes(path)
        if kind == "file":
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest[0]:
                    continue
            path.unlink()
        else:
            try:
                path.rmdir()
            except OSError:
                if not any(path.iterdir()):
                    raise
    try:
        transaction.active.rmdir()
    except OSError:
        if not any(transaction.active.iterdir()):
            raise


def version_tuple(value: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", value):
        raise ValueError("Versão stable inválida.")
    return tuple(map(int, value.split(".")))


def apply(version: str, expected: str, source: Path, app_id: str | None = None) -> None:
    local = Path(os.environ["LOCALAPPDATA"]).absolute()
    root = local / "Programs" / "GuildIdleManagerStable"
    transaction = StableRuntimeSwap(root)
    marker = root / ".gim-desktop-install.json"
    lock = root / ".runtime-upgrade.lock"
    _attributes(lock)
    with lock.open("a+b") as stream:
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        _apply_locked(transaction, marker, version, expected, source, local, app_id)


def _registration(transaction, app_id):
    if app_id is None:
        return None
    if not re.fullmatch(r"org\.guildidlemanager\.[a-zA-Z0-9.-]+", app_id):
        raise ValueError("Identidade do registro inválida.")
    key = "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\" + app_id + "_is1"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
        location, _ = winreg.QueryValueEx(handle, "InstallLocation")
        uninstall, _ = winreg.QueryValueEx(handle, "UninstallString")
        if Path(location).resolve() != transaction.root.resolve() or uninstall.strip('"').casefold() != str(transaction.root / "unins000.exe").casefold():
            raise ValueError("Registro de desinstalação divergente.")
    return key


def _set_registration(transaction, app_id, version):
    key = _registration(transaction, app_id)
    if key:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as handle:
            winreg.SetValueEx(handle, "DisplayVersion", 0, winreg.REG_SZ, version)


def _apply_locked(transaction, marker, version, expected, source, local, app_id):
    _attributes(marker)
    metadata = transaction.root / "runtime-upgrade.identity.json"
    recovering = _attributes(metadata) is not None
    _recover_identity(transaction, marker, metadata, app_id)
    identity = json.loads(marker.read_text(encoding="utf-8"))
    if identity.get("product") != "org.guildidlemanager.desktop" or identity.get("channel") != "stable":
        raise ValueError("Identidade da instalação stable inválida.")
    _registration(transaction, app_id)
    if fingerprint_tree(source) != expected:
        raise ValueError("Payload preparado não corresponde ao manifesto.")
    receipt = os.environ.get("GIM_SETUP_RESULT")
    result = Path(receipt) if receipt else None
    if result is not None:
        if (os.path.normcase(os.environ.get("GIM_SETUP_EXPECTED_LOCALAPPDATA", "")) != os.path.normcase(str(local))
                or not result.is_absolute() or not re.fullmatch(r"\.setup-result-[a-fA-F0-9]{32}\.txt", result.name)
                or result.parent.parent != Path(os.environ["TEMP"]).absolute()):
            raise ValueError("Destino do recibo inválido.")
        for path in (result.parent, *result.parent.parents):
            if _attributes(path) is None:
                raise ValueError("Pasta do recibo indisponível.")
        if _attributes(result) is not None:
            raise ValueError("Recibo já existe.")
    if recovering and version == identity["version"] and fingerprint_tree(transaction.active) == expected:
        if result is not None:
            transaction._publish(result, f"SUCCESS|{version}|{transaction.root}|{local}")
        return
    if version_tuple(version) <= version_tuple(identity["version"]):
        raise ValueError("A atualização exige uma versão superior.")
    if _attributes(transaction.next) is not None:
        if fingerprint_tree(transaction.next) != expected:
            raise ValueError("Árvore preparada anteriormente diverge.")
    else:
        shutil.copytree(source, transaction.next)
    old_marker = marker.read_text(encoding="utf-8")
    old_inventory = _read_inventory(transaction)
    new_inventory = json.dumps(_tree_entries(transaction.next))
    identity["version"] = version
    new_marker = json.dumps(identity, separators=(",", ":"))
    transaction._publish(metadata, json.dumps({
        "old_marker": old_marker, "new_marker": new_marker,
        "old": fingerprint_tree(transaction.active), "new": expected,
        "app_id": app_id,
        "old_inventory": old_inventory, "new_inventory": new_inventory,
    }))
    try:
        transaction.begin(expected)
        _replace_marker(transaction, marker, new_marker)
        _write_inventory(transaction, new_inventory)
        _set_registration(transaction, app_id, version)
        if result is not None:
            transaction._publish(result, f"SUCCESS|{version}|{transaction.root}|{local}")
        transaction.commit()
    except Exception:
        _recover_identity(transaction, marker, metadata, app_id)
        raise
    _recover_identity(transaction, marker, metadata, app_id, defer_cleanup_failure=True)


def _replace_marker(transaction, marker: Path, content: str) -> None:
    pending = transaction.root / "runtime-marker.next"
    if _attributes(pending) is None:
        transaction._publish(pending, content)
    if pending.read_text(encoding="utf-8") != content:
        raise ValueError("Marcador intermediário divergente.")
    pending.replace(marker)


def _recover_identity(transaction, marker: Path, metadata: Path, app_id, *, defer_cleanup_failure=False) -> None:
    if _attributes(metadata) is None:
        if any(_attributes(path) is not None for path in (
            transaction.journal, transaction.committed, transaction.backup, transaction.cleanup_manifest,
        )):
            raise ValueError("Atualização pendente sem registro de identidade.")
        return
    record = json.loads(metadata.read_text(encoding="utf-8"))
    if record.get("app_id") != app_id:
        raise ValueError("Registro da transação divergente.")
    _registration(transaction, app_id)
    current = marker.read_text(encoding="utf-8")
    if current not in (record["old_marker"], record["new_marker"]):
        raise ValueError("Identidade da instalação diverge da transação.")
    inventory_pending = _inventory(transaction).with_suffix(".next")
    pending_exists = _attributes(inventory_pending) is not None
    if pending_exists:
        if inventory_pending.read_text(encoding="utf-8") not in (record["old_inventory"], record["new_inventory"]):
            raise ValueError("Inventário intermediário diverge da transação.")
    acknowledged = False
    if _attributes(transaction.journal) is not None:
        journal = transaction._read()
        if (journal["old"], journal["new"]) != (record["old"], record["new"]):
            raise ValueError("Journal e identidade da transação divergem.")
        acknowledged = transaction._confirmed(journal)
        if acknowledged:
            if current != record["new_marker"]:
                raise ValueError("Marcador confirmado diverge da atualização.")
            if _read_inventory(transaction) != record["new_inventory"]:
                raise ValueError("Inventário confirmado divergente.")
            _set_registration(transaction, app_id, json.loads(record["new_marker"])["version"])
            if pending_exists:
                inventory_pending.unlink()
            try:
                transaction.cleanup()
            except (OSError, ValueError) as error:
                if not defer_cleanup_failure:
                    raise
                print(f"Atualização confirmada; limpeza pendente: {error}")
                return
            transaction.journal.unlink()
        else:
            transaction.rollback()
    elif fingerprint_tree(transaction.active) == record["new"]:
        acknowledged = current == record["new_marker"] and _attributes(transaction.backup) is None
        if not acknowledged:
            raise ValueError("Não foi possível provar o encerramento da atualização.")
    if not acknowledged:
        if fingerprint_tree(transaction.active) != record["old"]:
            raise ValueError("Não foi possível provar a restauração da versão anterior.")
        pending = transaction.root / "runtime-marker.next"
        if _attributes(pending) is not None:
            if pending.read_text(encoding="utf-8") not in (record["old_marker"], record["new_marker"]):
                raise ValueError("Marcador intermediário divergente.")
            pending.unlink()
        if current != record["old_marker"]:
            _replace_marker(transaction, marker, record["old_marker"])
        _set_registration(transaction, app_id, json.loads(record["old_marker"])["version"])
        current_inventory = _read_inventory(transaction)
        if current_inventory not in (record["old_inventory"], record["new_inventory"]):
            raise ValueError("Inventário instalado divergente.")
        if pending_exists:
            inventory_pending.unlink()
        if record["old_inventory"] is None:
            _inventory(transaction).unlink(missing_ok=True)
        else:
            _write_inventory(transaction, record["old_inventory"])
    else:
        if _read_inventory(transaction) != record["new_inventory"]:
            raise ValueError("Inventário confirmado divergente.")
        _set_registration(transaction, app_id, json.loads(record["new_marker"])["version"])
        transaction.committed.unlink(missing_ok=True)
        transaction.cleanup_manifest.unlink(missing_ok=True)
    metadata.unlink()


def uninstall(app_id: str) -> None:
    root = Path(os.environ["LOCALAPPDATA"]).absolute() / "Programs" / "GuildIdleManagerStable"
    transaction = StableRuntimeSwap(root)
    marker = root / ".gim-desktop-install.json"
    _attributes(marker)
    identity = json.loads(marker.read_text(encoding="utf-8"))
    if identity.get("product") != "org.guildidlemanager.desktop" or identity.get("channel") != "stable":
        raise ValueError("Identidade stable inválida.")
    _registration(transaction, app_id)
    if any(_attributes(path) is not None for path in (
        transaction.journal, transaction.backup, transaction.next, transaction.committed,
        transaction.cleanup_manifest, root / "runtime-upgrade.identity.json",
    )):
        raise ValueError("Atualização pendente.")
    inventory = _read_inventory(transaction)
    if inventory is not None:
        remove_known_runtime(transaction, inventory)
        _inventory(transaction).unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version")
    parser.add_argument("--fingerprint")
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--app-id", required=True)
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    if args.uninstall:
        uninstall(args.app_id)
    elif args.version and args.fingerprint and args.payload:
        apply(args.version, args.fingerprint, args.payload, args.app_id)
    else:
        parser.error("Argumentos de atualização incompletos.")
