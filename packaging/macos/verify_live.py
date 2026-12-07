"""Exercise the installed bundle's real loopback runtime in temporary directories."""

import argparse
from http.cookiejar import CookieJar
import json
from pathlib import Path
import select
import subprocess
import tempfile
import time
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener
from uuid import uuid4


def check(app, workspace):
    macos = app / "Contents" / "MacOS"
    embedded = app / "Contents" / "Resources" / "runtime" / "bin" / "python3.11"
    source, target = workspace / "source", workspace / "target"
    source.mkdir()
    target.mkdir()
    (source / "安装验收.txt").write_text("Sync Hub loopback check.", encoding="utf-8")
    with subprocess.Popen([
        embedded, "-I", "-B", "-m", "synchub.web", "--no-browser",
        "--rclone", macos / "rclone", "--state", workspace / "state", "--browse-root", workspace,
    ], stdout=subprocess.PIPE, text=True) as worker:
        try:
            if not select.select([worker.stdout], [], [], 15)[0]:
                raise RuntimeError("The packaged backend did not announce its loopback address.")
            address = urlsplit(worker.stdout.readline().strip())
            ticket = parse_qs(address.fragment).get("ticket", [])
            if address.scheme != "http" or address.hostname != "127.0.0.1" or not address.port or not ticket:
                raise RuntimeError("The packaged backend did not announce a usable loopback address.")
            base = f"http://127.0.0.1:{address.port}"
            opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
            csrf = ""

            def fetch(path, data=None):
                headers = {}
                if data is not None:
                    headers = {"Content-Type": "application/json", "Origin": base, "X-Sync-Hub-CSRF": csrf}
                    data = json.dumps(data).encode("utf-8")
                with opener.open(Request(base + path, data=data, headers=headers), timeout=10) as response:
                    return response.read()

            def api(path, data=None):
                return json.loads(fetch("/api/v1/" + path, data))

            def wait(id):
                until = time.monotonic() + 10
                while time.monotonic() < until:
                    job = api(f"jobs/{id}")
                    if job["state"] != "running":
                        if job["state"] != "succeeded":
                            raise RuntimeError(f"Packaged job failed: {job['code']}")
                        return job["data"]
                    time.sleep(0.1)
                raise RuntimeError("The packaged job timed out.")

            if b"Sync Hub" not in fetch("/") or not fetch("/assets/app.js"):
                raise RuntimeError("The packaged interface could not be loaded.")
            csrf = api("session", {"ticket": ticket[0]})["csrf"]
            document = {"version": 2, "name": "Desktop check", "devices": ["mac", "workstation"],
                        "directories": {"source": {"mac": str(source), "workstation": "D:\\Sync Hub\\Source"},
                                        "target": {"mac": str(target), "workstation": "D:\\Sync Hub\\Target"}},
                        "tasks": {"package-check": {"source": "source", "target": "target", "name": "Packaged check",
                                                    "execution_node": "mac"}}}
            config = {"format": "json", "text": json.dumps(document)}
            if not api("profile/preview", config)["requires_device"]:
                raise RuntimeError("The portable profile did not ask for a device.")
            config["device"] = "mac"
            preview = api("profile/preview", config)
            if api("bootstrap")["tasks"]:
                raise RuntimeError("The configuration preview changed the task list.")
            api("profile/apply", {**config, "approval": preview["approval"]})
            if api("profile")["device"] != "mac" or not fetch("/assets/profile.multidevice.json"):
                raise RuntimeError("The packaged device binding or example is unavailable.")
            if list(target.iterdir()):
                raise RuntimeError("The configuration import wrote to the target.")
            task = api("bootstrap")["tasks"][0]
            route = f"tasks/{task['id']}"
            request = {"revision": task["revision"]}
            plan = wait(api(f"{route}/preview", request)["id"])
            if list(target.iterdir()):
                raise RuntimeError("The dry run wrote to the target.")
            wait(api(f"{route}/run", {**request, "plan_id": plan["id"], "request_id": str(uuid4())})["id"])
            if (target / "安装验收.txt").read_text(encoding="utf-8") != "Sync Hub loopback check.":
                raise RuntimeError("The packaged local transfer did not complete.")
        finally:
            if worker.poll() is None:
                worker.terminate()
                try:
                    worker.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    worker.kill()
    print("Packaged live loopback check passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="synchub-live-check-") as directory:
        check(args.app.resolve(strict=True), Path(directory).resolve())
