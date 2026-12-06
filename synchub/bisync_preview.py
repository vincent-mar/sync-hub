"""Rehearse a local Bisync initialization without writing either endpoint or its history."""

from pathlib import Path
from uuid import uuid4

from .engine import Engine, append, prepare
from .mirror import snapshot
from .rclone import command_text
from .safety import Blocked, local_root, name_key


def file_values(entries):
    return {name: (entry.size, entry.digest) for name, entry in entries.items()}


class BisyncPreview(Engine):
    def rehearse(self, left_id, right_id, *, on_event=None, stop_requested=lambda: False):
        with self.state.lock():
            left, _, right, _ = self.endpoints(left_id, right_id)
            left_files = snapshot(left, (), stop_requested)
            right_files = snapshot(right, (), stop_requested)
            bounds = [left, right]
            originals = [left_files, right_files]
            left_only = sorted(left_files.keys() - right_files.keys())
            right_only = sorted(right_files.keys() - left_files.keys())
            conflicts = [
                name for name in sorted(left_files.keys() & right_files.keys())
                if left_files[name].digest != right_files[name].digest
            ]
            folded = {}
            for name in left_files.keys() | right_files.keys():
                if folded.setdefault(name_key(name), name) != name:
                    raise Blocked("name_collision")
            preview = {
                "id": str(uuid4()), "mode": "bisync_preview", "created": self.clock(),
                "left": left_id, "right": right_id, "can_run": False, "command": None,
                "left_only": left_only, "right_only": right_only, "conflicts": conflicts,
                "blocker": "bisync_conflict" if conflicts else None,
            }
            if not conflicts:
                with self.state.workspace() as workspace, self.state.log_path(preview["id"]).open("x", encoding="utf-8") as log:
                    def emit(event):
                        append(log, event)
                        if on_event:
                            on_event(event)
                        if stop_requested():
                            raise KeyboardInterrupt

                    staged = [
                        self.replica(root, entries, Path(workspace) / f"side{index}", emit, stop_requested)
                        for index, (root, entries) in enumerate(zip(bounds, originals))
                    ]
                    work = Path(workspace)
                    (work / "empty.conf").touch(mode=0o600)
                    (work / "history").mkdir(mode=0o700)
                    args = self.runner.bisync_preview_command(staged[0], staged[1], work)
                    code, _, skipped = self.runner.execute(args, work, emit)
                    expected = {name: left_files[name].size for name in left_only}
                    expected.update({name: right_files[name].size for name in right_only})
                    if code or skipped != ({"copy": expected} if expected else {}):
                        raise Blocked("dry_run_mismatch")
                    for root, replica, original in zip(bounds, staged, originals):
                        if snapshot(root, (), stop_requested) != original:
                            raise Blocked("changed_plan")
                        if file_values(snapshot(local_root(replica, endpoint=False), (), stop_requested)) != file_values(original):
                            raise Blocked("dry_run_mismatch")
                    if any(not path.name.endswith(".lst-dry") for path in (work / "history").iterdir()):
                        raise Blocked("dry_run_mismatch")
                    preview["command"] = command_text(args)
            self.state.save_plan(preview)
            return preview

    def replica(self, root, contents, directory, emit, stop_requested):
        directory.mkdir(mode=0o700)
        work = prepare(directory, contents)
        staged = work / "stage"
        if contents:
            args = self.runner.command(root.path, work, dry_run=False)
            code, _, _ = self.runner.execute(args, work, emit)
            if code:
                raise Blocked("rclone_failed")
            found = snapshot(local_root(staged, endpoint=False), (), stop_requested)
            if file_values(found) != file_values(contents):
                raise Blocked("stage_mismatch")
        return staged
