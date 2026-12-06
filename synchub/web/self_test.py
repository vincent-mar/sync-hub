"""Check the packaged runtime and engine without opening a socket or using user data."""

import asyncio
from pathlib import Path
import tempfile

from ..engine import Engine
from ..state import State
from .server import create_app


async def resource_status(app, path):
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http", "method": "GET", "path": path, "root_path": "", "query_string": b"",
        "headers": [(b"host", b"127.0.0.1:35123")], "scheme": "http",
    }
    await app(scope, receive, send)
    return next(message["status"] for message in messages if message["type"] == "http.response.start")


async def check_resources(app):
    paths = ("/", "/assets/app.js", "/assets/styles.css", "/assets/en.json", "/assets/errors-zh-CN.json")
    async with app.router.lifespan_context(app):
        for path in paths:
            if await resource_status(app, path) != 200:
                raise RuntimeError(f"The packaged asset is unavailable: {path}")


def run(rclone):
    with tempfile.TemporaryDirectory(prefix="synchub-desktop-check-") as directory:
        root = Path(directory).resolve()
        source, target = root / "source", root / "target"
        source.mkdir()
        target.mkdir()
        data = "Sync Hub packaged runtime."
        (source / "检查.txt").write_text(data, encoding="utf-8")
        state = State(root / "state")
        state.save_preset("source", source)
        state.save_preset("target", target)
        engine = Engine(state, binary=rclone)
        plan = engine.preview("source", "target")
        if not plan["can_run"] or list(target.iterdir()):
            raise RuntimeError("The packaged dry run did not pass.")
        result = engine.run(plan["id"])
        if result["state"] != "succeeded" or (target / "检查.txt").read_text(encoding="utf-8") != data:
            raise RuntimeError("The packaged copy did not pass.")
        app = create_app(state, port=35123, ticket="smoke-test", browse_root=root, rclone_binary=rclone)
        asyncio.run(check_resources(app))
        print(f"Packaged checks passed with Rclone {engine.runner.version}.")
