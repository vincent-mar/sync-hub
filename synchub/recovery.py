"""Preview and restore verified mirror backups to a separate, empty folder."""

from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import uuid4

from .engine import PLAN_MAX_AGE, append, prepare
from .mirror import GuardedSync, snapshot
from .rclone import command_text
from .safety import Blocked, Root, disjoint, local_root, open_root, publish_file, relative_parts, verify_root
from .state import encode, safe_id


class Recovery(GuardedSync):
    def inspect(self, run_id, target_id, stop_requested):
        run = self.state.get_run(run_id)
        directory = self.state.path / "backups" / safe_id(run_id)
        if run.get("mode") != "sync" or run.get("backup") != str(directory):
            raise Blocked("backup_unavailable")
        folder = local_root(directory, endpoint=False)
        previous = local_root(Path(folder.path) / "previous", endpoint=False)
        manifest_path = Path(folder.path) / "manifest.json"
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        try:
            with os.fdopen(os.open(manifest_path, flags), encoding="utf-8") as stream:
                manifest = json.load(stream)
            expected = {name: {"sha256": entry["sha256"], "bytes": entry["bytes"]}
                        for name, entry in manifest["files"].items()}
        except (OSError, AttributeError, ValueError, KeyError, TypeError) as exc:
            raise Blocked("backup_unavailable") from exc
        entries = snapshot(previous, (), stop_requested)
        facts = {name: {"sha256": entry.digest, "bytes": entry.size} for name, entry in entries.items()}
        if facts != expected or not entries:
            raise Blocked("backup_unavailable")
        target, revision = self.state.preset(target_id)
        verify_root(target)
        disjoint(target, self.state.root, Root(run["mirrored_source"], 0, 0), Root(run["mirrored_target"], 0, 0))
        if self.state.work.stat().st_dev != target.device:
            raise Blocked("staging_volume")
        if not os.access(target.path, os.W_OK | os.X_OK):
            raise Blocked("permission_denied")
        with os.scandir(target.path) as entries_on_target:
            if next(entries_on_target, None) is not None:
                raise Blocked("recovery_target_not_empty")
        digest = sha256(encode([run_id, target.path, target.device, target.inode, revision, facts]).encode("utf-8")).hexdigest()
        return previous, target, entries, digest

    def preview_recovery(self, run_id, target_id, *, stop_requested=lambda: False):
        with self.state.lock():
            previous, _, entries, digest = self.inspect(run_id, target_id, stop_requested)
            id = str(uuid4())
            with self.state.workspace() as workspace, self.state.log_path(id).open("x", encoding="utf-8") as log:
                work = prepare(workspace, entries)
                args = self.runner.command(previous.path, work, dry_run=True)
                result, _, skipped = self.runner.execute(args, work, lambda event: append(log, event))
                if result or skipped != {"copy": {name: entry.size for name, entry in entries.items()}}:
                    raise Blocked("dry_run_mismatch")
            plan = {
                "id": id, "mode": "restore", "source_run": run_id, "target": target_id,
                "created": self.clock(), "digest": digest, "command": command_text(args),
                "can_run": True, "conflicts": [], "blocker": None,
                "additions": [{"path": name, "bytes": entries[name].size} for name in sorted(entries)],
                "estimated_bytes": sum(entry.size for entry in entries.values()),
            }
            self.state.save_plan(plan)
            return plan

    def run_recovery(self, plan_id, *, on_event=None, stop_requested=lambda: False):
        with self.state.lock():
            self.state.recover_runs(self.clock())
            plan = self.state.plan(plan_id)
            if plan["mode"] != "restore":
                raise Blocked("mode_mismatch")
            if not 0 <= self.clock() - plan["created"] <= PLAN_MAX_AGE:
                raise Blocked("expired_plan")
            source_run, destination = plan["source_run"], plan["target"]

            def current():
                inspected = self.inspect(source_run, destination, stop_requested)
                if inspected[-1] != plan["digest"]:
                    raise Blocked("changed_plan")
                return inspected

            try:
                backup, target, entries, _ = current()
            except (OSError, Blocked):
                self.state.invalidate_plan(plan_id)
                raise
            run = {
                "id": str(uuid4()), "plan_id": plan_id, "mode": "restore", "state": "running",
                "started": self.clock(), "finished": None, "rclone": self.runner.version,
                "command": None, "exit_code": None, "code": None, "progress": None,
                "published": 0, "source_run": source_run,
            }
            self.state.claim_run(run)
            try:
                with self.state.workspace() as workspace, self.state.log_path(run["id"]).open("x", encoding="utf-8") as log:
                    def emit(event):
                        append(log, event)
                        if on_event:
                            on_event(event)
                        if stop_requested():
                            raise KeyboardInterrupt

                    stage = self.stage(backup, Path(workspace) / "restore", entries, run, emit)
                    current()
                    with open_root(target) as fd:
                        for name in sorted(entries):
                            if stop_requested():
                                raise KeyboardInterrupt
                            verify_root(target)
                            publish_file(stage / name, fd, target.device, relative_parts(name))
                            run["published"] += 1
                            self.state.save_run(run)
                            emit({"type": "published", "path": name, "count": run["published"]})
                run["state"] = "succeeded"
            except KeyboardInterrupt:
                run.update(state="cancelled", code="cancelled")
            except Blocked as exc:
                run.update(state="failed", code=exc.code)
            except (OSError, ValueError, KeyError):
                run.update(state="failed", code="io_failed")
            finally:
                if run["state"] == "running":
                    run.update(state="interrupted", code="interrupted")
                run["finished"] = self.clock()
                self.state.save_run(run)
            return run
