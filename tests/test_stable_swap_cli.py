import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.desktop.stable_runtime_swap import StableRuntimeSwap, fingerprint_tree
from app.desktop.stable_swap_cli import apply, remove_known_runtime
from app.desktop.stable_runtime_swap import _tree_entries


class StableSwapCliTests(TestCase):
    def test_inventory_pending_and_cleanup_divergence(self):
        class Interrupted(BaseException):
            pass

        with TemporaryDirectory() as directory:
            local = Path(directory)
            root = local / "Programs" / "GuildIdleManagerStable"
            active = root / "runtime"
            active.mkdir(parents=True)
            (active / "old").write_text("old")
            marker = root / ".gim-desktop-install.json"
            marker.write_text('{"product":"org.guildidlemanager.desktop","channel":"stable","version":"1.0.0"}')
            (root / "runtime-inventory.json").write_text(json.dumps(_tree_entries(active)))
            source = local / "payload"
            source.mkdir()
            (source / "new").write_text("new")
            temp = local / "temp"
            staging = temp / "gim-release-update-fixture"
            staging.mkdir(parents=True)
            receipt = staging / (".setup-result-" + "b" * 32 + ".txt")
            env = {"LOCALAPPDATA": str(local), "TEMP": str(temp), "GIM_SETUP_RESULT": str(receipt),
                   "GIM_SETUP_EXPECTED_LOCALAPPDATA": str(local)}
            real_publish = StableRuntimeSwap._publish

            def interrupt(transaction, destination, content):
                real_publish(transaction, destination, content)
                if destination.name == "runtime-inventory.next":
                    raise Interrupted()

            real_cleanup = StableRuntimeSwap.cleanup

            def divergent_cleanup(transaction):
                (transaction.backup / "unknown").write_text("preserve")
                real_cleanup(transaction)

            with patch.dict(os.environ, env):
                with patch.object(StableRuntimeSwap, "_publish", interrupt):
                    with self.assertRaises(Interrupted):
                        apply("1.0.1", fingerprint_tree(source), source)
                self.assertTrue((root / "runtime-inventory.next").exists())
                self.assertFalse(receipt.exists())
                with patch.object(StableRuntimeSwap, "cleanup", divergent_cleanup):
                    apply("1.0.1", fingerprint_tree(source), source)
                self.assertFalse((root / "runtime-inventory.next").exists())
                self.assertEqual(json.loads(marker.read_text())["version"], "1.0.1")
                self.assertEqual(receipt.read_text(), f"SUCCESS|1.0.1|{root}|{local}")
                self.assertEqual((root / "runtime.backup" / "unknown").read_text(), "preserve")
                self.assertTrue((root / "runtime-upgrade.identity.json").exists())

    def test_uninstall_only_matching_inventory_files(self):
        with TemporaryDirectory() as directory:
            transaction = StableRuntimeSwap(Path(directory))
            transaction.active.mkdir()
            (transaction.active / "known").write_text("original")
            (transaction.active / "changed").write_text("original")
            inventory = json.dumps(_tree_entries(transaction.active))
            (transaction.active / "changed").write_text("changed")
            (transaction.active / "unknown").write_text("unknown")
            remove_known_runtime(transaction, inventory)
            self.assertFalse((transaction.active / "known").exists())
            self.assertEqual((transaction.active / "changed").read_text(), "changed")
            self.assertEqual((transaction.active / "unknown").read_text(), "unknown")

    def test_interrupted_after_commit_finishes_cleanup_on_next_upgrade(self):
        class Interrupted(BaseException):
            pass

        with TemporaryDirectory() as directory:
            local = Path(directory)
            root = local / "Programs" / "GuildIdleManagerStable"
            active = root / "runtime"
            active.mkdir(parents=True)
            (active / "old").write_text("old")
            marker = root / ".gim-desktop-install.json"
            marker.write_text('{"product":"org.guildidlemanager.desktop","channel":"stable","version":"1.0.0"}')
            source = local / "payload"
            source.mkdir()
            (source / "new").write_text("new")
            env = {"LOCALAPPDATA": str(local), "GIM_SETUP_RESULT": "", "GIM_SETUP_EXPECTED_LOCALAPPDATA": ""}
            with patch.dict(os.environ, env):
                with patch.object(StableRuntimeSwap, "cleanup", side_effect=Interrupted):
                    with self.assertRaises(Interrupted):
                        apply("1.0.1", fingerprint_tree(source), source)
                self.assertTrue((root / "runtime.backup" / "old").is_file())
                self.assertEqual(json.loads(marker.read_text())["version"], "1.0.1")
                (source / "new").write_text("next")
                apply("1.0.2", fingerprint_tree(source), source)
                self.assertFalse((root / "runtime.backup").exists())
                self.assertEqual(json.loads(marker.read_text())["version"], "1.0.2")
                self.assertEqual((active / "new").read_text(), "next")

    def test_interrupted_marker_publication_recovers_on_retry(self):
        from app.desktop import stable_swap_cli

        class Interrupted(BaseException):
            pass

        with TemporaryDirectory() as directory:
            local = Path(directory)
            root = local / "Programs" / "GuildIdleManagerStable"
            active = root / "runtime"
            active.mkdir(parents=True)
            (active / "old").write_text("old")
            marker = root / ".gim-desktop-install.json"
            marker.write_text('{"product":"org.guildidlemanager.desktop","channel":"stable","version":"1.0.0"}')
            source = local / "payload"
            source.mkdir()
            (source / "new").write_text("new")
            original = stable_swap_cli._replace_marker

            def interrupt(transaction, destination, content):
                original(transaction, destination, content)
                raise Interrupted()

            env = {"LOCALAPPDATA": str(local), "GIM_SETUP_RESULT": "", "GIM_SETUP_EXPECTED_LOCALAPPDATA": ""}
            with patch.dict(os.environ, env):
                with patch.object(stable_swap_cli, "_replace_marker", interrupt):
                    with self.assertRaises(Interrupted):
                        apply("1.0.1", fingerprint_tree(source), source)
                self.assertEqual(json.loads(marker.read_text())["version"], "1.0.1")
                self.assertTrue((root / "runtime.backup" / "old").is_file())
                apply("1.0.1", fingerprint_tree(source), source)
                self.assertEqual(json.loads(marker.read_text())["version"], "1.0.1")
                self.assertFalse((root / "runtime.backup").exists())
                self.assertTrue((active / "new").is_file())

    def test_receipt_failure_then_two_successive_upgrades(self):
        with TemporaryDirectory() as directory:
            local = Path(directory)
            root = local / "Programs" / "GuildIdleManagerStable"
            active = root / "runtime"
            active.mkdir(parents=True)
            (active / "old").write_text("old")
            marker = root / ".gim-desktop-install.json"
            marker.write_text('{"product":"org.guildidlemanager.desktop","channel":"stable","version":"1.0.0"}')
            temp = local / "temp"
            staging = temp / "gim-release-update-fixture"
            staging.mkdir(parents=True)
            receipt = staging / (".setup-result-" + "a" * 32 + ".txt")
            env = {"LOCALAPPDATA": str(local), "TEMP": str(temp), "GIM_SETUP_RESULT": str(receipt),
                   "GIM_SETUP_EXPECTED_LOCALAPPDATA": str(local)}
            source = local / "payload"
            source.mkdir()
            (source / "new").write_text("new")
            real_publish = StableRuntimeSwap._publish

            def fail_receipt(transaction, destination, content):
                if destination == receipt:
                    raise PermissionError("fixture")
                return real_publish(transaction, destination, content)

            with patch.dict(os.environ, env):
                with patch.object(StableRuntimeSwap, "_publish", fail_receipt):
                    with self.assertRaises(PermissionError):
                        apply("1.0.1", fingerprint_tree(source), source)
                self.assertTrue((active / "old").exists())
                self.assertEqual(json.loads(marker.read_text())["version"], "1.0.0")
                apply("1.0.1", fingerprint_tree(source), source)
                self.assertIn("SUCCESS|1.0.1|", receipt.read_text())
                receipt.unlink()
                (source / "new").write_text("newer")
                apply("1.0.2", fingerprint_tree(source), source)
                self.assertIn("SUCCESS|1.0.2|", receipt.read_text())
                self.assertFalse((active / "old").exists())
                self.assertEqual((active / "new").read_text(), "newer")
                self.assertFalse((root / "runtime-upgrade.identity.json").exists())
