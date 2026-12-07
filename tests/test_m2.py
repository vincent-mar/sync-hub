"""In-process ASGI acceptance checks using isolated local directories."""

from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from synchub.state import State

try:
    from starlette.testclient import TestClient
    from synchub.web.server import create_app
except ImportError:
    TestClient = None


@unittest.skipIf(TestClient is None, "Install the web requirements and HTTPX to test M2.")
class WebTest(unittest.TestCase):
    port = 37123
    origin = f"http://127.0.0.1:{port}"
    ticket = "fixture-one-time-ticket"

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.stack = stack
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="synchub-web-"))).resolve()
        self.source = self.root / "source"
        self.target = self.root / "target"
        self.source.mkdir()
        self.target.mkdir()
        self.state = State(self.root / "private-state")
        self.client = self.open_client()

    def open_client(self):
        app = create_app(self.state, port=self.port, ticket=self.ticket, browse_root=self.root)
        return self.stack.enter_context(TestClient(app, base_url=self.origin))

    def enter(self, client=None):
        client = client or self.client
        response = client.post("/api/v1/session", json={"ticket": self.ticket}, headers={"Origin": self.origin})
        self.assertEqual(response.status_code, 200)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])
        return {"Origin": self.origin, "X-Sync-Hub-CSRF": response.json()["csrf"]}

    def write(self, path, body, *, method="POST"):
        response = self.client.request(method, f"/api/v1/{path}", json=body, headers=self.headers)
        self.assertLess(response.status_code, 300, response.text)
        return response.json()

    def setup_task(self):
        self.headers = self.enter()
        self.write("presets", {"id": "source", "path": str(self.source)})
        self.write("presets", {"id": "target", "path": str(self.target)})
        return self.write("tasks", {"source": "source", "target": "target", "name": "交付资料 & notes"})

    def wait_job(self, id):
        for _ in range(150):
            job = self.client.get(f"/api/v1/jobs/{id}").json()
            if job["state"] != "running":
                return job
            time.sleep(0.02)
        self.fail("Job did not settle")

    def test_loopback_ticket_origin_host_and_csrf(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertIn("frame-ancestors 'none'", self.client.get("/").headers["content-security-policy"])
        self.assertEqual(self.client.get("/assets/app.js").status_code, 200)
        for name in ("styles.css", "folder-drag.js", "en.json", "errors-zh-CN.json"):
            self.assertEqual(self.client.get(f"/assets/{name}").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/bootstrap").status_code, 401)
        self.assertEqual(self.client.get("/", headers={"Host": "example.invalid"}).status_code, 403)
        self.assertEqual(self.client.post("/api/v1/session", json={"ticket": self.ticket}).status_code, 403)
        headers = self.enter()
        self.assertEqual(self.client.get("/api/v1/bootstrap").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/bootstrap", headers={"Origin": "https://example.invalid"}).status_code, 403)
        self.assertEqual(self.client.post("/api/v1/session", json={"ticket": self.ticket}, headers=headers).status_code, 401)
        no_csrf = self.client.post("/api/v1/presets", json={}, headers={"Origin": self.origin})
        self.assertEqual(no_csrf.json()["code"], "csrf_required")

    def test_profile_import_preserves_files_and_requires_preview(self):
        self.headers = self.enter()
        config = {
            "version": 1, "name": "Agent 作业",
            "directories": {"one": str(self.source), "two": str(self.target)},
            "tasks": {"task": {"name": "资料收集", "source": "one", "target": "two"}},
        }
        body = {"format": "json", "text": json.dumps(config)}
        preview = self.write("profile/preview", body)
        self.assertEqual([], self.client.get("/api/v1/bootstrap").json()["tasks"])
        response = self.client.post("/api/v1/profile/apply", headers=self.headers,
                                    json={**body, "approval": "a" * 64})
        self.assertEqual("profile_changed", response.json()["code"])
        self.assertTrue(self.write("profile/apply", {**body, "approval": preview["approval"]})["applied"])
        task = self.client.get("/api/v1/bootstrap").json()["tasks"][0]
        self.assertEqual("task", task["profile_key"])
        self.assertEqual([], list(self.target.iterdir()))
        self.assertEqual("Agent 作业", self.client.get("/api/v1/profile").json()["profile"]["name"])
        self.assertIn("Working with the user", self.client.get("/assets/profile-agent.md").text)

    def test_device_profile_requires_review_for_the_same_device(self):
        self.headers = self.enter()
        config = {"version": 2, "name": "共享配置", "devices": ["mac", "other"],
                  "directories": {"one": {"mac": str(self.source), "other": str(self.target)},
                                  "two": {"mac": str(self.target), "other": str(self.source)}},
                  "tasks": {"local-task": {"name": "收集", "source": "one", "target": "two", "execution_node": "mac"},
                            "other-task": {"name": "分发", "source": "one", "target": "two", "execution_node": "other"}}}
        body = {"format": "json", "text": json.dumps(config)}
        self.assertTrue(self.write("profile/preview", body)["requires_device"])
        preview = self.write("profile/preview", {**body, "device": "mac"})
        self.assertEqual(["local-task"], preview["tasks"]["add"])
        self.assertEqual(["other-task"], preview["other_tasks"])
        approved = {**body, "approval": preview["approval"]}
        wrong = self.client.post("/api/v1/profile/apply", headers=self.headers, json={**approved, "device": "other"})
        self.assertEqual("profile_changed", wrong.json()["code"])
        self.assertEqual([], self.client.get("/api/v1/bootstrap").json()["tasks"])
        self.assertTrue(self.write("profile/apply", {**approved, "device": "mac"})["applied"])
        self.assertEqual("mac", self.client.get("/api/v1/profile").json()["device"])
        self.assertEqual(["local-task"], [task["profile_key"] for task in self.client.get("/api/v1/bootstrap").json()["tasks"]])

    def test_presets_preferences_archive_and_reopen(self):
        task = self.setup_task()
        folders = self.client.get("/api/v1/folders").json()
        self.assertEqual(str(self.root), folders["current"])
        self.assertEqual(409, self.client.get("/api/v1/folders", params={"path": str(self.root.parent)}).status_code)
        self.write("preferences", {"language": "zh-CN", "theme": "dark"}, method="PUT")
        second = self.open_client()
        self.enter(second)
        bootstrap = second.get("/api/v1/bootstrap").json()
        self.assertEqual({"language": "zh-CN", "theme": "dark"}, bootstrap["preferences"])
        self.assertEqual(task, bootstrap["tasks"][0])
        self.assertEqual({"source", "target"}, {p["id"] for p in bootstrap["presets"]})
        self.write(f"tasks/{task['id']}/archive", {"revision": task["revision"]})
        self.assertEqual([], self.client.get("/api/v1/bootstrap").json()["tasks"])

    @unittest.skipUnless(shutil.which("rclone"), "Requires Rclone.")
    def test_real_preview_copy_logs_and_idempotent_request(self):
        task = self.setup_task()
        fixture = self.source / "交付 & report.txt"
        fixture.write_bytes(b"example")
        base = f"tasks/{task['id']}"
        self.write(f"{base}/check", {"revision": task["revision"]})
        preview = self.write(f"{base}/preview", {"revision": task["revision"]})
        plan = self.wait_job(preview["id"])["data"]
        self.assertEqual([], list(self.target.iterdir()))
        self.assertEqual(fixture.name, plan["additions"][0]["path"])
        body = {"revision": task["revision"], "plan_id": plan["id"], "request_id": str(uuid4())}
        job = self.write(f"{base}/run", body)
        self.assertEqual(job, self.write(f"{base}/run", body))
        result = self.wait_job(job["id"])
        self.assertEqual("succeeded", result["state"], result)
        self.assertEqual(b"example", (self.target / fixture.name).read_bytes())
        run = self.client.get("/api/v1/runs").json()[0]
        self.assertEqual(task["name"], run["task_name"])
        logs = self.client.get(f"/api/v1/logs/{run['id']}").json()["events"]
        self.assertTrue(any(event["type"] == "published" for event in logs))

    @unittest.skipUnless(shutil.which("rclone"), "Requires Rclone.")
    def test_check_job_does_not_replace_copy_preview(self):
        task = self.setup_task()
        base = f"tasks/{task['id']}"
        (self.target / "target-only").write_text("retained")
        preview = self.write(f"{base}/preview", {"revision": 1})
        self.wait_job(preview["id"])
        old_plan = self.client.get("/api/v1/bootstrap").json()["tasks"][0]["preview_id"]
        started = self.write(f"{base}/compare", {"revision": 1})
        report = self.wait_job(started["id"])
        self.assertEqual(["target-only"], report["data"]["comparison"]["only_target"])
        self.assertEqual(old_plan, self.client.get("/api/v1/bootstrap").json()["tasks"][0]["preview_id"])
        self.assertEqual(task["id"], self.client.get("/api/v1/runs").json()[0]["task_id"])

    @unittest.skipUnless(shutil.which("rclone"), "Requires Rclone.")
    def test_web_mirror_review_code_and_restore(self):
        task = self.setup_task()
        base = f"tasks/{task['id']}"
        recover = self.root / "recover"
        recover.mkdir()
        self.write("presets", {"id": "restore", "path": str(recover)})
        (self.source / "change").write_text("new")
        (self.target / "change").write_text("old")
        revised = self.write(base, {"name": task["name"], "mode": "sync", "source": "source",
                                    "target": "target", "revision": 1}, method="PUT")
        revision = revised["revision"]
        job = self.write(f"{base}/preview", {"revision": revision})
        plan = self.wait_job(job["id"])["data"]
        body = {"revision": revision, "plan_id": plan["id"]}
        response = self.client.post(f"/api/v1/{base}/run", headers=self.headers,
                                    json={**body, "request_id": str(uuid4())})
        self.assertEqual("review_required", response.json()["code"])
        refused = self.client.post(f"/api/v1/{base}/confirm", headers=self.headers, json={**body, "reviewed": False})
        self.assertEqual("review_required", refused.json()["code"])
        token = self.write(f"{base}/confirm", {**body, "reviewed": True})
        launched = self.write(f"{base}/run", {**body, "request_id": str(uuid4()),
                                            "challenge_id": token["id"], "code": token["code"]})
        result = self.wait_job(launched["id"])
        self.assertEqual("succeeded", result["state"], result)
        original = result["data"]
        self.assertEqual("new", (self.target / "change").read_text())
        restore = self.write(f"runs/{original['id']}/recovery", {"target": "restore"})
        job = self.write(f"recovery/{restore['id']}/run", {"request_id": str(uuid4())})
        self.assertEqual("succeeded", self.wait_job(job["id"])["state"])
        self.assertEqual("old", (recover / "change").read_text())

    @unittest.skipUnless(shutil.which("rclone"), "Requires Rclone.")
    def test_bisync_rehearsal_has_no_execution_route(self):
        task = self.setup_task()
        base = f"tasks/{task['id']}"
        (self.source / "one").write_text("left")
        (self.target / "two").write_text("right")
        job = self.write(f"{base}/bisync-preview", {"revision": task["revision"]})
        preview = self.wait_job(job["id"])
        self.assertEqual("succeeded", preview["state"])
        self.assertFalse(preview["data"]["can_run"])
        self.assertEqual(["one"], preview["data"]["left_only"])
        self.assertEqual(["two"], preview["data"]["right_only"])
        rejected = self.client.post(f"/api/v1/{base}/run", headers=self.headers, json={
            "revision": task["revision"], "plan_id": preview["data"]["id"], "request_id": str(uuid4()),
        })
        self.assertEqual("changed_plan", rejected.json()["code"])
        self.assertEqual(["two"], [entry.name for entry in self.target.iterdir()])

    @unittest.skipUnless(shutil.which("rclone"), "Requires Rclone.")
    def test_edit_discards_previous_plan(self):
        task = self.setup_task()
        base = f"tasks/{task['id']}"
        preview = self.write(f"{base}/preview", {"revision": 1})
        plan = self.wait_job(preview["id"])["data"]
        updated = self.write(base, {"name": "Edited", "source": "source", "target": "target", "revision": 1}, method="PUT")
        self.assertEqual(2, updated["revision"])
        response = self.client.post(f"/api/v1/{base}/run", headers=self.headers, json={
            "revision": 2, "plan_id": plan["id"], "request_id": str(uuid4()),
        })
        self.assertEqual("changed_plan", response.json()["code"])

    @unittest.skipUnless(shutil.which("rclone"), "Requires Rclone.")
    def test_stop_reaches_active_engine_job(self):
        task = self.setup_task()
        base = f"tasks/{task['id']}"
        preview = self.write(f"{base}/preview", {"revision": 1})
        plan = self.wait_job(preview["id"])["data"]
        running = Event()

        def block_call(engine, plan_id, *, on_event, stop_requested):
            running.set()
            for _ in range(100):
                if stop_requested():
                    return {"state": "cancelled", "code": "cancelled"}
                time.sleep(0.01)
            raise AssertionError("Stop was not delivered")

        with patch("synchub.web.server.Engine.run", new=block_call):
            started = self.write(f"{base}/run", {"revision": 1, "plan_id": plan["id"], "request_id": str(uuid4())})
            self.assertTrue(running.wait(2))
            self.write(f"jobs/{started['id']}/stop", {})
            self.assertEqual("cancelled", self.wait_job(started["id"])["state"])
