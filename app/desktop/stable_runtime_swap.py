"""Recoverable exchange of two verified runtime trees under a fixed install root."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path


def _attributes(path: Path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError(f"Caminho redirecionado: {path}")
    return info


def _tree_entries(root: Path) -> list[tuple[str, ...]] | None:
    info = _attributes(root)
    if info is None:
        return None
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"Árvore inválida: {root}")
    entries = []

    def visit(directory: Path) -> None:
        for entry in sorted(directory.iterdir()):
            metadata = _attributes(entry)
            name = entry.relative_to(root).as_posix()
            if stat.S_ISDIR(metadata.st_mode):
                entries.append(("directory", name))
                visit(entry)
            elif stat.S_ISREG(metadata.st_mode):
                with entry.open("rb") as stream:
                    entries.append(("file", name, hashlib.file_digest(stream, "sha256").hexdigest()))
            else:
                raise ValueError(f"Entrada inválida: {entry}")

    visit(root)
    return entries


def _fingerprint(entries: list[tuple[str, ...]]) -> str:
    digest = hashlib.sha256()
    for entry in entries:
        digest.update(json.dumps(entry).encode() + b"\n")
    return digest.hexdigest()


def fingerprint_tree(root: Path) -> str | None:
    entries = _tree_entries(root)
    return None if entries is None else _fingerprint(entries)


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
        self.cleanup_manifest = self.root / "runtime-upgrade.cleanup.json"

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

    def _publish(self, destination: Path, content: str) -> None:
        if _attributes(destination) is not None:
            raise ValueError("Já existe um registro desta atualização.")
        fd, temporary = tempfile.mkstemp(prefix=".runtime-upgrade-", dir=self.root)
        path = Path(temporary)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            path.rename(destination)
        finally:
            path.unlink(missing_ok=True)

    def _confirmed(self, data: dict) -> bool:
        marker = _attributes(self.committed)
        return marker is not None and stat.S_ISREG(marker.st_mode) and (
            self.committed.read_bytes() == data["new"].encode("ascii")
        )

    def begin(self, expected_new: str) -> None:
        old = fingerprint_tree(self.active)
        if old is None or old == expected_new or fingerprint_tree(self.next) != expected_new:
            raise ValueError("Árvore preparada não corresponde à atualização.")
        if any(_attributes(path) is not None for path in (self.backup, self.committed, self.cleanup_manifest)):
            raise ValueError("Backup anterior precisa ser recuperado.")
        self._publish(self.journal, json.dumps({"root": str(self.root), "old": old, "new": expected_new}))
        self.active.rename(self.backup)
        self.next.rename(self.active)

    def rollback(self) -> None:
        data = self._read()
        if self._confirmed(data):
            raise ValueError("A atualização já foi confirmada.")
        marker = _attributes(self.committed)
        if (marker is not None and not stat.S_ISREG(marker.st_mode)) or _attributes(self.cleanup_manifest) is not None:
            raise ValueError("Metadados inesperados de recuperação. Nenhum arquivo foi removido.")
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
        if marker is not None:
            self.committed.unlink()
        self.journal.unlink()

    def commit(self) -> None:
        """Record confirmation only after the caller has proved the new runtime."""
        data = self._read()
        layout = tuple(fingerprint_tree(path) for path in (self.active, self.next, self.backup))
        if layout != (data["new"], None, data["old"]):
            raise ValueError("Não foi possível confirmar a árvore instalada.")
        self._publish(self.committed, data["new"])

    def committed_layout(self) -> tuple[Path, Path | None]:
        """Return verified paths for cleanup without deleting either tree."""
        data = self._read()
        if not self._confirmed(data):
            raise ValueError("Confirmação de atualização inválida.")
        active, prepared, backup = (
            fingerprint_tree(path) for path in (self.active, self.next, self.backup)
        )
        if active != data["new"] or prepared is not None or backup not in (None, data["old"]):
            raise ValueError("Árvores divergentes após confirmação. Nenhum arquivo foi removido.")
        return self.active, self.backup if backup else None

    def cleanup(self) -> None:
        """Resume deletion only if every remaining entry matches the verified backup."""
        data = self._read()
        if not self._confirmed(data) or fingerprint_tree(self.active) != data["new"] or _attributes(self.next) is not None:
            raise ValueError("Estado inválido após confirmação. Nenhum arquivo foi removido.")
        remaining = _tree_entries(self.backup)
        manifest = _attributes(self.cleanup_manifest)
        if manifest is None:
            if remaining is None:
                return
            if _fingerprint(remaining) != data["old"]:
                raise ValueError("Backup divergente. Nenhum arquivo foi removido.")
            self._publish(self.cleanup_manifest, json.dumps(remaining))
        else:
            if not stat.S_ISREG(manifest.st_mode):
                raise ValueError("Registro de limpeza inválido.")
            entries = json.loads(self.cleanup_manifest.read_text(encoding="utf-8"))
            if not isinstance(entries, list) or any(
                not isinstance(entry, list) or any(not isinstance(field, str) for field in entry)
                for entry in entries
            ):
                raise ValueError("Registro de limpeza inválido.")
            previous = [tuple(entry) for entry in entries]
            if _fingerprint(previous) != data["old"] or not set(remaining or ()).issubset(previous):
                raise ValueError("Backup divergente. Nenhum arquivo foi removido.")
        if remaining is None:
            return
        # Never recursively remove entries that appeared after verification.
        for kind, name, *digest in reversed(remaining):
            path = self.backup / name
            for parent in path.parents:
                if parent == self.root:
                    break
                info = _attributes(parent)
                if info is not None and not stat.S_ISDIR(info.st_mode):
                    raise ValueError("Pasta do backup não é mais válida.")
            info = _attributes(path)
            if info is None:
                continue
            if kind == "directory" and stat.S_ISDIR(info.st_mode):
                path.rmdir()
            elif kind == "file" and stat.S_ISREG(info.st_mode):
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != digest[0]:
                        raise ValueError("Arquivo do backup mudou após verificação.")
                path.unlink()
            else:
                raise ValueError("Entrada do backup mudou após verificação.")
        self.backup.rmdir()
