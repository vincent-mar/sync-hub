"""Bilingual command interface for early engine validation."""

import argparse
import json
import locale
from pathlib import Path
import sys

from .approvals import Approvals
from .bisync_preview import BisyncPreview
from .engine import Engine
from .mirror import GuardedSync
from .recovery import Recovery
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
    for action in "presets", "runs", "profile-schema", "profile-export":
        commands.add_parser(action, add_help=False)
    for action in "profile-preview", "profile-apply":
        profile = commands.add_parser(action, add_help=False)
        profile.add_argument("file", type=Path)
        profile.add_argument("--device")
        if action == "profile-apply":
            profile.add_argument("--confirm", required=True)
    for action in "check", "compare", "preview", "sync-preview", "bisync-preview":
        command = commands.add_parser(action, add_help=False)
        command.add_argument("source")
        command.add_argument("target")
        if action in {"preview", "sync-preview"}:
            command.add_argument("--exclude", action="append", default=[])
        if action == "sync-preview":
            command.add_argument("--max-delete-count", type=int, default=10)
            command.add_argument("--max-delete-percent", type=int, default=5)
    recovery = commands.add_parser("recovery-preview", add_help=False)
    recovery.add_argument("run_id")
    recovery.add_argument("target")
    for action in "run", "sync-run", "recover", "logs":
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
    if args.action == "profile-schema":
        from .profiles import PROFILE_FORMAT
        return PROFILE_FORMAT.json_schema(), 0
    state = State(args.state)
    if args.action in {"profile-preview", "profile-apply", "profile-export"}:
        from .profiles import ProfileStore, parse_profile, read_profile

        profiles = ProfileStore(state)
        if args.action == "profile-export":
            active = profiles.exported()["profile"]
            if active is None:
                raise Blocked("profile_missing")
            return active, 0
        profile = parse_profile(*read_profile(args.file))
        approval = args.confirm if args.action == "profile-apply" else None
        return profiles.preview(profile, device=args.device, approval=approval), 0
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
    if args.action == "bisync-preview":
        plan = BisyncPreview(state).rehearse(args.source, args.target)
        return plan, 0 if not plan["blocker"] else 2
    if args.action == "recovery-preview":
        return Recovery(state).preview_recovery(args.run_id, args.target), 0
    if args.action == "recover":
        run = Recovery(state).run_recovery(args.id, on_event=lambda event: show_event(event, strings))
        return annotated_run(run, strings)
    if args.action == "sync-preview":
        plan = GuardedSync(state).preview_mirror(
            args.source, args.target, max_count=args.max_delete_count,
            max_percent=args.max_delete_percent, excludes=args.exclude,
        )
        return plan, 0 if plan["can_run"] else 2
    if args.action == "sync-run":
        if not sys.stdin.isatty():
            raise Blocked("review_required")
        engine = GuardedSync(state)
        plan = engine.pending(args.id)
        output(plan)
        reviewed = input(strings["terminal_review"]).strip().casefold() == strings["terminal_review_word"]
        approvals = Approvals()
        scope = ("terminal",)
        challenge = engine.issue(args.id, approvals, scope, reviewed=reviewed)
        code = input(strings["terminal_code"].format(code=challenge["code"])).strip()
        run = engine.run_mirror(
            args.id, approvals, scope, challenge["id"], code,
            on_event=lambda event: show_event(event, strings),
        )
        return annotated_run(run, strings)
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
        return annotated_run(run, strings)
    raise Blocked("invalid_arguments")


def annotated_run(run, strings):
    if run["code"]:
        run = {**run, "message": strings[run["code"]]}
    return run, {"succeeded": 0, "cancelled": 130}.get(run["state"], 2)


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
    except (Blocked, OSError, EOFError, KeyboardInterrupt) as exc:
        if isinstance(exc, Blocked):
            code = exc.code
        elif isinstance(exc, (EOFError, KeyboardInterrupt)):
            code = "cancelled"
        elif isinstance(exc, PermissionError):
            code = "permission_denied"
        else:
            code = "io_failed"
        output({"code": code, "message": strings[code]}, file=sys.stderr)
        return 130 if code == "cancelled" else 2
