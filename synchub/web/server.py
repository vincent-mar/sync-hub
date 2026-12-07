"""Authenticated, same-origin access to the Sync Hub engine."""

from contextlib import asynccontextmanager
import hmac
import json
from pathlib import Path
import secrets
import time
from typing import Annotated, Literal

from fastapi import FastAPI, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..approvals import Approvals
from ..bisync_preview import BisyncPreview
from ..engine import Engine
from ..mirror import GuardedSync
from ..profiles import MAX_BYTES, ProfileID, ProfileStore, parse_profile
from ..recovery import Recovery
from ..safety import Blocked, local_root
from ..state import safe_id
from ..task_store import TaskStore
from .jobs import Jobs

STATIC = Path(__file__).parent
PROTOTYPE = STATIC.parents[1] / "prototype"
Short = Annotated[str, StringConstraints(max_length=90)]
PathInput = Annotated[str, StringConstraints(max_length=4096)]
CSP = "default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'none'"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SessionInput(Input):
    ticket: Short


class PresetInput(Input):
    id: Short
    path: PathInput


class TaskInput(Input):
    name: Short
    description: Annotated[str, StringConstraints(max_length=1000)] = ""
    group: Short = ""
    source: Short
    target: Short
    mode: Literal["copy", "sync"] = "copy"
    max_delete_count: int = Field(default=10, ge=0, strict=True)
    max_delete_percent: int = Field(default=5, ge=0, le=100, strict=True)
    revision: int | None = None


class RevisionInput(Input):
    revision: int


class RunInput(RevisionInput):
    plan_id: Short
    request_id: Short
    challenge_id: Short | None = None
    code: Short | None = None


class ConfirmInput(RevisionInput):
    plan_id: Short
    reviewed: bool = Field(strict=True)


class RecoveryInput(Input):
    target: Short


class RecoveryRunInput(Input):
    request_id: Short


class ProfileInput(Input):
    text: Annotated[str, StringConstraints(max_length=MAX_BYTES)]
    format: Literal["json", "yaml"]
    device: ProfileID | None = None


class ProfileApplyInput(ProfileInput):
    approval: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class PreferencesInput(Input):
    language: Literal["system", "en", "zh-CN"]
    theme: Literal["system", "light", "dark"]


def error(code, status):
    return JSONResponse({"code": code}, status_code=status)


def create_app(state, *, port, ticket, browse_root, rclone_binary=None):
    host = f"127.0.0.1:{port}"
    origin = f"http://{host}"
    cookie_name = f"synchub_{secrets.token_hex(8)}"
    base = Path(local_root(browse_root, endpoint=False).path)
    store = TaskStore(state)
    profiles = ProfileStore(state, store)
    jobs = Jobs()
    approvals = Approvals()
    auth = {"ticket": ticket, "issued": time.monotonic(), "session": "", "csrf": ""}

    @asynccontextmanager
    async def lifespan(app):
        yield
        jobs.close()

    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def loopback(request, call_next):
        origins = request.headers.getlist("origin")
        if request.headers.getlist("host") != [host]:
            return error("invalid_host", 403)
        if origins and origins != [origin]:
            return error("invalid_origin", 403)
        if request.url.path.startswith("/api/v1/"):
            if request.headers.get("sec-fetch-site") not in {None, "same-origin", "none"}:
                return error("invalid_origin", 403)
            writes = request.method not in {"GET", "HEAD"}
            limit = MAX_BYTES * 2 + 1024 if request.url.path.startswith("/api/v1/profile/") else 12_000
            if writes and origins != [origin]:
                return error("invalid_origin", 403)
            if writes and (
                request.headers.get("content-type", "").split(";")[0] != "application/json"
                or not request.headers.get("content-length", "").isascii()
                or not request.headers.get("content-length", "").isdigit()
                or len(request.headers["content-length"]) > 6
                or int(request.headers["content-length"]) > limit
            ):
                return error("invalid_arguments", 400)
            if request.url.path != "/api/v1/session":
                session = request.cookies.get(cookie_name, "")
                if not auth["session"] or not hmac.compare_digest(session.encode(), auth["session"].encode()):
                    return error("session_required", 401)
                if writes and not hmac.compare_digest(
                    request.headers.get("x-sync-hub-csrf", "").encode(), auth["csrf"].encode()
                ):
                    return error("csrf_required", 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(Blocked)
    async def blocked(request, exc):
        status = 404 if exc.code in {"unknown_id", "unknown_preset"} else 409
        return error(exc.code, status)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return error("invalid_arguments", 400)

    @app.exception_handler(OSError)
    async def filesystem_error(request, exc):
        code = "permission_denied" if isinstance(exc, PermissionError) else "io_failed"
        return error(code, 409)

    @app.get("/")
    def frontend():
        return FileResponse(STATIC / "index.html", media_type="text/html")

    assets = {
        "app.js": STATIC / "app.js",
        "styles.css": PROTOTYPE / "styles.css",
        "folder-drag.js": PROTOTYPE / "folder-drag.js",
        "profile.example.json": PROTOTYPE.parent / "profiles" / "example.json",
        "profile.multidevice.json": PROTOTYPE.parent / "profiles" / "example-multidevice.json",
        "profile-agent.md": PROTOTYPE.parent / "profiles" / "AGENTS.md",
    }
    for language in ("en", "zh-CN"):
        assets[f"{language}.json"] = PROTOTYPE / "locales" / f"{language}.json"
        assets[f"errors-{language}.json"] = STATIC.parent / "locales" / f"{language}.json"

    @app.get("/assets/{name}")
    def asset(name: str):
        path = assets.get(name)
        if path is None:
            return error("unknown_id", 404)
        mime = {".js": "text/javascript", ".json": "application/json", ".css": "text/css", ".md": "text/plain"}[path.suffix]
        return FileResponse(path, media_type=mime)

    @app.post("/api/v1/session")
    async def session(body: SessionInput):
        value = auth["ticket"]
        if not value or time.monotonic() - auth["issued"] > 300 or not hmac.compare_digest(body.ticket.encode(), value.encode()):
            return error("session_required", 401)
        auth.update(ticket="", session=secrets.token_urlsafe(32), csrf=secrets.token_urlsafe(32))
        response = JSONResponse({"csrf": auth["csrf"]})
        response.set_cookie(cookie_name, auth["session"], httponly=True, samesite="strict", path="/api/v1")
        return response

    @app.get("/api/v1/bootstrap")
    def bootstrap():
        return {
            "csrf": auth["csrf"], "preferences": store.preferences(), "presets": state.presets(),
            "tasks": store.list(), "active": jobs.active(),
        }

    @app.get("/api/v1/profile")
    def active_profile():
        return profiles.exported()

    @app.post("/api/v1/profile/preview")
    def preview_profile(body: ProfileInput):
        return profiles.preview(parse_profile(body.text, body.format), device=body.device)

    @app.post("/api/v1/profile/apply")
    def apply_profile(body: ProfileApplyInput):
        return profiles.preview(parse_profile(body.text, body.format), device=body.device, approval=body.approval)

    @app.put("/api/v1/preferences")
    def preferences(body: PreferencesInput):
        return store.save_preferences(body.model_dump())

    @app.post("/api/v1/presets")
    def preset(body: PresetInput):
        saved, revision = state.save_preset(body.id, body.path)
        return {"id": body.id, "path": saved.path, "revision": revision}

    @app.get("/api/v1/folders")
    def folders(path: PathInput = ""):
        candidate = Path(path) if path else base
        if not candidate.is_absolute() or not candidate.is_relative_to(base):
            raise Blocked("invalid_path")
        current = Path(local_root(candidate, endpoint=False).path)
        if not current.is_relative_to(base):
            raise Blocked("invalid_path")
        children = []
        for child in current.iterdir():
            if not child.name.startswith(".") and child.is_dir() and not child.is_symlink():
                children.append({"label": child.name, "path": str(child)})
        return {"current": str(current), "parent": None if current == base else str(current.parent),
                "items": sorted(children, key=lambda child: child["label"].casefold())}

    @app.post("/api/v1/tasks")
    def new_task(body: TaskInput):
        return store.write(body.model_dump())

    @app.put("/api/v1/tasks/{id}")
    def edit_task(id: str, body: TaskInput):
        return store.write(body.model_dump(), id, body.revision)

    @app.post("/api/v1/tasks/{id}/archive")
    def archive_task(id: str, body: RevisionInput):
        store.archive(id, body.revision)
        return {"ok": True}

    def current_task(id, revision):
        task = store.get(id)
        if task["revision"] != revision:
            raise Blocked("changed_task")
        return task

    @app.post("/api/v1/tasks/{id}/check")
    def check(id: str, body: RevisionInput):
        task = current_task(id, body.revision)
        return Engine(state, binary=rclone_binary).check(task["source"], task["target"])

    @app.post("/api/v1/tasks/{id}/preview")
    def preview(id: str, body: RevisionInput):
        task = current_task(id, body.revision)

        def work(emit, stop):
            if task["mode"] == "sync":
                plan = GuardedSync(state, binary=rclone_binary).preview_mirror(
                    task["source"], task["target"], max_count=task["max_delete_count"],
                    max_percent=task["max_delete_percent"], stop_requested=stop,
                )
            else:
                plan = Engine(state, binary=rclone_binary).preview(task["source"], task["target"])
            store.preview(task, plan)
            return plan

        return jobs.start("preview", id, work)

    @app.post("/api/v1/tasks/{id}/compare")
    def compare(id: str, body: RevisionInput):
        task = current_task(id, body.revision)

        def work(emit, stop):
            comparison = Engine(state, binary=rclone_binary).compare(
                task["source"], task["target"], on_event=emit, stop_requested=stop,
            )
            store.attach_comparison(id, comparison["plan_id"])
            return comparison

        return jobs.start("compare", id, work)

    @app.post("/api/v1/tasks/{id}/bisync-preview")
    def bisync_preview(id: str, body: RevisionInput):
        task = current_task(id, body.revision)

        def work(emit, stop):
            return BisyncPreview(state, binary=rclone_binary).rehearse(
                task["source"], task["target"], on_event=emit, stop_requested=stop,
            )

        return jobs.start("bisync-preview", id, work)

    def scope_for(task, plan_id):
        if task["preview_id"] != plan_id:
            raise Blocked("changed_plan")
        return auth["session"], task["id"], task["revision"]

    @app.post("/api/v1/tasks/{id}/confirm")
    def confirm(id: str, body: ConfirmInput):
        task = current_task(id, body.revision)
        if task["mode"] != "sync":
            raise Blocked("mode_mismatch")
        scope = scope_for(task, body.plan_id)
        return GuardedSync(state, binary=rclone_binary).issue(body.plan_id, approvals, scope, reviewed=body.reviewed)

    @app.post("/api/v1/tasks/{id}/run")
    def run(id: str, body: RunInput):
        task = current_task(id, body.revision)
        scope = scope_for(task, body.plan_id)
        if task["mode"] == "sync" and (not body.challenge_id or not body.code):
            raise Blocked("review_required")

        def work(emit, stop):
            if task["mode"] == "sync":
                return GuardedSync(state, binary=rclone_binary).run_mirror(
                    body.plan_id, approvals, scope, body.challenge_id, body.code,
                    on_event=emit, stop_requested=stop,
                )
            return Engine(state, binary=rclone_binary).run(body.plan_id, on_event=emit, stop_requested=stop)

        key = safe_id(body.request_id)
        return jobs.start("run", id, work, key=key, binding=(id, body.revision, body.plan_id, body.challenge_id))

    @app.get("/api/v1/jobs/{id}")
    def job(id: str, after: int = Query(0, ge=0)):
        return jobs.snapshot(id, after)

    @app.post("/api/v1/jobs/{id}/stop")
    def stop_job(id: str):
        jobs.stop(id)
        return {"ok": True}

    @app.post("/api/v1/runs/{id}/recovery")
    def recovery_preview(id: str, body: RecoveryInput):
        return Recovery(state, binary=rclone_binary).preview_recovery(id, body.target)

    @app.post("/api/v1/recovery/{id}/run")
    def recovery_run(id: str, body: RecoveryRunInput):
        def work(emit, stop):
            return Recovery(state, binary=rclone_binary).run_recovery(id, on_event=emit, stop_requested=stop)

        return jobs.start("restore", id, work, key=safe_id(body.request_id), binding=("restore", id))

    @app.get("/api/v1/runs")
    def runs():
        return store.runs()

    @app.get("/api/v1/logs/{id}")
    def logs(id: str):
        path = state.log_path(id)
        if not path.is_file():
            return {"events": []}
        from collections import deque
        with path.open(encoding="utf-8") as stream:
            lines = deque(stream, maxlen=500)
        events = []
        for line in lines:
            if line.endswith("\n"):
                events.append(json.loads(line))
        return {"events": events}

    return app
