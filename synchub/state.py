"""Private local registry, plans, run history, and process serialization."""

from contextlib import contextmanager
from dataclasses import asdict
import errno
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
from uuid import UUID

from .safety import Blocked, Root, disjoint, local_root, verify_root


PRESET_ID = re.compile(r"^[a-z][a-z0-9_-]{0,63}$", re.ASCII)


def default_state():
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Sync Hub"
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Sync Hub"
    return Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "sync-hub"


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def safe_id(value):
    try:
        if str(UUID(value)) == value:
            return value
    except (ValueError, AttributeError):
        pass
    raise Blocked("unknown_id")


class State:
    def __init__(self, path):
        root = Path(path).expanduser().absolute()
        if ".." in root.parts:
            raise Blocked("invalid_path")
        missing = []
        parent = root
        while not os.path.lexists(parent):
            missing.append(parent.name)
            parent = parent.parent
        base = Path(local_root(parent, endpoint=False).path)
        for name in reversed(missing):
            base /= name
            base.mkdir(mode=0o700, exist_ok=True)
            local_root(base, endpoint=False)
        self.root = local_root(base, endpoint=False)
        self.path = Path(self.root.path)
        if os.name == "posix" and (
            self.path.stat().st_uid != os.getuid() or self.path.stat().st_mode & 0o077
        ):
            raise Blocked("private_state_required")
        self.database = self.path / "registry.sqlite3"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS presets (
                    name TEXT PRIMARY KEY,
                    root TEXT NOT NULL,
                    revision INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS profile_directories (
                    key TEXT PRIMARY KEY,
                    preset_id TEXT NOT NULL UNIQUE REFERENCES presets(name),
                    active INTEGER NOT NULL CHECK (active IN (0, 1))
                );
                CREATE TABLE IF NOT EXISTS plans (
                    id TEXT PRIMARY KEY,
                    created REAL NOT NULL,
                    body TEXT NOT NULL,
                    consumed INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    plan_id TEXT NOT NULL REFERENCES plans(id),
                    started REAL NOT NULL,
                    body TEXT NOT NULL
                );
            """)
        self.logs = self.path / "logs"
        self.work = self.path / "work"
        for directory in self.logs, self.work:
            directory.mkdir(mode=0o700, exist_ok=True)
            verify_root(local_root(directory, endpoint=False))

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=5)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def lock(self):
        if os.name != "posix":
            raise Blocked("platform_unverified")
        import fcntl

        verify_root(self.root)
        fd = os.open(self.path / "execution.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno not in {errno.EAGAIN, errno.EACCES}:
                    raise
                raise Blocked("busy") from exc
            yield

    def save_preset(self, name, path):
        if not PRESET_ID.fullmatch(name):
            raise Blocked("invalid_preset")
        with self.lock():
            root = local_root(path)
            disjoint(root, self.root)
            with self.connect() as db:
                if db.execute("SELECT 1 FROM profile_directories WHERE preset_id = ?", (name,)).fetchone():
                    raise Blocked("profile_managed")
                db.execute("""
                    INSERT INTO presets VALUES (?, ?, 1)
                    ON CONFLICT (name) DO UPDATE SET
                        root = excluded.root, revision = presets.revision + 1
                """, (name, encode(asdict(root))))
        return self.preset(name)

    def preset(self, name):
        with self.connect() as db:
            row = db.execute("""
                SELECT p.root, p.revision FROM presets p LEFT JOIN profile_directories m ON m.preset_id = p.name
                WHERE p.name = ? AND coalesce(m.active, 1) = 1
            """, (name,)).fetchone()
        if row is None:
            raise Blocked("unknown_preset")
        return Root(**json.loads(row[0])), row[1]

    def presets(self):
        with self.connect() as db:
            items = db.execute("""
                SELECT p.name, p.root, p.revision, m.key FROM presets p
                LEFT JOIN profile_directories m ON m.preset_id = p.name
                WHERE coalesce(m.active, 1) = 1 ORDER BY p.name
            """).fetchall()
        return [
            {"id": name, **json.loads(root), "revision": revision, "profile_key": key}
            for name, root, revision, key in items
        ]

    def save_plan(self, plan):
        with self.connect() as db:
            db.execute("INSERT INTO plans VALUES (?, ?, ?, 0)",
                       (plan["id"], plan["created"], encode(plan)))

    def plan(self, id):
        with self.connect() as db:
            row = db.execute("SELECT body, consumed FROM plans WHERE id = ?", (safe_id(id),)).fetchone()
        if row is None:
            raise Blocked("unknown_id")
        if row[1]:
            raise Blocked("spent_plan")
        return json.loads(row[0])

    def invalidate_plan(self, plan_id):
        with self.connect() as db:
            db.execute("UPDATE plans SET consumed = 1 WHERE id = ?", (plan_id,))

    def claim_run(self, run):
        with self.connect() as db:
            claimed = db.execute(
                "UPDATE plans SET consumed = 1 WHERE id = ? AND consumed = 0", (run["plan_id"],)
            )
            if claimed.rowcount != 1:
                raise Blocked("spent_plan")
            db.execute("INSERT INTO runs VALUES (?, ?, ?, ?)",
                       (run["id"], run["plan_id"], run["started"], encode(run)))

    def save_run(self, run):
        with self.connect() as db:
            db.execute("UPDATE runs SET body = ? WHERE id = ?", (encode(run), run["id"]))

    def recover_runs(self, now):
        with self.connect() as db:
            rows = db.execute("SELECT id, body FROM runs").fetchall()
            for id, body in rows:
                run = json.loads(body)
                if run["state"] == "running":
                    run.update(state="interrupted", finished=now, code="interrupted", published=None)
                    if run.get("mode") == "sync":
                        run.update(removed=None, overwritten=None)
                    db.execute("UPDATE runs SET body = ? WHERE id = ?", (encode(run), id))

    def get_run(self, id):
        with self.connect() as db:
            row = db.execute("SELECT body FROM runs WHERE id = ?", (safe_id(id),)).fetchone()
        if row is None:
            raise Blocked("unknown_id")
        return json.loads(row[0])

    def runs(self):
        with self.connect() as db:
            rows = db.execute("SELECT body FROM runs ORDER BY started DESC").fetchall()
        return [json.loads(body) for (body,) in rows]

    def log_path(self, id):
        return self.logs / f"{safe_id(id)}.jsonl"

    def workspace(self):
        return tempfile.TemporaryDirectory(prefix="rclone-", dir=self.work)
