from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.desktop.stable_runtime_swap import StableRuntimeSwap, fingerprint_tree


class StableRuntimeSwapTests(TestCase):
    def test_cleanup_preserves_active_and_external_sentinels(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            transaction = StableRuntimeSwap(root)
            transaction.active.mkdir()
            transaction.next.mkdir()
            (transaction.active / "old-only").write_text("old")
            (transaction.next / "new-only").write_text("new")
            (root / "save-sentinel").write_text("save")
            transaction.begin(fingerprint_tree(transaction.next))
            transaction.commit()
            transaction.cleanup()
            transaction.cleanup()
            self.assertTrue((transaction.active / "new-only").exists())
            self.assertFalse(transaction.backup.exists())
            self.assertEqual((root / "save-sentinel").read_text(), "save")

    def test_cleanup_resumes_after_partial_deletion_but_rejects_unknown_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            transaction = StableRuntimeSwap(root)
            transaction.active.mkdir()
            transaction.next.mkdir()
            (transaction.active / "old-a").write_text("old a")
            (transaction.active / "old-b").write_text("old b")
            (transaction.next / "new-only").write_text("new")
            transaction.begin(fingerprint_tree(transaction.next))
            transaction.commit()

            original_unlink = Path.unlink

            def interrupted_delete(path, *args, **kwargs):
                if path == transaction.backup / "old-a":
                    raise OSError("interrupted")
                return original_unlink(path, *args, **kwargs)

            with patch.object(Path, "unlink", interrupted_delete):
                with self.assertRaises(OSError):
                    transaction.cleanup()
            self.assertTrue(transaction.cleanup_manifest.is_file())
            self.assertFalse((transaction.backup / "old-b").exists())
            unknown = transaction.backup / "unknown"
            unknown.write_text("do not remove")
            with self.assertRaisesRegex(ValueError, "Backup divergente"):
                StableRuntimeSwap(root).cleanup()
            self.assertEqual(unknown.read_text(), "do not remove")
            unknown.unlink()
            StableRuntimeSwap(root).cleanup()
            self.assertFalse(transaction.backup.exists())
            self.assertEqual((transaction.active / "new-only").read_text(), "new")

    def test_cleanup_does_not_delete_an_entry_added_after_verification(self):
        with TemporaryDirectory() as directory:
            transaction = StableRuntimeSwap(Path(directory))
            transaction.active.mkdir()
            transaction.next.mkdir()
            (transaction.active / "old").write_text("old")
            (transaction.next / "new").write_text("new")
            transaction.begin(fingerprint_tree(transaction.next))
            transaction.commit()
            unknown = transaction.backup / "added-during-cleanup"
            original_unlink = Path.unlink

            def insert_before_delete(path, *args, **kwargs):
                if path == transaction.backup / "old":
                    unknown.write_text("preserve")
                return original_unlink(path, *args, **kwargs)

            with patch.object(Path, "unlink", insert_before_delete):
                with self.assertRaises(OSError):
                    transaction.cleanup()
            self.assertEqual(unknown.read_text(), "preserve")
            self.assertEqual((transaction.active / "new").read_text(), "new")

    def test_commit_keeps_verified_backup_and_rejects_divergence(self):
        with TemporaryDirectory() as directory:
            transaction = StableRuntimeSwap(Path(directory))
            transaction.active.mkdir()
            transaction.next.mkdir()
            (transaction.active / "old").write_text("old")
            (transaction.next / "new").write_text("new")
            transaction.begin(fingerprint_tree(transaction.next))
            transaction.commit()
            resumed = StableRuntimeSwap(Path(directory))
            self.assertEqual(resumed.committed_layout(), (transaction.active, transaction.backup))
            with self.assertRaises(ValueError):
                resumed.rollback()
            (transaction.backup / "old").write_text("different")
            with self.assertRaises(ValueError):
                resumed.committed_layout()
            self.assertEqual((transaction.backup / "old").read_text(), "different")

    def test_rollback_after_each_rename_boundary(self):
        for stop_at in (2, 3, 4):
            with self.subTest(stop_at=stop_at), TemporaryDirectory() as directory:
                root = Path(directory)
                transaction = StableRuntimeSwap(root)
                transaction.active.mkdir()
                transaction.next.mkdir()
                (transaction.active / "old-only").write_text("old")
                (transaction.next / "new-only").write_text("new")
                old = fingerprint_tree(transaction.active)
                new = fingerprint_tree(transaction.next)
                original = Path.rename
                calls = 0

                def rename(path, target):
                    nonlocal calls
                    calls += 1
                    if calls == stop_at:
                        raise OSError("interrupted")
                    return original(path, target)

                with patch.object(Path, "rename", rename):
                    if stop_at < 4:
                        with self.assertRaises(OSError):
                            transaction.begin(new)
                    else:
                        transaction.begin(new)
                        self.assertFalse((transaction.active / "old-only").exists())
                StableRuntimeSwap(root).rollback()
                self.assertEqual(fingerprint_tree(transaction.active), old)
                self.assertEqual(fingerprint_tree(transaction.next), new)
                self.assertFalse(transaction.backup.exists())
                self.assertFalse(transaction.journal.exists())

    def test_truncated_commit_does_not_prevent_rollback(self):
        with TemporaryDirectory() as directory:
            transaction = StableRuntimeSwap(Path(directory))
            transaction.active.mkdir()
            transaction.next.mkdir()
            (transaction.active / "old").write_text("old")
            (transaction.next / "new").write_text("new")
            transaction.begin(fingerprint_tree(transaction.next))
            transaction.committed.write_text("abc")
            with self.assertRaises(ValueError):
                transaction.committed_layout()
            transaction.rollback()
            self.assertTrue((transaction.active / "old").is_file())
            self.assertFalse(transaction.committed.exists())
            transaction.begin(fingerprint_tree(transaction.next))
            self.assertTrue((transaction.active / "new").is_file())

    def test_divergent_active_tree_is_preserved(self):
        with TemporaryDirectory() as directory:
            transaction = StableRuntimeSwap(Path(directory))
            transaction.active.mkdir()
            transaction.next.mkdir()
            (transaction.next / "new").write_text("expected")
            transaction.begin(fingerprint_tree(transaction.next))
            (transaction.active / "new").write_text("unexpected")
            with self.assertRaises(ValueError):
                transaction.rollback()
            self.assertEqual((transaction.active / "new").read_text(), "unexpected")
            self.assertTrue(transaction.backup.is_dir())
