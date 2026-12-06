"""Bilingual command interface for early engine validation."""

import argparse
import json
import locale
from pathlib import Path
import sys

from .engine import Engine
from .safety import Blocked, Root, disjoint, local_root
from .state import State, default_state


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Blocked("invalid_arguments")


def messages(language):
    system = (locale.getlocale()[0] or "").replace("_", "-").lower()
    if language == "system":
        language = "zh-CN" if system.startswith(("zh-cn", "zh-sg", "zh-hans")) else "en"
    resources = Path(__file__).with_name("locales") / f"{language}.json"
    return json.loads(resources.read_text(encoding="utf-8"))


def parser():
    root = Parser(add_help=False)
    root.add_argument("--help", "-h", action="store_true")
    root.add_argument("--state", type=Path, default=default_state())
    root.add_argument("--language", choices=("system", "en", "zh-CN"), default="system")
    commands = root.add_subparsers(dest="action")
    register = commands.add_parser("preset-set", add_help=False)
    register.add_argument("name")
    register.add_argument("path", type=Path)
    for action in "presets", "runs":
        commands.add_parser(action, add_help=False)
    for action in "check", "compare", "preview":
        command = commands.add_parser(action, add_help=False)
        command.add_argument("source")
        command.add_argument("target")
        if action == "preview":
            command.add_argument("--exclude", action="append", default=[])
    for action in "run", "logs":
        command = commands.add_parser(action, add_help=False)
        command.add_argument("id")
    return root


def output(value, file=None):
    print(json.dumps(value, ensure_ascii=False), file=file, flush=True)


def show_event(event, strings):
    if event["type"] == "status":
        event = {**event, "message": strings[event["code"]]}
    output(event, file=sys.stderr)


def perform(args, strings):
    if args.action == "preset-set":
        candidate = local_root(args.path)
        # Check the known scope before a new state directory is created.
        proposed = args.state.expanduser().resolve()
        disjoint(candidate, Root(str(proposed), 0, 0))
    state = State(args.state)
    if args.action == "preset-set":
        root, revision = state.save_preset(args.name, args.path)
        return {"id": args.name, "path": root.path, "revision": revision}, 0
    if args.action == "presets":
        return state.presets(), 0
    if args.action == "runs":
        return state.runs(), 0
    if args.action == "logs":
        try:
            with state.log_path(args.id).open(encoding="utf-8") as log:
                for line in log:
                    sys.stdout.write(line)
        except FileNotFoundError as exc:
            raise Blocked("unknown_id") from exc
        return None, 0
    engine = Engine(state)
    if args.action == "check":
        return engine.check(args.source, args.target), 0
    if args.action == "preview":
        result = engine.preview(args.source, args.target, args.exclude)
        return result, 0 if result["can_run"] else 2
    if args.action in {"run", "compare"}:
        def emit(event):
            show_event(event, strings)

        run = (engine.run(args.id, on_event=emit) if args.action == "run"
               else engine.compare(args.source, args.target, on_event=emit))
        if run["code"]:
            run = {**run, "message": strings[run["code"]]}
        return run, {"succeeded": 0, "cancelled": 130}.get(run["state"], 2)
    raise Blocked("invalid_arguments")


def main(argv=None):
    strings = messages("system")
    try:
        args = parser().parse_args(argv)
        strings = messages(args.language)
        if args.help or not args.action:
            print(strings["usage"])
            return 0
        data, exit_code = perform(args, strings)
        if data is not None:
            output(data)
        return exit_code
    except (Blocked, OSError, KeyboardInterrupt) as exc:
        if isinstance(exc, Blocked):
            code = exc.code
        elif isinstance(exc, KeyboardInterrupt):
            code = "cancelled"
        elif isinstance(exc, PermissionError):
            code = "permission_denied"
        else:
            code = "io_failed"
        output({"code": code, "message": strings[code]}, file=sys.stderr)
        return 130 if code == "cancelled" else 2
