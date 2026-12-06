"""M1 safety regressions, using only independent temporary directories."""
import json
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from synchub import engine as implementation
from synchub.cli import main
from synchub.engine import Engine, PLAN_MAX_AGE
from synchub.rclone import safe_text
from synchub.safety import Blocked, offline
from synchub.state import State


@unittest.skipUnless(os.name == "posix" and shutil.which("rclone"), "Requires local POSIX Rclone")
class CopyIntegrationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="sync-hub-test-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source"
        self.target = self.root / "target"
        self.source.mkdir()
        self.target.mkdir()
        self.state = State(self.root / "private-state")
        self.state.save_preset("source", self.source)
        self.state.save_preset("target", self.target)
        self.now = 42.0
        self.engine = Engine(self.state, clock=lambda: self.now)

    def preview(self):
        return self.engine.preview("source", "target")

    def assert_blocked(self, code, function, *args):
        with self.assertRaises(Blocked) as error:
            function(*args)
        self.assertEqual(error.exception.code, code)

    def test_rclone_quarantines_config_and_copies_unicode_without_shell(self):
        sentinel = self.root / "user-config"
        sentinel.write_text("sentinel")
        names = ("研究/Cafe\u0301 notes & '$.txt", "#raw\nline.txt")
        for name in names:
            item = self.source / name
            item.parent.mkdir(exist_ok=True)
            item.write_text("fixture")
        with patch.dict(os.environ, {"RCLONE_CONFIG": str(sentinel), "RCLONE_CONFIG_PASS": "fixture-secret"}):
            plan = self.preview()
            self.assertFalse(list(self.target.iterdir()))
            self.assertIn("--files-from0", plan["command"])
            self.assertIn("--dry-run", plan["command"])
            result = self.engine.run(plan["id"])
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["published"], 2)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["progress"]["bytes"], 14)
        self.assertEqual(sentinel.read_text(), "sentinel")
        self.assertNotIn("fixture-secret", self.state.log_path(result["id"]).read_text())
        for name in names:
            self.assertEqual((self.target / name).read_text(), "fixture")
        self.assert_blocked("spent_plan", self.engine.run, plan["id"])

    def test_conflict_blocks_whole_plan_and_retains_target(self):
        (self.target / "same").write_text("keep")
        (self.source / "same").write_text("incoming")
        (self.source / "new").write_text("also blocked")
        plan = self.preview()
        self.assertEqual(plan["conflicts"], ["same"])
        self.assert_blocked("target_conflict", self.engine.run, plan["id"])
        self.assertEqual((self.target / "same").read_text(), "keep")
        self.assertFalse((self.target / "new").exists())

    def test_source_changes_invalidate_preview_permanently(self):
        source = self.source / "fixture"
        source.write_text("initial")
        plan = self.preview()
        source.write_text("changed")
        self.assert_blocked("changed_plan", self.engine.run, plan["id"])
        self.assertFalse((self.target / "fixture").exists())
        source.write_text("initial")
        self.assert_blocked("spent_plan", self.engine.run, plan["id"])

    def test_same_size_same_mtime_different_contents_detected(self):
        source = self.source / "file"
        target = self.target / "file"
        source.write_text("abcd")
        target.write_text("wxyz")
        current = source.stat().st_mtime_ns
        os.utime(target, ns=(current, current))
        self.assertEqual(self.preview()["conflicts"], ["file"])

    def test_lock_and_preset_revision(self):
        with self.state.lock():
            self.assert_blocked("busy", self.preview)
        plan = self.preview()
        self.state.save_preset("target", self.target)
        self.assertEqual(self.state.preset("target")[1], 2)
        self.assert_blocked("changed_plan", self.engine.run, plan["id"])

    def test_replaced_or_unavailable_directories_block(self):
        self.target.rename(self.root / "previous-target")
        self.assert_blocked("unavailable_path", self.preview)
        self.target.mkdir()
        self.assert_blocked("changed_root", self.preview)

    def test_overlap_and_symbolic_links_block(self):
        child = self.source / "child"
        child.mkdir()
        self.state.save_preset("child", child)
        self.assert_blocked("overlapping_path", self.engine.preview, "source", "child")
        (self.source / "alias").symlink_to(self.target, target_is_directory=True)
        self.assert_blocked("linked_path", self.preview)

    def test_permission_error_blocks(self):
        self.source.chmod(0)
        try:
            if os.getuid() == 0:
                self.skipTest("Root bypasses fixture read permissions")
            self.assert_blocked("permission_denied", self.preview)
        finally:
            self.source.chmod(0o700)

    def test_credential_paths_and_default_exclusions(self):
        for name in (".git/config", ".ssh/id_rsa", ".stversions/a", "node_modules/x", "x.tmp"):
            path = self.source / name
            path.parent.mkdir(exist_ok=True)
            path.write_text("redacted fixture")
        self.assertTrue(self.preview()["empty_source"])
        (self.source / "unknown-name.txt").write_text("fixture\n-----BEGIN PRIVATE KEY-----\nmock")
        self.assert_blocked("protected_content", self.preview)

    def test_stop_retains_logs_and_leaves_target_unchanged(self):
        (self.source / "fixture").write_text("example")
        plan = self.preview()

        def interrupt(event):
            raise KeyboardInterrupt

        result = self.engine.run(plan["id"], on_event=interrupt)
        self.assertEqual(result["state"], "cancelled")
        self.assertFalse(list(self.target.iterdir()))
        self.assertTrue(self.state.log_path(result["id"]).read_text())

    def test_external_collision_during_publication_never_overwrites(self):
        (self.source / "fixture").write_text("incoming")
        plan = self.preview()
        publish = implementation.publish_file

        def introduce_collision(*args):
            (self.target / "fixture").write_text("external contents")
            return publish(*args)

        with patch("synchub.engine.publish_file", side_effect=introduce_collision):
            result = self.engine.run(plan["id"])
        self.assertEqual(result["code"], "changed_target")
        self.assertEqual(result["published"], 0)
        self.assertEqual((self.target / "fixture").read_text(), "external contents")

    def test_empty_scope_and_stale_run_recovery(self):
        plan = self.preview()
        run_id = str(uuid4())
        self.state.claim_run({"id": run_id, "plan_id": plan["id"], "started": 2, "state": "running"})
        fresh = self.preview()
        self.assertEqual(self.state.runs()[0]["state"], "interrupted")
        self.assertTrue(fresh["empty_source"])
        self.now += PLAN_MAX_AGE + 1
        self.assert_blocked("expired_plan", self.engine.run, fresh["id"])
        result = self.engine.run(self.preview()["id"])
        self.assertEqual(result["state"], "succeeded")
        self.assertIsNone(result["progress"])
        self.assertEqual(json.loads(self.state.log_path(result["id"]).read_text())["code"], "no_changes")

    def test_check_distinguishes_both_sides_and_preserves_contents(self):
        (self.source / "独有\n资料").write_text("left")
        (self.target / "target-only").write_text("right")
        (self.source / "differ").write_text("111")
        (self.target / "differ").write_text("222")
        for directory in (self.source, self.target):
            (directory / "same").write_text("matching")
        observed = self.engine.compare("source", "target")
        self.assertEqual("succeeded", observed["state"], observed)
        self.assertEqual(1, observed["exit_code"])
        self.assertEqual({
            "only_source": ["独有\n资料"], "only_target": ["target-only"],
            "different": ["differ"], "same": 1,
        }, observed["comparison"])
        self.assertEqual("222", (self.target / "differ").read_text())
        self.assertFalse((self.target / "独有\n资料").exists())

    def test_cli_writes_no_app_state_inside_registered_directory(self):
        proposed = self.source / "disallowed"
        args = ["--state", str(proposed), "preset-set", "source", str(self.source)]
        with patch("sys.stderr"):
            self.assertEqual(main(args), 2)
        self.assertFalse(proposed.exists())


class DetectionTest(unittest.TestCase):
    def test_metadata_only_placeholders(self):
        for flags in ({'st_flags': 0x40000000}, {'st_file_attributes': 0x400000}):
            self.assertTrue(offline(SimpleNamespace(**flags)))
        self.assertFalse(offline(SimpleNamespace()))

    def test_secrets_redacted_and_original_text_preserved(self):
        self.assertEqual(safe_text('复制 complete'), '复制 complete')
        self.assertEqual(safe_text('Authorization: Bearer dummy'), '[REDACTED]')
        self.assertEqual(safe_text('ssh://name:fakepass@example.invalid'), '[REDACTED]')


if __name__ == "__main__":
    unittest.main()
