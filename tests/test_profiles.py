"""Profile import, atomic catalog updates, and guarded review tests."""

import json
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from synchub.safety import Blocked
from synchub.state import State
from synchub.task_store import TaskStore
from synchub.profiles import MAX_BYTES, ProfileStore, parse_profile


class ProfileTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(prefix="synchub-profile-check-")
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        self.source, self.target, self.another = (self.root / key for key in ("source", "target", "another"))
        for directory in (self.source, self.target, self.another):
            directory.mkdir()
        self.state = State(self.root / "state")
        self.tasks = TaskStore(self.state)
        self.profiles = ProfileStore(self.state, self.tasks)
        self.data = {"version": 1, "name": "工作资料", "directories": {"one": str(self.source), "two": str(self.target)},
                     "tasks": {"copy-docs": {"name": "复用预设", "source": "one", "target": "two"}}}

    def profile(self):
        return parse_profile(json.dumps(self.data), "json")

    def apply(self):
        profile = self.profile()
        return self.profiles.preview(profile, approval=self.profiles.preview(profile)["approval"])

    def test_import_writes_only_definitions_and_persists_canonical_json(self):
        (self.source / "unchanged").touch()
        profile = self.profile()
        review = self.profiles.preview(profile)
        self.assertEqual([], self.tasks.list())
        self.assertEqual([], self.state.presets())
        self.assertEqual(["copy-docs"], review["tasks"]["add"])
        self.assertFalse(list(self.target.iterdir()))
        result = self.profiles.preview(profile, approval=review["approval"])
        self.assertTrue(result["applied"])
        self.assertEqual("copy", self.tasks.list()[0]["mode"])
        self.assertTrue((self.state.path / "profiles" / f"{result['revision']}.json").is_file())
        self.assertEqual(profile.model_dump(), self.profiles.exported()["profile"])
        self.assertFalse(list(self.target.iterdir()))
        with self.assertRaisesRegex(Blocked, "profile_changed"):
            self.profiles.preview(profile, approval=review["approval"])
        with self.assertRaisesRegex(Blocked, "profile_managed"):
            self.state.save_preset("profile-one", self.another)

    def test_updates_keeps_ids_invalidates_old_preview_and_archives_only_owned_task(self):
        self.state.save_preset("ordinary-source", self.source)
        self.state.save_preset("ordinary-target", self.another)
        ordinary = self.tasks.write({**self.profile().tasks["copy-docs"].model_dump(),
                                    "source": "ordinary-source", "target": "ordinary-target"})
        self.apply()
        task = next(item for item in self.tasks.list() if item["profile_key"])
        self.state.save_plan({"id": "fixture-plan", "created": 1, "mode": "copy"})
        self.tasks.preview(task, {"id": "fixture-plan"})
        self.data["directories"]["two"] = str(self.another)
        result = self.apply()
        modified = self.tasks.get(task["id"])
        self.assertEqual(["copy-docs"], result["tasks"]["update"])
        self.assertEqual(2, modified["revision"])
        self.assertIsNone(modified["preview_id"])
        with self.assertRaisesRegex(Blocked, "profile_managed"):
            self.tasks.archive(modified["id"], modified["revision"])
        with self.state.connect() as db:
            self.assertEqual(1, db.execute("SELECT consumed FROM plans WHERE id = 'fixture-plan'").fetchone()[0])
        del self.data["directories"]["two"]
        self.data["tasks"].clear()
        self.assertEqual(["copy-docs"], self.apply()["tasks"]["remove"])
        self.assertEqual([ordinary], self.tasks.list())
        self.assertNotIn("profile-two", {item["id"] for item in self.state.presets()})
        with self.assertRaisesRegex(Blocked, "unknown_preset"):
            self.state.preset("profile-two")

    def test_stale_directory_identity_cannot_apply_approved_config(self):
        profile = self.profile()
        review = self.profiles.preview(profile)
        self.target.rename(self.root / "old-target")
        self.target.mkdir()
        with self.assertRaisesRegex(Blocked, "profile_changed"):
            self.profiles.preview(profile, approval=review["approval"])
        self.assertEqual([], self.tasks.list())

    def test_rejects_overlap_unknown_directory_and_colliding_manual_id(self):
        self.data["tasks"]["copy-docs"]["target"] = "nonexistent"
        with self.assertRaisesRegex(Blocked, "profile_unknown_directory"):
            self.profiles.preview(self.profile())
        self.data["tasks"]["copy-docs"]["target"] = "one"
        with self.assertRaisesRegex(Blocked, "overlapping_path"):
            self.profiles.preview(self.profile())
        self.data["tasks"]["copy-docs"]["target"] = "two"
        self.state.save_preset("profile-two", self.target)
        with self.assertRaisesRegex(Blocked, "profile_collision"):
            self.profiles.preview(self.profile())

    def test_yaml_aliases_duplicate_keys_and_non_profiles_are_rejected(self):
        with self.assertRaisesRegex(Blocked, "profile_duplicate_key"):
            parse_profile('{"version":1,"version":1}', "json")
        with self.assertRaisesRegex(Blocked, "profile_duplicate_key"):
            parse_profile("version: 1\nversion: 1\n", "yaml")
        with self.assertRaisesRegex(Blocked, "profile_invalid"):
            parse_profile("version: 1\nname: &name value\nother: *name\n", "yaml")
        with self.assertRaisesRegex(Blocked, "profile_invalid"):
            parse_profile("name: !!python/object:os.system ['anything']\n", "yaml")
        with self.assertRaisesRegex(Blocked, "profile_too_large"):
            parse_profile(" " * (MAX_BYTES + 1), "json")
        document = f"""version: 1
name: 工作资料
directories:
  one: {self.source}
  two: {self.target}
tasks:
  copy-docs:
    name: 复用预设
    source: one
    target: two
"""
        self.assertEqual(self.profile(), parse_profile(document, "yaml"))

    def use_devices(self):
        self.data["version"] = 2
        self.data["devices"] = ["macbook", "workstation"]
        self.data["directories"] = {
            "one": {"macbook": str(self.source), "workstation": "D:\\Sync Hub\\Source"},
            "two": {"macbook": str(self.target), "workstation": "D:\\Sync Hub\\Destination"},
        }
        self.data["tasks"]["copy-docs"]["execution_node"] = "macbook"
        self.data["tasks"]["workstation-copy"] = {
            "name": "工作站专用", "source": "one", "target": "two", "execution_node": "workstation",
        }

    def select(self, device):
        profile = self.profile()
        report = self.profiles.preview(profile, device=device)
        return self.profiles.preview(profile, device=device, approval=report["approval"])

    def test_shared_document_projects_only_local_paths_and_assigned_tasks(self):
        self.use_devices()
        profile = self.profile()
        self.assertEqual(["macbook", "workstation"], self.profiles.preview(profile)["devices"])
        with self.assertRaisesRegex(Blocked, "profile_device_required"):
            self.profiles.preview(profile, approval="0" * 64)
        self.assertEqual([], self.state.presets())
        report = self.select("macbook")
        self.assertEqual(["workstation-copy"], report["other_tasks"])
        self.assertEqual({"one": str(self.source), "two": str(self.target)}, report["local_paths"])
        self.assertEqual(["copy-docs"], [task["profile_key"] for task in self.tasks.list()])
        reopened = ProfileStore(State(self.state.path))
        self.assertEqual("macbook", reopened.exported()["device"])
        self.assertEqual(profile.model_dump(), reopened.exported()["profile"])
        self.assertEqual("macbook", reopened.preview(profile)["suggested_device"])

    def test_device_switch_rejects_stale_approval_and_invalidates_only_retired_tasks(self):
        self.use_devices()
        self.data["directories"]["one"]["workstation"] = str(self.source)
        self.data["directories"]["two"]["workstation"] = str(self.another)
        self.select("macbook")
        mac = self.tasks.list()[0]
        plan = {"id": str(uuid4()), "created": 1, "mode": "copy"}
        self.state.save_plan(plan)
        self.tasks.preview(mac, plan)
        self.data["tasks"]["workstation-copy"]["name"] = "新名称"
        self.assertEqual([], self.select("macbook")["tasks"]["update"])
        self.assertEqual(plan["id"], self.tasks.get(mac["id"])["preview_id"])
        profile = self.profile()
        mac_review = self.profiles.preview(profile, device="macbook")
        with self.assertRaisesRegex(Blocked, "profile_changed"):
            self.profiles.preview(profile, device="workstation", approval=mac_review["approval"])
        switched = self.select("workstation")
        self.assertEqual(["copy-docs"], switched["tasks"]["remove"])
        self.assertEqual(["workstation-copy"], switched["tasks"]["add"])
        self.assertEqual(str(self.another), self.state.preset("profile-two")[0].path)
        with self.assertRaisesRegex(Blocked, "spent_plan"):
            self.state.plan(plan["id"])
        with self.assertRaisesRegex(Blocked, "unknown_id"):
            self.tasks.get(mac["id"])
        self.select("macbook")
        self.assertEqual(mac["id"], self.tasks.list()[0]["id"])
        self.assertIsNone(self.tasks.list()[0]["preview_id"])

    def test_rejects_incomplete_or_invalid_device_assignments(self):
        self.use_devices()
        self.data["directories"]["two"].pop("workstation")
        with self.assertRaisesRegex(Blocked, "profile_missing_mapping"):
            self.profiles.preview(self.profile(), device="macbook")
        self.data["directories"]["two"]["workstation"] = "relative/path"
        with self.assertRaisesRegex(Blocked, "invalid_path"):
            self.profiles.preview(self.profile())
        self.data["directories"]["two"]["workstation"] = "D:\\Work\\Destination"
        self.data["tasks"]["workstation-copy"]["execution_node"] = "missing"
        with self.assertRaisesRegex(Blocked, "profile_unknown_device"):
            self.profiles.preview(self.profile())

    def test_opens_legacy_profile_database_and_preserves_canonical_revision(self):
        applied = self.apply()
        document = self.state.path / "profiles" / f"{applied['revision']}.json"
        previous = document.read_bytes()
        with self.state.connect() as db:
            db.execute("ALTER TABLE active_profile DROP COLUMN device")
        exported = ProfileStore(self.state).exported()
        self.assertEqual(applied["revision"], exported["revision"])
        self.assertIsNone(exported["device"])
        self.assertEqual(self.profile().model_dump(), exported["profile"])
        self.assertEqual(previous, document.read_bytes())
