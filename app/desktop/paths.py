"""User-scoped directories for saves, backups, clock anchors, and logs."""

import os
import json
import sys
from pathlib import Path


def desktop_install_root(executable: Path) -> Path:
    directory = executable.resolve().parent
    if directory.name.casefold() == "runtime" and directory.parent.name.casefold() == "guildidlemanagerstable":
        return directory.parent
    return directory


def desktop_data_folder() -> str:
    if getattr(sys, "frozen", False):
        config = Path(__file__).resolve().parents[1] / "data" / "gim-release-config.json"
        install = desktop_install_root(Path(sys.executable))
        marker = install / ".gim-desktop-install.json"
        bundled = json.loads(config.read_text(encoding="utf-8")) if config.exists() else {}
        identity = json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else {}
        channel = bundled.get("channel")
        marked = identity.get("channel")
        installed = install.parent.name.casefold() == "programs" and install.name.casefold() in {
            "guildidlemanager", "guildidlemanagerstable",
        }
        stable = channel == "stable" or marked == "stable" or install.name.casefold() == "guildidlemanagerstable"
        if stable:
            if channel != "stable" or ((installed or marker.exists()) and (
                marked != "stable" or identity.get("product") != "org.guildidlemanager.desktop"
                or install.name.casefold() != "guildidlemanagerstable"
            )):
                raise RuntimeError("Identidade da instalação estável inválida.")
            return "GuildIdleManagerStable"
        if (installed and not marked) or (marked and identity.get("product") != "org.guildidlemanager.desktop") or (
            channel and marked and channel != marked
        ) or (installed and marked not in {"DEV", "beta"}):
            raise RuntimeError("Identidade da instalação desktop inválida.")
    return "GuildIdleManager"


def user_data_directory() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise RuntimeError("A pasta de dados local não está disponível. Não foi possível preparar os dados da campanha.")
    root = Path(local_app_data) / desktop_data_folder()
    checkout = Path(__file__).resolve().parents[2]
    if root.resolve() == checkout or checkout in root.resolve().parents:
        raise RuntimeError("A pasta de dados não pode ficar dentro da pasta do aplicativo.")
    return root


def user_log_directory() -> Path:
    path = user_data_directory() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path
