"""User-scoped directories for saves, backups, clock anchors, and logs."""

import os
import json
import sys
from pathlib import Path


def desktop_data_folder() -> str:
    if getattr(sys, "frozen", False):
        config = Path(__file__).resolve().parents[1] / "data" / "gim-release-config.json"
        try:
            if json.loads(config.read_text(encoding="utf-8")).get("channel") == "stable":
                return "GuildIdleManagerStable"
        except FileNotFoundError:
            pass  # Older DEV packages did not bundle this configuration.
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
