"""Guarded, same-volume local mirroring with retained original files."""

from dataclasses import asdict, dataclass
import hashlib
import os
import stat
from pathlib import Path
from uuid import uuid4

from .engine import Engine, PLAN_MAX_AGE, append, prepare
from .rclone import command_text
from .safety import (
    Blocked, fingerprint, local_root, name_key, open_parent, open_root, publish_file,
    relative_parts, source_files, stat_key, target_metadata, verify_root,
)
from .state import encode, safe_id


@dataclass(frozen=True)
class SnapshotFile:
    size: int
    digest: str
    identity: tuple


@dataclass(frozen=True)
class Change:
    path: str
    kind: str
    before: SnapshotFile | None = None
    after: SnapshotFile | None = None


def snapshot(root, excludes, stop_requested):
    files = {}
    names = set()
    for relative, path, metadata in source_files(root, excludes):
        if stop_requested():
            raise KeyboardInterrupt
        key = name_key(relative)
        if key in names:
            raise Blocked("name_collision")
        names.add(key)
        files[relative] = SnapshotFile(
            metadata.st_size, fingerprint(path, metadata, check_secrets=True), stat_key(metadata),
        )
    verify_root(root)
    return files


def changes_between(left, right, target):
    result = []
    names = {}
    for name in sorted(left.keys() | right.keys()):
        key = name_key(name)
        if key in names:
            raise Blocked("name_collision")
        names[key] = name
        before, after = right.get(name), left.get(name)
        if before is None:
            if target_metadata(target, relative_parts(name)) is not None:
                raise Blocked("target_conflict")
            result.append(Change(name, "add", after=after))
        elif after is None:
            result.append(Change(name, "remove", before=before))
        elif before.digest != after.digest:
            result.append(Change(name, "replace", before, after))
    return result


def durable_append(log, event):
    append(log, event)
    os.fsync(log.fileno())


class GuardedSync(Engine):
    """Rclone previews and stages the mirror, while bounded filesystem writes publish the plan."""

    def collect_mirror(self, source_id, target_id, excludes, limits, stop_requested):
        source, source_rev, target, target_rev = self.endpoints(source_id, target_id)
        if self.state.work.stat().st_dev != target.device:
            raise Blocked("staging_volume")
        if not os.access(target.path, os.W_OK | os.X_OK):
            raise Blocked("permission_denied")
        left = snapshot(source, excludes, stop_requested)
        right = snapshot(target, excludes, stop_requested)
        changes = changes_between(left, right, target)
        removals = sum(item.kind == "remove" for item in changes)
        blocker = None
        if not left:
            blocker = "empty_mirror_source"
        elif removals > limits["count"] or removals * 100 > limits["percent"] * len(right):
            blocker = "delete_limit"
        signature = {
            "source": [asdict(source), source_rev], "target": [asdict(target), target_rev],
            "left": {name: asdict(entry) for name, entry in left.items()},
            "right": {name: asdict(entry) for name, entry in right.items()},
            "limits": limits, "excludes": excludes, "version": self.runner.version, "policy": "mirror-v1",
        }
        digest = hashlib.sha256(encode(signature).encode("utf-8")).hexdigest()
        return source, target, changes, digest, blocker, len(right)

    def preview_mirror(self, source_id, target_id, *, max_count=10, max_percent=5, excludes=(), stop_requested=lambda: False):
        if type(max_count) is not int or max_count < 0 or type(max_percent) is not int or not 0 <= max_percent <= 100:
            raise Blocked("invalid_arguments")
        limits = {"count": max_count, "percent": max_percent}
        with self.state.lock():
            self.state.recover_runs(self.clock())
            source, target, changes, digest, blocker, total = self.collect_mirror(
                source_id, target_id, excludes, limits, stop_requested,
            )
            plan_id = str(uuid4())
            command = None
            if changes and blocker is None:
                with self.state.workspace() as workspace, self.state.log_path(plan_id).open("x", encoding="utf-8") as log:
                    work = prepare(workspace, [change.path for change in changes])
                    args = self.runner.sync_preview_command(source.path, target.path, work, max_count)
                    command = command_text(args)
                    exit_code, _, skipped = self.runner.execute(args, work, lambda event: append(log, event))
                    expected = {
                        "copy": {item.path: item.after.size for item in changes if item.after},
                        "delete": {item.path: item.before.size for item in changes if item.kind == "remove"},
                    }
                    if exit_code or skipped != {key: paths for key, paths in expected.items() if paths}:
                        raise Blocked("dry_run_mismatch")
            plan = {
                "id": plan_id, "mode": "sync", "created": self.clock(), "digest": digest, "command": command,
                "source": source_id, "target": target_id, "excludes": list(excludes), "limits": limits,
                "target_files": total, "can_run": blocker is None, "blocker": blocker,
                "additions": [{"path": item.path, "bytes": item.after.size} for item in changes if item.kind == "add"],
                "overwrites": [{"path": item.path, "bytes": item.after.size} for item in changes if item.kind == "replace"],
                "deletions": [item.path for item in changes if item.kind == "remove"],
                "estimated_bytes": sum(item.after.size for item in changes if item.after),
            }
            self.state.save_plan(plan)
            return plan

    def pending(self, plan_id):
        plan = self.state.plan(plan_id)
        if plan["mode"] != "sync":
            raise Blocked("mode_mismatch")
        if not 0 <= self.clock() - plan["created"] <= PLAN_MAX_AGE:
            raise Blocked("expired_plan")
        if plan["blocker"]:
            raise Blocked(plan["blocker"])
        return plan

    def issue(self, plan_id, approvals, scope, *, reviewed):
        plan = self.pending(plan_id)
        return approvals.issue((*scope, plan_id, plan["digest"]), reviewed=reviewed)

    def recheck(self, plan, stop_requested):
        source, target, changes, digest, blocker, _ = self.collect_mirror(
            plan["source"], plan["target"], plan["excludes"], plan["limits"], stop_requested,
        )
        if blocker or digest != plan["digest"]:
            raise Blocked("changed_plan")
        return source, target, changes

    def run_mirror(self, plan_id, approvals, scope, challenge_id, code, *, on_event=None, stop_requested=lambda: False):
        with self.state.lock():
            self.state.recover_runs(self.clock())
            plan = self.pending(plan_id)
            approvals.consume((*scope, plan_id, plan["digest"]), challenge_id, code)
            try:
                source, target, changes = self.recheck(plan, stop_requested)
            except (Blocked, OSError):
                self.state.invalidate_plan(plan_id)
                raise
            run = {
                "id": str(uuid4()), "plan_id": plan_id, "mode": "sync", "state": "running",
                "started": self.clock(), "finished": None, "rclone": self.runner.version,
                "command": None, "exit_code": None, "code": None, "progress": None,
                "published": 0, "removed": 0, "overwritten": 0, "backup": None,
                "mirrored_source": source.path, "mirrored_target": target.path,
            }
            self.state.claim_run(run)
            try:
                with self.state.log_path(run["id"]).open("x", encoding="utf-8") as log:
                    self.apply_mirror(run, plan, source, target, changes, log, on_event, stop_requested)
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

    def apply_mirror(self, run, plan, source, target, changes, log, on_event, stop_requested):
        def stop():
            if stop_requested():
                raise KeyboardInterrupt

        def emit(event):
            append(log, event)
            if on_event:
                on_event(event)
            stop()

        stop()
        if not changes:
            emit({"type": "status", "code": "no_changes"})
            return
        incoming = {item.path: item.after for item in changes if item.after}
        previous = {item.path: item.before for item in changes if item.before}
        with self.state.workspace() as workspace:
            workspace = Path(workspace)
            staged = self.stage(source, workspace / "incoming", incoming, run, emit)
            old = self.stage(target, workspace / "previous", previous, run, emit)
            self.recheck(plan, stop_requested)
            backups = None
            if previous:
                backups = self.backup(run, target, changes, old)
            with open_root(target) as root_fd:
                for change in sorted(changes, key=lambda item: item.kind == "remove"):
                    stop()
                    verify_root(target)
                    parts = relative_parts(change.path)
                    if change.before:
                        self.capture(backups, root_fd, target.device, parts, change, log)
                    if change.after:
                        publish_file(staged / change.path, root_fd, target.device, parts)
                        run["published"] += 1
                    if change.kind == "remove":
                        run["removed"] += 1
                    elif change.kind == "replace":
                        run["overwritten"] += 1
                    self.state.save_run(run)
                    emit({"type": "mirror_change", "kind": change.kind, "path": change.path})

    def stage(self, root, directory, entries, run, emit):
        if not entries:
            return None
        directory.mkdir(mode=0o700)
        work = prepare(directory, entries)
        command = self.runner.command(root.path, work, dry_run=False)
        run["command"] = command_text(command)
        self.state.save_run(run)
        emit({"type": "command", "text": run["command"]})
        code, stats, _ = self.runner.execute(command, work, emit)
        run.update(exit_code=code, progress=stats)
        if code:
            raise Blocked("rclone_failed")
        stage = local_root(work / "stage", endpoint=False)
        for name, expected in entries.items():
            entry = target_metadata(stage, relative_parts(name))
            if entry is None or fingerprint(*entry, check_secrets=True) != expected.digest:
                raise Blocked("stage_mismatch")
            with entry[0].open("rb") as stream:
                os.fsync(stream.fileno())
        return Path(stage.path)

    def backup(self, run, target, changes, old):
        base = self.state.path / "backups"
        base.mkdir(mode=0o700, exist_ok=True)
        root = local_root(base, endpoint=False)
        if root.device != target.device:
            raise Blocked("staging_volume")
        directory = Path(root.path) / safe_id(run["id"])
        directory.mkdir(mode=0o700)
        old.rename(directory / "previous")
        for parent, _, _ in os.walk(directory / "previous", topdown=False):
            with open_root(local_root(parent, endpoint=False)) as fd:
                os.fsync(fd)
        captured = {}
        for index, item in enumerate(changes):
            if item.before:
                captured[item.path] = {
                    "slot": f"{index:08d}", "change": item.kind,
                    "sha256": item.before.digest, "bytes": item.before.size,
                }
        with (directory / "manifest.json").open("x", encoding="utf-8") as manifest:
            durable_append(manifest, {"target": target.path, "files": captured})
        directory_root = local_root(directory, endpoint=False)
        with open_root(directory_root) as fd:
            os.fsync(fd)
        with open_root(root) as fd:
            os.fsync(fd)
        run["backup"] = str(directory)
        self.state.save_run(run)
        return directory_root, captured

    @staticmethod
    def capture(backup, root_fd, device, parts, change, log):
        backup_root, captured = backup
        slot = captured[change.path]["slot"]
        name = parts[-1]
        with open_parent(root_fd, device, parts) as parent, open_root(backup_root) as parking:
            metadata = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if stat_key(metadata) != change.before.identity:
                raise Blocked("changed_target")
            if fingerprint(name, metadata, check_secrets=True, dir_fd=parent) != change.before.digest:
                raise Blocked("changed_target")
            # Renaming onto a regular file cannot accidentally move a raced directory tree.
            fd = os.open(slot, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=parking)
            os.close(fd)
            durable_append(log, {"type": "capture_intent", "path": change.path, "slot": slot})
            try:
                os.rename(name, slot, src_dir_fd=parent, dst_dir_fd=parking)
            except (IsADirectoryError, NotADirectoryError, FileNotFoundError) as exc:
                raise Blocked("changed_target") from exc
            os.fsync(parking)
            os.fsync(parent)
            moved = os.stat(slot, dir_fd=parking, follow_symlinks=False)
            # Rename can update ctime. Verify the moved identity and contents independently.
            key = stat_key(moved)
            expected = change.before.identity
            try:
                unchanged = key[:4] == expected[:4] and key[5:] == expected[5:] and (
                    fingerprint(slot, moved, check_secrets=True, dir_fd=parking) == change.before.digest
                )
            except (Blocked, OSError):
                unchanged = False
            if not unchanged:
                durable_append(log, {"type": "capture_changed", "path": change.path, "slot": slot})
                if stat.S_ISREG(moved.st_mode):
                    try:
                        os.link(slot, name, src_dir_fd=parking, dst_dir_fd=parent, follow_symlinks=False)
                    except OSError:
                        # The independent snapshot and captured entry remain available.
                        pass
                    else:
                        os.fsync(parent)
                        durable_append(log, {"type": "capture_preserved", "path": change.path, "slot": slot})
                raise Blocked("captured_changed_target")
            durable_append(log, {"type": "captured", "path": change.path, "slot": slot})
