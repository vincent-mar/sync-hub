"""Versioned JSON profiles. Import updates definitions only."""

from dataclasses import asdict
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import tempfile
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from .safety import Blocked, SECRET, disjoint, local_root, open_root, verify_root
from .state import encode
from .task_store import TaskStore


MAX_BYTES = 65536
ProfileID = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,47}$")]


class StrictProfileModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class ProfileTask(StrictProfileModel):
    name: str = Field(min_length=1, max_length=90)
    description: str = Field(default="", max_length=1000)
    group: str = Field(default="", max_length=90)
    source: ProfileID
    target: ProfileID
    mode: Literal["copy", "sync"] = "copy"
    max_delete_count: int = Field(default=10, ge=0, le=1_000_000)
    max_delete_percent: int = Field(default=5, ge=0, le=100)


class Profile(StrictProfileModel):
    version: Literal[1]
    name: str = Field(min_length=1, max_length=90)
    directories: dict[ProfileID, Annotated[str, StringConstraints(min_length=1, max_length=2048, strip_whitespace=False)]] = Field(max_length=100)
    tasks: dict[ProfileID, ProfileTask] = Field(max_length=100)


def unique_pairs(pairs):
    values = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in values:
            raise Blocked("profile_duplicate_key")
        values[key] = value
    return values


def yaml_data(text):
    import yaml

    class ProfileLoader(yaml.SafeLoader):
        pass

    def mapping(loader, node):
        return unique_pairs(loader.construct_pairs(node, deep=True))

    ProfileLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    depth = 0
    for event in yaml.parse(text, Loader=ProfileLoader):
        if isinstance(event, yaml.events.AliasEvent) or getattr(event, "anchor", None) or getattr(event, "tag", None):
            raise Blocked("profile_invalid")
        if isinstance(event, (yaml.events.MappingStartEvent, yaml.events.SequenceStartEvent)):
            depth += 1
            if depth > 8:
                raise Blocked("profile_invalid")
        if isinstance(event, (yaml.events.MappingEndEvent, yaml.events.SequenceEndEvent)):
            depth -= 1
    return yaml.load(text, Loader=ProfileLoader)


def parse_profile(text, format):
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise Blocked("profile_too_large")
    try:
        if format == "json":
            raw = json.loads(text, object_pairs_hook=unique_pairs)
        elif format == "yaml":
            import yaml
            try:
                raw = yaml_data(text)
            except yaml.YAMLError as exc:
                raise Blocked("profile_invalid") from exc
        else:
            raise Blocked("profile_format")
        if isinstance(raw, dict) and "version" in raw and (type(raw["version"]) is not int or raw["version"] != 1):
            raise Blocked("profile_version")
        profile = Profile.model_validate(raw)
    except (ValueError, RecursionError, ValidationError) as exc:
        raise Blocked("profile_invalid") from exc
    canonical = encode(profile.model_dump()).encode("utf-8")
    if len(canonical) > MAX_BYTES:
        raise Blocked("profile_too_large")
    if SECRET.search(canonical):
        raise Blocked("protected_content")
    return profile


def read_profile(path):
    format = {".json": "json", ".yaml": "yaml", ".yml": "yaml"}.get(path.suffix.lower())
    if format is None:
        raise Blocked("profile_format")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise Blocked("profile_too_large")
    try:
        return raw.decode("utf-8-sig"), format
    except UnicodeDecodeError as exc:
        raise Blocked("profile_invalid") from exc


def digest(value):
    return sha256(encode(value).encode("utf-8")).hexdigest()


def diff(before, after):
    return {
        "add": sorted(after.keys() - before.keys()),
        "update": sorted(key for key in before.keys() & after.keys() if before[key] != after[key]),
        "remove": sorted(before.keys() - after.keys()),
    }


class ProfileStore:
    def __init__(self, state, tasks=None):
        self.state = state
        if tasks is None:
            TaskStore(state)
        self.storage = state.path / "profiles"
        self.storage.mkdir(mode=0o700, exist_ok=True)
        self.root = local_root(self.storage, endpoint=False)
        with state.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS active_profile (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    revision TEXT NOT NULL
                )
            """)

    def current(self, db):
        row = db.execute("SELECT revision FROM active_profile WHERE singleton = 1").fetchone()
        if row is None:
            return None, None
        revision = row[0]
        if not isinstance(revision, str) or len(revision) != 64 or any(ch not in "0123456789abcdef" for ch in revision):
            raise Blocked("profile_invalid")
        verify_root(self.root)
        text, _ = read_profile(self.storage / f"{revision}.json")
        profile = parse_profile(text, "json")
        if digest(profile.model_dump()) != revision:
            raise Blocked("profile_invalid")
        return revision, profile

    def exported(self):
        with self.state.connect() as db:
            revision, profile = self.current(db)
            return {"revision": revision, "profile": profile.model_dump() if profile else None}

    def validate(self, profile):
        roots = {}
        for key, path in profile.directories.items():
            root = local_root(path)
            disjoint(root, self.state.root)
            roots[key] = root
        for task in profile.tasks.values():
            if task.source not in roots or task.target not in roots:
                raise Blocked("profile_unknown_directory")
            disjoint(roots[task.source], roots[task.target])
        return roots

    def preview(self, profile, *, approval=None):
        with self.state.lock(), self.state.connect() as db:
            revision, current = self.current(db)
            roots = self.validate(profile)
            values = profile.model_dump()
            upcoming = digest(values)
            mapped = {key: (id, root) for key, id, root in db.execute("""
                SELECT m.key, m.preset_id, p.root FROM profile_directories m
                JOIN presets p ON p.name = m.preset_id WHERE m.active = 1
            """)}
            for key in roots:
                if db.execute("""
                    SELECT 1 FROM presets WHERE name = ? AND NOT EXISTS (
                        SELECT 1 FROM profile_directories WHERE key = ?
                    )
                """, (f"profile-{key}", key)).fetchone():
                    raise Blocked("profile_collision")
            changed_paths = diff(
                {key: [current.directories[key], root] for key, (_, root) in mapped.items()} if current else {},
                {key: [profile.directories[key], encode(asdict(root))] for key, root in roots.items()},
            )
            changed_tasks = diff(current.tasks if current else {}, profile.tasks)
            changed_endpoints = set(changed_paths["update"])
            changed_tasks["update"] = sorted(set(changed_tasks["update"]) | {
                key for key, task in profile.tasks.items() if key in (current.tasks if current else {})
                and changed_endpoints & {task.source, task.target}
            })
            token = digest([revision, upcoming, {key: asdict(value) for key, value in roots.items()}, mapped])
            report = {"name": profile.name, "revision": upcoming, "approval": token,
                      "directories": changed_paths, "tasks": changed_tasks, "applied": False,
                      "configuration": values}
            if approval is not None:
                if not hmac.compare_digest(approval.encode(), token.encode()):
                    raise Blocked("profile_changed")
                self.remember(upcoming, values)
                self.apply(db, profile, roots, changed_paths, changed_tasks)
                db.execute("""
                    INSERT INTO active_profile VALUES (1, ?)
                    ON CONFLICT (singleton) DO UPDATE SET revision = excluded.revision
                """, (upcoming,))
                report["applied"] = True
            return report

    def remember(self, revision, values):
        verify_root(self.root)
        document = self.storage / f"{revision}.json"
        if document.exists():
            text, _ = read_profile(document)
            if digest(parse_profile(text, "json").model_dump()) != revision:
                raise Blocked("profile_invalid")
            return
        with tempfile.NamedTemporaryFile(dir=self.storage, prefix=".profile-", delete=False) as stream:
            pending = Path(stream.name)
            try:
                stream.write(encode(values).encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
                pending.replace(document)
            finally:
                pending.unlink(missing_ok=True)
        with open_root(self.root) as fd:
            os.fsync(fd)

    @staticmethod
    def apply(db, profile, roots, paths, tasks):
        for key in paths["remove"]:
            db.execute("UPDATE profile_directories SET active = 0 WHERE key = ?", (key,))
            db.execute("UPDATE presets SET revision = revision + 1 WHERE name = ?", (f"profile-{key}",))
        for key in paths["add"] + paths["update"]:
            preset_id = f"profile-{key}"
            db.execute("""
                INSERT INTO presets VALUES (?, ?, 1) ON CONFLICT (name) DO UPDATE SET
                root = excluded.root, revision = presets.revision + 1
            """, (preset_id, encode(asdict(roots[key]))))
            db.execute("""
                INSERT INTO profile_directories VALUES (?, ?, 1)
                ON CONFLICT (key) DO UPDATE SET active = 1
            """, (key, preset_id))
        for key in tasks["remove"] + tasks["add"] + tasks["update"]:
            row = db.execute("""
                SELECT t.id, t.preview_id FROM local_tasks t JOIN profile_tasks m ON t.id = m.task_id WHERE m.key = ?
            """, (key,)).fetchone()
            if row and row[1]:
                db.execute("UPDATE plans SET consumed = 1 WHERE id = ?", (row[1],))
            if key in tasks["remove"]:
                db.execute("UPDATE local_tasks SET archived = 1, revision = revision + 1, preview_id = NULL WHERE id = ?", (row[0],))
                continue
            task = profile.tasks[key]
            values = (task.name, task.description, task.group, f"profile-{task.source}", f"profile-{task.target}",
                      task.mode, task.max_delete_count, task.max_delete_percent)
            if row:
                db.execute("""
                    UPDATE local_tasks SET name = ?, description = ?, task_group = ?, source = ?, target = ?,
                        mode = ?, max_delete_count = ?, max_delete_percent = ?, archived = 0,
                        revision = revision + 1, preview_id = NULL WHERE id = ?
                """, (*values, row[0]))
            else:
                id = str(uuid4())
                db.execute("""
                    INSERT INTO local_tasks
                    (id, name, description, task_group, source, target, mode, max_delete_count, max_delete_percent, revision)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """, (id, *values))
                db.execute("INSERT INTO profile_tasks VALUES (?, ?)", (key, id))
