"""Standalone entry point invoked by the signed stable Setup."""

import argparse
import json
import msvcrt
import os
import re
import shutil
from pathlib import Path

from app.desktop.stable_runtime_swap import StableRuntimeSwap, _attributes, fingerprint_tree


def version_tuple(value: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", value):
        raise ValueError("Versão stable inválida.")
    return tuple(map(int, value.split(".")))


def apply(version: str, expected: str, source: Path) -> None:
    local = Path(os.environ["LOCALAPPDATA"]).absolute()
    root = local / "Programs" / "GuildIdleManagerStable"
    transaction = StableRuntimeSwap(root)
    marker = root / ".gim-desktop-install.json"
    lock = root / ".runtime-upgrade.lock"
    _attributes(lock)
    with lock.open("a+b") as stream:
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        _apply_locked(transaction, marker, version, expected, source, local)


def _apply_locked(transaction, marker, version, expected, source, local):
    _attributes(marker)
    metadata = transaction.root / "runtime-upgrade.identity.json"
    _recover_identity(transaction, marker, metadata)
    identity = json.loads(marker.read_text(encoding="utf-8"))
    if identity.get("product") != "org.guildidlemanager.desktop" or identity.get("channel") != "stable":
        raise ValueError("Identidade da instalação stable inválida.")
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
    if version_tuple(version) <= version_tuple(identity["version"]):
        raise ValueError("A atualização exige uma versão superior.")
    if _attributes(transaction.next) is not None:
        if fingerprint_tree(transaction.next) != expected:
            raise ValueError("Árvore preparada anteriormente diverge.")
    else:
        shutil.copytree(source, transaction.next)
    old_marker = marker.read_text(encoding="utf-8")
    identity["version"] = version
    new_marker = json.dumps(identity, separators=(",", ":"))
    transaction._publish(metadata, json.dumps({
        "old_marker": old_marker, "new_marker": new_marker,
        "old": fingerprint_tree(transaction.active), "new": expected,
    }))
    try:
        transaction.begin(expected)
        _replace_marker(transaction, marker, new_marker)
        if result is not None:
            transaction._publish(result, f"SUCCESS|{version}|{transaction.root}|{local}")
        transaction.commit()
    except Exception:
        _recover_identity(transaction, marker, metadata)
        raise
    _recover_identity(transaction, marker, metadata)


def _replace_marker(transaction, marker: Path, content: str) -> None:
    pending = transaction.root / "runtime-marker.next"
    if _attributes(pending) is None:
        transaction._publish(pending, content)
    if pending.read_text(encoding="utf-8") != content:
        raise ValueError("Marcador intermediário divergente.")
    pending.replace(marker)


def _recover_identity(transaction, marker: Path, metadata: Path) -> None:
    if _attributes(metadata) is None:
        if any(_attributes(path) is not None for path in (
            transaction.journal, transaction.committed, transaction.backup, transaction.cleanup_manifest,
        )):
            raise ValueError("Atualização pendente sem registro de identidade.")
        return
    record = json.loads(metadata.read_text(encoding="utf-8"))
    current = marker.read_text(encoding="utf-8")
    if current not in (record["old_marker"], record["new_marker"]):
        raise ValueError("Identidade da instalação diverge da transação.")
    acknowledged = False
    if _attributes(transaction.journal) is not None:
        journal = transaction._read()
        if (journal["old"], journal["new"]) != (record["old"], record["new"]):
            raise ValueError("Journal e identidade da transação divergem.")
        acknowledged = transaction._confirmed(journal)
        if acknowledged:
            if current != record["new_marker"]:
                raise ValueError("Marcador confirmado diverge da atualização.")
            transaction.cleanup()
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
    else:
        transaction.committed.unlink(missing_ok=True)
        transaction.cleanup_manifest.unlink(missing_ok=True)
    metadata.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--fingerprint", required=True)
    parser.add_argument("--payload", required=True, type=Path)
    args = parser.parse_args()
    apply(args.version, args.fingerprint, args.payload)
