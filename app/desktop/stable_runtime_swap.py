"""Recoverable exchange of two verified runtime trees under a fixed install root."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path


def _attributes(path: Path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError(f"Caminho redirecionado: {path}")
    return info


def fingerprint_tree(root: Path) -> str | None:
    info = _attributes(root)
    if info is None:
        return None
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"Árvore inválida: {root}")
    digest = hashlib.sha256()

    def visit(directory: Path) -> None:
        for entry in sorted(directory.iterdir()):
            metadata = _attributes(entry)
            name = entry.relative_to(root).as_posix()
            if stat.S_ISDIR(metadata.st_mode):
                digest.update(json.dumps(["directory", name]).encode() + b"\n")
                visit(entry)
            elif stat.S_ISREG(metadata.st_mode):
                with entry.open("rb") as stream:
                    digest.update(json.dumps(["file", name, hashlib.file_digest(stream, "sha256").hexdigest()]).encode() + b"\n")
            else:
                raise ValueError(f"Entrada inválida: {entry}")

    visit(root)
    return digest.hexdigest()


class StableRuntimeSwap:
    """Caller must hold the exclusive update lock for the entire operation."""

    def __init__(self, root: Path):
        self.root = root.absolute()
        for path in (self.root, *self.root.parents):
            info = _attributes(path)
            if info is None or not stat.S_ISDIR(info.st_mode):
                raise ValueError(f"Raiz de instalação inválida: {path}")
        self.active = self.root / "runtime"
        self.next = self.root / "runtime.next"
        self.backup = self.root / "runtime.backup"
        self.journal = self.root / "runtime-upgrade.json"
        self.committed = self.root / "runtime-upgrade.committed"

    def _read(self) -> dict:
        info = _attributes(self.journal)
        if info is None or not stat.S_ISREG(info.st_mode):
            raise ValueError("Journal de atualização indisponível.")
        data = json.loads(self.journal.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.keys() != {"root", "old", "new"} or data["root"] != str(self.root):
            raise ValueError("Journal de atualização inválido.")
        for digest in (data["old"], data["new"]):
            if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("Fingerprint inválido no journal.")
        if data["old"] == data["new"]:
            raise ValueError("Árvores de atualização indistinguíveis.")
        return data

    def begin(self, expected_new: str) -> None:
        old = fingerprint_tree(self.active)
        if old is None or old == expected_new or fingerprint_tree(self.next) != expected_new:
            raise ValueError("Árvore preparada não corresponde à atualização.")
        if _attributes(self.backup) is not None or _attributes(self.committed) is not None:
            raise ValueError("Backup anterior precisa ser recuperado.")
        with self.journal.open("x", encoding="utf-8") as stream:
            json.dump({"root": str(self.root), "old": old, "new": expected_new}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        self.active.rename(self.backup)
        self.next.rename(self.active)

    def rollback(self) -> None:
        if _attributes(self.committed) is not None:
            raise ValueError("A atualização já foi confirmada.")
        data = self._read()
        old, new = data["old"], data["new"]
        layout = tuple(fingerprint_tree(path) for path in (self.active, self.next, self.backup))
        if layout == (new, None, old):
            self.active.rename(self.next)
            layout = (None, new, old)
        if layout == (None, new, old):
            self.backup.rename(self.active)
            layout = (old, new, None)
        if layout != (old, new, None):
            raise ValueError("Árvores divergentes. Atualização preservada para recuperação.")
        self.journal.unlink()

    def commit(self) -> None:
        """Record confirmation only after the caller has proved the new runtime."""
        data = self._read()
        layout = tuple(fingerprint_tree(path) for path in (self.active, self.next, self.backup))
        if layout != (data["new"], None, data["old"]):
            raise ValueError("Não foi possível confirmar a árvore instalada.")
        # Empty marker created exclusively: existence is the atomic phase bit.
        # It has no partially written contents for a recovery run to interpret.
        with self.committed.open("xb") as stream:
            os.fsync(stream.fileno())

    def committed_layout(self) -> tuple[Path, Path | None]:
        """Return verified paths for cleanup without deleting either tree."""
        data = self._read()
        marker = _attributes(self.committed)
        if marker is None or not stat.S_ISREG(marker.st_mode) or marker.st_size != 0:
            raise ValueError("Confirmação de atualização inválida.")
        active, prepared, backup = (
            fingerprint_tree(path) for path in (self.active, self.next, self.backup)
        )
        if active != data["new"] or prepared is not None or backup not in (None, data["old"]):
            raise ValueError("Árvores divergentes após confirmação. Nenhum arquivo foi removido.")
        return self.active, self.backup if backup else None
