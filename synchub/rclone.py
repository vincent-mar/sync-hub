"""Constrained local Rclone runner and safe structured output."""

from pathlib import Path
import json
import os
import re
import shlex
import shutil
import subprocess

from .safety import Blocked, SECRET


STAT_FIELDS = (
    "bytes", "totalBytes", "transfers", "totalTransfers", "speed", "eta",
    "errors", "elapsedTime", "checks", "totalChecks",
)
SENSITIVE_LINE = re.compile(
    r"authorization|bearer\s|password\s*[:=]|token\s*[:=]|://[^/\s]+:[^/\s]+@",
    re.IGNORECASE,
)


def numeric_stat(value):
    return value if type(value) in {int, float} else None


def safe_text(message):
    if SENSITIVE_LINE.search(message) or SECRET.search(message.encode("utf-8", "replace")):
        return "[REDACTED]"
    return message


def command_text(argv):
    return shlex.join(safe_text(value) for value in argv)


class Rclone:
    def __init__(self, binary=None):
        candidate = shutil.which(binary or "rclone")
        if candidate is None:
            raise Blocked("rclone_missing")
        self.binary = str(Path(candidate).resolve(strict=True))
        try:
            response = subprocess.run(
                [self.binary, "version"], capture_output=True, text=True, env={},
                check=True, timeout=10,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise Blocked("rclone_unavailable") from exc
        match = re.search(r"^rclone (v\d+\.\d+\.\d+)", response.stdout, re.MULTILINE)
        if not match:
            raise Blocked("rclone_unavailable")
        self.version = match[1]
        if tuple(map(int, self.version[1:].split("."))) < (1, 76, 0):
            raise Blocked("rclone_version")

    def command(self, source, work, *, dry_run):
        args = [self.binary, "copy", source, str(work / "stage"), "--no-traverse", *self.options(work)]
        if dry_run:
            args.append("--dry-run")
        return args

    def compare_command(self, source, target, work):
        return [self.binary, "check", source, target, "--one-way", "--no-traverse", *self.options(work)]

    def sync_preview_command(self, source, target, work, max_delete):
        return [
            self.binary, "sync", source, target, "--dry-run", "--checksum",
            "--max-delete", str(max_delete), *self.options(work),
        ]

    def bisync_preview_command(self, left, right, work):
        return [
            self.binary, "bisync", f"./{left.relative_to(work)}", f"./{right.relative_to(work)}",
            "--dry-run", "--resync",
            "--resync-mode", "path1", "--compare", "size,checksum", "--conflict-resolve", "none",
            "--workdir", str(work / "history"), *self.logging_options(work),
        ]

    def options(self, work):
        return ["--files-from0", str(work / "manifest"), *self.logging_options(work)]

    @staticmethod
    def logging_options(work):
        return [
            "--config", str(work / "empty.conf"), "--cache-dir", str(work / "cache"),
            "--no-unicode-normalization", "--use-json-log", "--log-level", "INFO",
            "--stats-log-level", "INFO", "--stats", "1s", "--retries", "1",
        ]

    def execute(self, args, work, emit):
        progress = {key: None for key in STAT_FIELDS}
        skipped = {}
        process = subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            cwd=work, env={}, start_new_session=True, shell=False,
        )
        try:
            with process.stdout as pipe:
                while raw := pipe.readline(65536):
                    if len(raw) == 65536:
                        while raw and not raw.endswith(b"\n"):
                            raw = pipe.readline(65536)
                        emit({"type": "rclone", "text": "[TRUNCATED]"})
                        continue
                    line = raw.decode("utf-8", "replace").rstrip("\n")
                    try:
                        payload = json.loads(line)
                    except ValueError:
                        payload = {}
                    if isinstance(payload, dict) and isinstance(payload.get("stats"), dict):
                        progress = {
                            key: numeric_stat(payload["stats"].get(key)) for key in STAT_FIELDS
                        }
                    if isinstance(payload, dict) and isinstance(payload.get("skipped"), str):
                        operation, name, size = payload["skipped"], payload.get("object"), payload.get("size")
                        if isinstance(name, str) and type(size) is int:
                            skipped.setdefault(operation, {})[name] = size
                    emit({"type": "rclone", "text": safe_text(line), "progress": progress})
            return process.wait(), progress, skipped
        except BaseException:
            # Local Rclone runs no external providers. Reap the direct child
            # without relying on permission to signal the whole process group.
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            raise
