import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.desktop import paths


class DesktopChannelPathsTests(unittest.TestCase):
    def test_stable_runtime_resolves_marker_at_install_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Programs" / "GuildIdleManagerStable"
            runtime = root / "runtime"
            app = runtime / "_internal" / "app"
            (app / "data").mkdir(parents=True)
            (app / "data" / "gim-release-config.json").write_text('{"channel":"stable"}')
            (root / ".gim-desktop-install.json").write_text(
                '{"product":"org.guildidlemanager.desktop","channel":"stable"}'
            )
            with patch.object(paths, "__file__", str(app / "desktop" / "paths.py")), patch.object(
                paths.sys, "frozen", True, create=True
            ), patch.object(paths.sys, "executable", str(runtime / "GuildIdleManager.exe")):
                self.assertEqual(paths.desktop_install_root(Path(paths.sys.executable)), root)
                self.assertEqual(paths.desktop_data_folder(), "GuildIdleManagerStable")

    def test_installed_channel_must_match_marker_and_stable_never_falls_back(self):
        cases = [
            ("GuildIdleManagerStable", "stable", "stable", "GuildIdleManagerStable"),
            ("GuildIdleManagerStable", None, "stable", None),
            ("GuildIdleManagerStable", "stable", None, None),
            ("GuildIdleManagerStable", "DEV", "stable", None),
            ("GuildIdleManager", "stable", "DEV", None),
            ("GuildIdleManager", None, "DEV", "GuildIdleManager"),
            ("GuildIdleManager", None, None, None),
        ]
        for folder, channel, marker, expected in cases:
            with self.subTest(folder=folder, channel=channel, marker=marker), tempfile.TemporaryDirectory() as tmp:
                install = Path(tmp) / "Programs" / folder
                app = install / "_internal" / "app"
                (app / "data").mkdir(parents=True)
                if channel:
                    (app / "data" / "gim-release-config.json").write_text(json.dumps({"channel": channel}))
                if marker:
                    (install / ".gim-desktop-install.json").write_text(json.dumps({
                        "channel": marker, "product": "org.guildidlemanager.desktop",
                    }))
                with patch.object(paths, "__file__", str(app / "desktop" / "paths.py")), patch.object(
                    paths.sys, "frozen", True, create=True
                ), patch.object(paths.sys, "executable", str(install / "GuildIdleManager.exe")):
                    if expected is None:
                        with self.assertRaises(RuntimeError):
                            paths.desktop_data_folder()
                    else:
                        self.assertEqual(paths.desktop_data_folder(), expected)
