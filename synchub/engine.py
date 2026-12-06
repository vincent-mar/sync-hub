"""M1 preview and execution lifecycle."""

from dataclasses import asdict
import hashlib
import os
from pathlib import Path
import time
from uuid import uuid4

from .rclone import Rclone, command_text
from .safety import (
    Blocked, disjoint, fingerprint, local_root, open_root, plan_files, publish_file,
    name_key, relative_parts, source_files, target_metadata, verify_root,
)
from .state import encode


PLAN_MAX_AGE = 1800
POLICY = "add-only-v1"


class Engine:
    def __init__(self, state, *, binary=None, runner=None, clock=time.time):
        self.state = state
        self.runner = runner or Rclone(binary)
        self.clock = clock

    def endpoints(self, source_id, target_id):
        source, source_rev = self.state.preset(source_id)
        target, target_rev = self.state.preset(target_id)
        verify_root(source)
        verify_root(target)
        disjoint(source, target, self.state.root)
        return source, source_rev, target, target_rev

    def check(self, source_id, target_id):
        with self.state.lock():
            source, _, target, _ = self.endpoints(source_id, target_id)
            if not os.access(target.path, os.W_OK | os.X_OK):
                raise Blocked("permission_denied")
            if self.state.work.stat().st_dev != target.device:
                raise Blocked("staging_volume")
            return {"source": source.path, "target": target.path, "rclone": self.runner.version}

    def collect(self, source_id, target_id, excludes):
        source, source_rev, target, target_rev = self.endpoints(source_id, target_id)
        if not os.access(target.path, os.W_OK | os.X_OK):
            raise Blocked("permission_denied")
        if self.state.work.stat().st_dev != target.device:
            raise Blocked("staging_volume")
        entries = plan_files(source, target, excludes)
        signature = {
            "source": asdict(source),
            "source_revision": source_rev,
            "target": asdict(target),
            "target_revision": target_rev,
            "entries": [asdict(entry) for entry in entries],
            "policy": POLICY,
            "excludes": list(excludes),
            "rclone": self.runner.version,
        }
        digest = hashlib.sha256(encode(signature).encode("utf-8")).hexdigest()
        return source, target, entries, digest

    def preview(self, source_id, target_id, excludes=()):
        with self.state.lock():
            self.state.recover_runs(self.clock())
            source, _, entries, digest = self.collect(source_id, target_id, excludes)
            additions = [entry for entry in entries if entry.disposition == "add"]
            conflicts = [entry for entry in entries if entry.disposition == "conflict"]
            plan_id = str(uuid4())
            preview_command = None
            if additions:
                with self.state.workspace() as workspace, open(self.state.log_path(plan_id), "x", encoding="utf-8") as log:
                    work = prepare(workspace, [entry.path for entry in additions])
                    args = self.runner.command(source.path, work, dry_run=True)
                    preview_command = command_text(args)
                    exit_code, _, skipped = self.runner.execute(args, work, lambda event: append(log, event))
                    if exit_code:
                        raise Blocked("rclone_failed")
                    expected = {entry.path: entry.size for entry in additions}
                    if skipped != {"copy": expected} or any((work / "stage").iterdir()):
                        raise Blocked("dry_run_mismatch")
            plan = {
                "id": plan_id, "created": self.clock(), "source": source_id, "target": target_id,
                "excludes": list(excludes), "digest": digest, "command": preview_command,
                "additions": [{"path": entry.path, "bytes": entry.size} for entry in additions],
                "unchanged": sum(entry.disposition == "unchanged" for entry in entries),
                "conflicts": [entry.path for entry in conflicts],
                "estimated_bytes": sum(entry.size for entry in additions),
                "can_run": not conflicts, "empty_source": not entries, "mode": "copy",
            }
            self.state.save_plan(plan)
            return plan

    def compare(self, source_id, target_id, *, on_event=None, stop_requested=lambda: False):
        """Inspect both registered roots with no endpoint writes."""
        with self.state.lock():
            self.state.recover_runs(self.clock())
            source, _, target, _ = self.endpoints(source_id, target_id)
            left = comparison_snapshot(source, stop_requested)
            right = comparison_snapshot(target, stop_requested)
            shared = sorted(left.keys() & right.keys())
            only_source = sorted(left.keys() - right.keys())
            only_target = sorted(right.keys() - left.keys())
            different = [name for name in shared if left[name] != right[name]]
            plan_id = str(uuid4())
            self.state.save_plan({
                "id": plan_id, "created": self.clock(), "source": source_id, "target": target_id,
                "mode": "check", "can_run": False,
            })
            run = {
                "id": str(uuid4()), "plan_id": plan_id, "mode": "check", "state": "running",
                "started": self.clock(), "finished": None, "rclone": self.runner.version,
                "command": None, "exit_code": None, "code": None, "published": 0,
                "progress": None, "comparison": None,
            }
            self.state.claim_run(run)
            try:
                with open(self.state.log_path(run["id"]), "x", encoding="utf-8") as log:
                    def emit(event):
                        if stop_requested():
                            raise KeyboardInterrupt
                        append(log, event)
                        if on_event:
                            on_event(event)

                    # An explicit intersection lets Rclone check contents with --no-traverse.
                    # The endpoint snapshots account for both sets of missing files.
                    if shared:
                        with self.state.workspace() as workspace:
                            work = prepare(workspace, shared)
                            args = self.runner.compare_command(source.path, target.path, work)
                            run["command"] = command_text(args)
                            self.state.save_run(run)
                            exit_code, stats, _ = self.runner.execute(args, work, emit)
                        run.update(exit_code=exit_code, progress=stats)
                        if exit_code != int(bool(different)) or stats["errors"] != len(different):
                            raise Blocked("check_mismatch")
                    if comparison_snapshot(source, stop_requested) != left or comparison_snapshot(target, stop_requested) != right:
                        raise Blocked("changed_plan")
                    emit({"type": "status", "code": "comparison_ready"})
                run.update(state="succeeded", comparison={
                    "only_source": only_source, "only_target": only_target, "different": different,
                    "same": len(shared) - len(different),
                })
            except KeyboardInterrupt:
                run.update(state="cancelled", code="cancelled")
            except Blocked as exc:
                run.update(state="failed", code=exc.code)
            except OSError:
                run.update(state="failed", code="io_failed")
            finally:
                if run["state"] == "running":
                    run.update(state="interrupted", code="interrupted")
                run["finished"] = self.clock()
                self.state.save_run(run)
            return run

    def run(self, plan_id, *, on_event=None, stop_requested=lambda: False):
        with self.state.lock():
            self.state.recover_runs(self.clock())
            plan = self.state.plan(plan_id)
            if plan["mode"] != "copy":
                raise Blocked("mode_mismatch")
            age = self.clock() - plan["created"]
            if not 0 <= age <= PLAN_MAX_AGE:
                raise Blocked("expired_plan")
            if not plan["can_run"]:
                raise Blocked("target_conflict")
            try:
                source, target, entries, digest = self.collect(plan["source"], plan["target"], plan["excludes"])
            except (Blocked, OSError):
                self.state.invalidate_plan(plan_id)
                raise
            if digest != plan["digest"]:
                self.state.invalidate_plan(plan_id)
                raise Blocked("changed_plan")
            additions = [entry for entry in entries if entry.disposition == "add"]
            run = {
                "id": str(uuid4()), "plan_id": plan_id, "mode": "copy", "state": "running",
                "started": self.clock(), "finished": None, "rclone": self.runner.version,
                "command": None, "exit_code": None, "code": None, "published": 0,
                "total": len(additions), "progress": None,
            }
            self.state.claim_run(run)
            try:
                with open(self.state.log_path(run["id"]), "x", encoding="utf-8") as log:
                    self.transfer(run, plan, source, target, additions, log, on_event, stop_requested)
                run["state"] = "succeeded"
            except KeyboardInterrupt:
                run.update(state="cancelled", code="cancelled")
            except Blocked as exc:
                run.update(state="failed", code=exc.code)
            except OSError:
                run.update(state="failed", code="io_failed")
            finally:
                if run["state"] == "running":
                    run.update(state="interrupted", code="interrupted")
                run["finished"] = self.clock()
                self.state.save_run(run)
            return run

    def transfer(self, run, plan, source, target, additions, log, on_event, stop_requested):
        def check_stop():
            if stop_requested():
                raise KeyboardInterrupt

        def emit(event):
            check_stop()
            append(log, event)
            if on_event:
                on_event(event)

        check_stop()
        if not additions:
            emit({"type": "status", "code": "no_changes"})
            return
        with self.state.workspace() as workspace:
            work = prepare(workspace, [entry.path for entry in additions])
            args = self.runner.command(source.path, work, dry_run=False)
            run["command"] = command_text(args)
            self.state.save_run(run)
            exit_code, progress, _ = self.runner.execute(args, work, emit)
            run.update(exit_code=exit_code, progress=progress)
            if exit_code:
                raise Blocked("rclone_failed")
            # Revalidate the full plan after staging and before publishing any files.
            _, _, _, digest = self.collect(plan["source"], plan["target"], plan["excludes"])
            if plan["digest"] != digest:
                raise Blocked("changed_plan")
            stage = local_root(work / "stage", endpoint=False)
            for entry in additions:
                staged = target_metadata(stage, relative_parts(entry.path))
                if staged is None or fingerprint(*staged, check_secrets=True) != entry.digest:
                    raise Blocked("stage_mismatch")
            with open_root(target) as root_fd:
                for entry in additions:
                    check_stop()
                    verify_root(target)
                    publish_file(work / "stage" / entry.path, root_fd, target.device, relative_parts(entry.path))
                    run["published"] += 1
                    emit({"type": "published", "path": entry.path, "count": run["published"]})


def append(log, event):
    log.write(encode(event) + "\n")
    log.flush()


def comparison_snapshot(root, stop_requested):
    verify_root(root)
    entries = {}
    seen = set()
    for relative, path, metadata in source_files(root, ()):
        if stop_requested():
            raise KeyboardInterrupt
        key = name_key(relative)
        if key in seen:
            raise Blocked("name_collision")
        seen.add(key)
        digest = fingerprint(path, metadata, check_secrets=True)
        entries[relative] = (metadata.st_size, digest)
    verify_root(root)
    return entries


def prepare(workspace, names):
    work = Path(workspace)
    (work / "stage").mkdir(mode=0o700)
    (work / "empty.conf").touch(mode=0o600)
    (work / "manifest").write_bytes(b"".join(name.encode("utf-8") + b"\0" for name in names))
    return work
