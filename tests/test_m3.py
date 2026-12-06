"""Guarded mirror, approval and recovery regressions on disposable local fixtures."""

from pathlib import Path
import json
import os
import shutil
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from synchub.bisync_preview import BisyncPreview
from synchub.approvals import APPROVAL_SECONDS, MAX_ATTEMPTS, Approvals
from synchub.mirror import GuardedSync
from synchub.recovery import Recovery
from synchub.safety import Blocked
from synchub.state import State


class ApprovalTest(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.approvals = Approvals(clock=lambda: self.now)
        self.scope = ("session", "task", 2, "plan", "digest")

    def test_expiry_replay_and_binding(self):
        token = self.approvals.issue(self.scope, reviewed=True)
        with self.assertRaisesRegex(Blocked, "invalid_code"):
            self.approvals.consume((*self.scope[:-1], "another-digest"), token["id"], token["code"])
        self.approvals.consume(self.scope, token["id"], token["code"])
        with self.assertRaisesRegex(Blocked, "invalid_code"):
            self.approvals.consume(self.scope, token["id"], token["code"])
        other = self.approvals.issue(self.scope, reviewed=True)
        self.now = APPROVAL_SECONDS
        with self.assertRaisesRegex(Blocked, "expired_code"):
            self.approvals.consume(self.scope, other["id"], other["code"])

    def test_review_reissue_and_attempt_limits(self):
        with self.assertRaisesRegex(Blocked, "review_required"):
            self.approvals.issue(self.scope, reviewed=False)
        first = self.approvals.issue(self.scope, reviewed=True)
        second = self.approvals.issue(self.scope, reviewed=True)
        with self.assertRaisesRegex(Blocked, "invalid_code"):
            self.approvals.consume(self.scope, first["id"], first["code"])
        for _ in range(MAX_ATTEMPTS):
            with self.assertRaisesRegex(Blocked, "invalid_code"):
                self.approvals.consume(self.scope, second["id"], "incorrect")
        with self.assertRaisesRegex(Blocked, "invalid_code"):
            self.approvals.consume(self.scope, second["id"], second["code"])


@unittest.skipUnless(os.name == "posix" and shutil.which("rclone"), "Requires local POSIX Rclone")
class MirrorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="synchub-mirror-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "source"
        self.target = self.root / "target"
        self.recovered = self.root / "recovered"
        for folder in (self.source, self.target, self.recovered):
            folder.mkdir()
        self.state = State(self.root / "private-state")
        for name, path in (("source", self.source), ("target", self.target), ("recovery", self.recovered)):
            self.state.save_preset(name, path)
        self.engine = GuardedSync(self.state)
        self.approvals = Approvals()
        self.scope = ("fixture", "task", 1)

    def fixture(self):
        (self.source / "资料 & report").write_text("new")
        (self.target / "资料 & report").write_text("old")
        (self.source / "add").write_text("add")
        (self.target / "obsolete").write_text("retain as backup")
        (self.target / ".env").write_text("excluded fixture")

    def apply(self, plan, **kwargs):
        token = self.engine.issue(plan["id"], self.approvals, self.scope, reviewed=True)
        return self.engine.run_mirror(plan["id"], self.approvals, self.scope, token["id"], token["code"], **kwargs)

    def test_both_caps_empty_source_and_no_mutation_during_previews(self):
        self.fixture()
        for count, percent in ((0, 100), (10, 0)):
            plan = self.engine.preview_mirror("source", "target", max_count=count, max_percent=percent)
            self.assertEqual("delete_limit", plan["blocker"])
            with self.assertRaisesRegex(Blocked, "delete_limit"):
                self.apply(plan)
        self.assertEqual("old", (self.target / "资料 & report").read_text())
        for path in self.source.iterdir():
            path.unlink()
        empty = self.engine.preview_mirror("source", "target", max_count=10, max_percent=100)
        self.assertEqual("empty_mirror_source", empty["blocker"])

    def test_overwrite_delete_and_separate_verified_recovery(self):
        self.fixture()
        plan = self.engine.preview_mirror("source", "target", max_count=1, max_percent=50)
        self.assertTrue(plan["can_run"])
        self.assertEqual(2, plan["target_files"])
        self.assertEqual(["obsolete"], plan["deletions"])
        self.assertEqual(["资料 & report"], [item["path"] for item in plan["overwrites"]])
        self.assertTrue((self.target / "obsolete").exists())
        run = self.apply(plan)
        self.assertEqual("succeeded", run["state"], run)
        self.assertEqual((2, 1, 1), (run["published"], run["removed"], run["overwritten"]))
        self.assertEqual("new", (self.target / "资料 & report").read_text())
        self.assertFalse((self.target / "obsolete").exists())
        self.assertEqual("excluded fixture", (self.target / ".env").read_text())
        backup = Path(run["backup"])
        self.assertEqual("old", (backup / "previous" / "资料 & report").read_text())
        self.assertEqual("retain as backup", (backup / "previous" / "obsolete").read_text())
        journal = self.state.log_path(run["id"]).read_text()
        self.assertIn("capture_intent", journal)
        self.assertIn('"type":"captured"', journal)
        manifest = json.loads((backup / "manifest.json").read_text())
        self.assertEqual("old", (backup / manifest["files"]["资料 & report"]["slot"]).read_text())

        recovery = Recovery(self.state)
        with self.assertRaisesRegex(Blocked, "overlapping_path"):
            recovery.preview_recovery(run["id"], "target")
        dry = recovery.preview_recovery(run["id"], "recovery")
        self.assertEqual([], list(self.recovered.iterdir()))
        restored = recovery.run_recovery(dry["id"])
        self.assertEqual("succeeded", restored["state"], restored)
        self.assertEqual("old", (self.recovered / "资料 & report").read_text())
        self.assertEqual("retain as backup", (self.recovered / "obsolete").read_text())
        self.assertEqual("new", (self.target / "资料 & report").read_text())

    def test_approving_stale_plan_permanently_revokes_it(self):
        self.fixture()
        plan = self.engine.preview_mirror("source", "target", max_percent=100)
        token = self.engine.issue(plan["id"], self.approvals, self.scope, reviewed=True)
        (self.target / "external").write_text("do not remove")
        args = (plan["id"], self.approvals, self.scope, token["id"], token["code"])
        with self.assertRaisesRegex(Blocked, "changed_plan"):
            self.engine.run_mirror(*args)
        self.assertEqual("do not remove", (self.target / "external").read_text())
        self.assertEqual("old", (self.target / "资料 & report").read_text())
        with self.assertRaisesRegex(Blocked, "spent_plan"):
            self.engine.run_mirror(*args)

    def test_post_staging_change_stops_before_any_mutation(self):
        self.fixture()
        plan = self.engine.preview_mirror("source", "target", max_percent=100)
        mutated = False

        def mutate_after_staging(event):
            nonlocal mutated
            if not mutated and event["type"] == "rclone" and event.get("progress", {}).get("bytes") is not None:
                (self.target / "external").write_text("another writer")
                mutated = True

        run = self.apply(plan, on_event=mutate_after_staging)
        self.assertTrue(mutated)
        self.assertEqual("changed_plan", run["code"])
        self.assertTrue((self.target / "obsolete").is_file())
        self.assertFalse((self.target / "add").exists())

    def test_stopping_after_an_overwrite_retains_backups_and_skips_deletion(self):
        self.fixture()
        plan = self.engine.preview_mirror("source", "target", max_percent=100)
        stop = Event()

        def stop_after_replace(event):
            if event.get("kind") == "replace":
                stop.set()

        run = self.apply(plan, on_event=stop_after_replace, stop_requested=stop.is_set)
        self.assertEqual("cancelled", run["state"])
        self.assertEqual(1, run["overwritten"])
        self.assertEqual(0, run["removed"])
        self.assertEqual("new", (self.target / "资料 & report").read_text())
        self.assertTrue((self.target / "obsolete").exists())
        self.assertEqual("old", (Path(run["backup"]) / "previous" / "资料 & report").read_text())

    def test_raced_directory_cannot_be_moved_into_file_backup(self):
        (self.source / "change").write_text("new")
        (self.target / "change").write_text("old")
        plan = self.engine.preview_mirror("source", "target")
        original_rename = os.rename

        def replace_with_folder(source, destination, **options):
            if "src_dir_fd" in options:
                original_rename(self.target / "change", self.root / "external-old")
                (self.target / "change").mkdir()
                (self.target / "change" / "nested").write_text("external")
            return original_rename(source, destination, **options)

        with patch("synchub.mirror.os.rename", side_effect=replace_with_folder):
            run = self.apply(plan)
        self.assertEqual("changed_target", run["code"])
        self.assertEqual("external", (self.target / "change" / "nested").read_text())
        self.assertEqual("old", (Path(run["backup"]) / "previous" / "change").read_text())

    def test_raced_file_is_preserved_under_its_original_name(self):
        (self.source / "change").write_text("new")
        (self.target / "change").write_text("old")
        plan = self.engine.preview_mirror("source", "target")
        original_rename = os.rename

        def replace_with_new_file(source, destination, **options):
            if "src_dir_fd" in options:
                original_rename(self.target / "change", self.root / "external-old")
                (self.target / "change").write_text("new external file")
            return original_rename(source, destination, **options)

        with patch("synchub.mirror.os.rename", side_effect=replace_with_new_file):
            run = self.apply(plan)
        self.assertEqual("captured_changed_target", run["code"])
        self.assertEqual("new external file", (self.target / "change").read_text())
        self.assertEqual("old", (Path(run["backup"]) / "previous" / "change").read_text())

    def test_bisync_initialization_is_read_only_and_uses_short_history_paths(self):
        (self.source / "reader's notes").write_text("left")
        (self.target / "收件资料").write_text("right")
        (self.target / ".git").mkdir()
        (self.target / ".git" / "config").write_text("excluded")
        audit = BisyncPreview(self.state).rehearse("source", "target")
        self.assertEqual(["reader's notes"], audit["left_only"])
        self.assertEqual(["收件资料"], audit["right_only"])
        self.assertFalse(audit["can_run"])
        self.assertIn("--dry-run", audit["command"])
        self.assertIn("./side0/stage", audit["command"])
        self.assertTrue(self.state.log_path(audit["id"]).is_file())
        self.assertFalse((self.target / "reader's notes").exists())
        self.assertFalse((self.source / "收件资料").exists())
        self.assertFalse(list(self.state.work.iterdir()))

    def test_bisync_reports_unresolved_names_and_refuses_execution(self):
        (self.source / "same-name").write_text("left")
        (self.target / "same-name").write_text("right")
        audit = BisyncPreview(self.state).rehearse("source", "target")
        self.assertIsNone(audit["command"])
        self.assertEqual(["same-name"], audit["conflicts"])
        self.assertEqual("bisync_conflict", audit["blocker"])
        with self.assertRaisesRegex(Blocked, "mode_mismatch"):
            self.engine.issue(audit["id"], self.approvals, self.scope, reviewed=True)
