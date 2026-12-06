"""SQLite persistence for local task definitions and preferences."""

from uuid import uuid4

from .safety import Blocked
from .state import safe_id


class TaskStore:
    def __init__(self, state):
        self.state = state
        with state.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS local_tasks (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    task_group TEXT NOT NULL,
                    source TEXT NOT NULL REFERENCES presets(name),
                    target TEXT NOT NULL REFERENCES presets(name),
                    revision INTEGER NOT NULL,
                    preview_id TEXT REFERENCES plans(id),
                    archived INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS local_task_plans (
                    plan_id TEXT PRIMARY KEY REFERENCES plans(id),
                    task_id TEXT NOT NULL REFERENCES local_tasks(id)
                );
                CREATE TABLE IF NOT EXISTS profile_tasks (
                    key TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL UNIQUE REFERENCES local_tasks(id)
                );
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
            """)
            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(local_tasks)")}
            for field, definition in (
                ("mode", "TEXT NOT NULL DEFAULT 'copy' CHECK (mode IN ('copy', 'sync'))"),
                ("max_delete_count", "INTEGER NOT NULL DEFAULT 10 CHECK (max_delete_count >= 0)"),
                ("max_delete_percent", "INTEGER NOT NULL DEFAULT 5 CHECK (max_delete_percent BETWEEN 0 AND 100)"),
            ):
                if field not in columns:
                    db.execute(f"ALTER TABLE local_tasks ADD COLUMN {field} {definition}")

    def list(self):
        with self.state.connect() as db:
            rows = db.execute("""
                SELECT t.*, m.key FROM local_tasks t LEFT JOIN profile_tasks m ON m.task_id = t.id
                WHERE t.archived = 0 ORDER BY t.name
            """).fetchall()
        return [self.row(row) for row in rows]

    def get(self, id):
        with self.state.connect() as db:
            row = db.execute(
                """SELECT t.*, m.key FROM local_tasks t LEFT JOIN profile_tasks m ON m.task_id = t.id
                   WHERE t.id = ? AND t.archived = 0""", (safe_id(id),)
            ).fetchone()
        if row is None:
            raise Blocked("unknown_id")
        return self.row(row)

    @staticmethod
    def row(row):
        id, name, description, group, source, target, revision, preview_id, _, mode, count, percent, key = row
        return {"id": id, "name": name, "description": description, "group": group,
                "source": source, "target": target, "revision": revision, "preview_id": preview_id,
                "mode": mode, "max_delete_count": count, "max_delete_percent": percent, "profile_key": key}

    def write(self, values, id=None, revision=None):
        with self.state.lock():
            self.state.preset(values["source"])
            self.state.preset(values["target"])
            with self.state.connect() as db:
                if db.execute("SELECT 1 FROM profile_directories WHERE preset_id IN (?, ?)",
                              (values["source"], values["target"])).fetchone():
                    raise Blocked("profile_managed")
            if values["source"] == values["target"]:
                raise Blocked("overlapping_path")
            columns = tuple(values[key].strip() for key in ("name", "description", "group", "source", "target"))
            policy = (values["mode"], values["max_delete_count"], values["max_delete_percent"])
            if not columns[0]:
                raise Blocked("invalid_arguments")
            if id is None:
                id = str(uuid4())
                with self.state.connect() as db:
                    db.execute("""
                        INSERT INTO local_tasks
                        (id, name, description, task_group, source, target, revision, mode, max_delete_count, max_delete_percent)
                        VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """, (id, *columns, *policy))
            else:
                task = self.get(id)
                if task["profile_key"] is not None:
                    raise Blocked("profile_managed")
                if revision != task["revision"]:
                    raise Blocked("changed_task")
                with self.state.connect() as db:
                    if task["preview_id"]:
                        db.execute("UPDATE plans SET consumed = 1 WHERE id = ?", (task["preview_id"],))
                    db.execute("""
                        UPDATE local_tasks SET name = ?, description = ?, task_group = ?, source = ?, target = ?,
                        mode = ?, max_delete_count = ?, max_delete_percent = ?,
                        revision = revision + 1, preview_id = NULL WHERE id = ?
                    """, (*columns, *policy, id))
        return self.get(id)

    def archive(self, id, revision):
        with self.state.lock():
            task = self.get(id)
            if task["profile_key"] is not None:
                raise Blocked("profile_managed")
            if task["revision"] != revision:
                raise Blocked("changed_task")
            with self.state.connect() as db:
                if task["preview_id"]:
                    db.execute("UPDATE plans SET consumed = 1 WHERE id = ?", (task["preview_id"],))
                db.execute("UPDATE local_tasks SET archived = 1, preview_id = NULL WHERE id = ?", (id,))

    def preview(self, task, plan):
        with self.state.lock():
            current = self.get(task["id"])
            if current["revision"] != task["revision"]:
                self.state.invalidate_plan(plan["id"])
                raise Blocked("changed_task")
            with self.state.connect() as db:
                if current["preview_id"]:
                    db.execute("UPDATE plans SET consumed = 1 WHERE id = ?", (current["preview_id"],))
                db.execute("INSERT INTO local_task_plans VALUES (?, ?)", (plan["id"], task["id"]))
                db.execute("UPDATE local_tasks SET preview_id = ? WHERE id = ?", (plan["id"], task["id"]))

    def attach_comparison(self, task_id, plan_id):
        with self.state.connect() as db:
            db.execute("INSERT INTO local_task_plans VALUES (?, ?)", (plan_id, task_id))

    def runs(self):
        with self.state.connect() as db:
            tasks = {plan: (id, name) for plan, id, name in db.execute("""
                SELECT local_task_plans.plan_id, local_tasks.id, local_tasks.name FROM local_task_plans
                JOIN local_tasks ON local_tasks.id = local_task_plans.task_id
            """)}
        history = []
        for run in self.state.runs():
            id, name = tasks.get(run["plan_id"], (None, None))
            history.append(dict(run, task_id=id, task_name=name))
        return history

    def preferences(self):
        with self.state.connect() as db:
            return {"language": "system", "theme": "system", **dict(db.execute("SELECT key, value FROM preferences"))}

    def save_preferences(self, values):
        with self.state.connect() as db:
            db.executemany(
                "INSERT INTO preferences VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                values.items(),
            )
        return self.preferences()
