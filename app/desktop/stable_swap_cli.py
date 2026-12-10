"""Standalone entry point invoked by the signed stable Setup."""

import argparse
import json
import msvcrt
import os
import re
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
    if _attributes(transaction.journal) is not None:
        if _attributes(transaction.committed) is not None:
            raise ValueError("Atualização confirmada pendente de inspeção.")
        transaction.rollback()
    if version_tuple(version) <= version_tuple(identity["version"]):
        raise ValueError("A atualização exige uma versão superior.")
    if _attributes(transaction.next) is not None:
        if fingerprint_tree(transaction.next) != expected:
            raise ValueError("Árvore preparada anteriormente diverge.")
    else:
        import shutil

        shutil.copytree(source, transaction.next)
    transaction.begin(expected)
    old_marker = marker.read_text(encoding="utf-8")
    marker_pending = transaction.root / "runtime-marker.next"
    try:
        identity["version"] = version
        transaction._publish(marker_pending, json.dumps(identity, separators=(",", ":")))
        marker_pending.replace(marker)
        transaction.commit()
        if result is not None:
            transaction._publish(result, f"SUCCESS|{version}|{transaction.root}|{local}")
        transaction.cleanup()
    except Exception:
        if _attributes(transaction.committed) is None:
            transaction.rollback()
            transaction._publish(marker_pending.with_suffix(".restore"), old_marker)
            marker_pending.with_suffix(".restore").replace(marker)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--fingerprint", required=True)
    parser.add_argument("--payload", required=True, type=Path)
    args = parser.parse_args()
    apply(args.version, args.fingerprint, args.payload)
