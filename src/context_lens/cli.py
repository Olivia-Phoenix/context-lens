"""Command-line entry point for Context Lens.

Default (no subcommand): serve the local read-only viewer.
``context-lens export``: write a portable JSON export of one session.
``context-lens diff``: compare two export documents.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .diffing import diff_exports, format_diff_text
from .exporting import build_export, validate_export
from .model import normalize_session
from .opencode import OpenCodeClient, OpenCodeError, is_valid_session_id
from .server import LensService, create_server

HOST = "127.0.0.1"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="context-lens",
        description="Read-only local viewer for an OpenCode session's context window.",
    )
    parser.add_argument(
        "--session",
        metavar="ID",
        default=None,
        help="OpenCode session id (default: $OPENCODE_SESSION_ID, else the most recent session).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Local port to bind (default: 0, choose a free port).",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Do not open the browser automatically.",
    )
    parser.add_argument(
        "--opencode",
        metavar="PATH",
        default="opencode",
        help="Path to the opencode CLI (default: opencode).",
    )
    return parser


def build_export_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="context-lens export",
        description="Write a JSON export of one session's context snapshot and contents.",
    )
    parser.add_argument(
        "--session",
        metavar="ID",
        default=None,
        help="OpenCode session id (default: $OPENCODE_SESSION_ID, else the most recent session).",
    )
    parser.add_argument(
        "--out",
        metavar="FILE",
        default=None,
        help="Output file (default: stdout). Exports contain transcript text.",
    )
    parser.add_argument(
        "--opencode",
        metavar="PATH",
        default="opencode",
        help="Path to the opencode CLI (default: opencode).",
    )
    return parser


def build_diff_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="context-lens diff",
        description="Compare two JSON export documents (old then new).",
    )
    parser.add_argument("old", metavar="OLD.json", help="Earlier export file.")
    parser.add_argument("new", metavar="NEW.json", help="Later export file.")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the diff as JSON instead of text.",
    )
    return parser


def resolve_default_session(
    client: Any,
    explicit: str | None = None,
    env: Mapping[str, str] | None = None,
    cwd: str | None = None,
) -> str | None:
    """Pick the session id: explicit --session, env, cwd match, then recent."""
    if explicit is not None:
        if not is_valid_session_id(explicit):
            raise ValueError(f"Invalid OpenCode session id: {explicit!r}")
        return explicit

    env = os.environ if env is None else env
    env_session = env.get("OPENCODE_SESSION_ID")
    if isinstance(env_session, str) and is_valid_session_id(env_session):
        return env_session

    raw_sessions = client.list_sessions(limit=20)
    sessions: list[dict] = []
    if isinstance(raw_sessions, list):
        for item in raw_sessions:
            if isinstance(item, dict) and item.get("id"):
                summary = normalize_session(item)
                if summary["id"]:
                    sessions.append(summary)
    sessions.sort(key=lambda session: session["updated"], reverse=True)
    if not sessions:
        return None

    target = os.path.normcase(os.path.normpath(cwd or os.getcwd()))
    for session in sessions:
        directory = session["directory"]
        if directory and os.path.normcase(os.path.normpath(directory)) == target:
            return session["id"]
    return sessions[0]["id"]


def make_url(port: int, session: str | None) -> str:
    url = f"http://{HOST}:{port}/"
    if session:
        return f"{url}?session={session}"
    return url


def _cmd_serve(argv: Sequence[str]) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv))
    if args.port < 0 or args.port > 65535:
        parser.error("--port must be between 0 and 65535")

    client = OpenCodeClient(binary=args.opencode)
    try:
        default_session = resolve_default_session(
            client, args.session, os.environ, os.getcwd()
        )
    except ValueError as exc:
        print(f"context-lens: {exc}", file=sys.stderr)
        return 2
    except OpenCodeError as exc:
        print(f"context-lens: {exc}", file=sys.stderr)
        default_session = None

    service = LensService(client, default_session=default_session)
    try:
        httpd = create_server(service, port=args.port)
    except OSError as exc:
        print(
            f"context-lens: cannot listen on {HOST}:{args.port}: {exc}",
            file=sys.stderr,
        )
        return 1

    port = httpd.server_address[1]
    url = make_url(port, default_session)
    print(f"Context Lens: {url}", flush=True)
    print("Press Ctrl+C to stop.", flush=True)

    if not args.no_open:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def _resolve_for_export(client: Any, explicit: str | None) -> str | None:
    try:
        return resolve_default_session(client, explicit, os.environ, os.getcwd())
    except ValueError as exc:
        print(f"context-lens: {exc}", file=sys.stderr)
        return None


def _cmd_export(argv: Sequence[str]) -> int:
    parser = build_export_parser()
    args = parser.parse_args(list(argv))
    client = OpenCodeClient(binary=args.opencode)
    try:
        session_id = resolve_default_session(
            client, args.session, os.environ, os.getcwd()
        )
    except ValueError as exc:
        print(f"context-lens: {exc}", file=sys.stderr)
        return 2
    except OpenCodeError as exc:
        print(f"context-lens: {exc}", file=sys.stderr)
        return 1
    if not session_id:
        print("context-lens: no session found to export", file=sys.stderr)
        return 1
    try:
        export = build_export(client, session_id)
    except OpenCodeError as exc:
        print(f"context-lens: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(export, indent=2, ensure_ascii=False) + "\n"
    if args.out in (None, "-"):
        sys.stdout.write(text)
        return 0
    try:
        Path(args.out).write_text(text, encoding="utf-8")
    except OSError as exc:
        print(f"context-lens: cannot write {args.out}: {exc}", file=sys.stderr)
        return 1
    print(f"context-lens: exported {session_id} to {args.out}", file=sys.stderr)
    return 0


def _load_export_file(path: str) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    return validate_export(data)


def _cmd_diff(argv: Sequence[str]) -> int:
    parser = build_diff_parser()
    args = parser.parse_args(list(argv))
    try:
        old = _load_export_file(args.old)
        new = _load_export_file(args.new)
        diff = diff_exports(old, new)
    except ValueError as exc:
        print(f"context-lens: {exc}", file=sys.stderr)
        return 2
    if args.json:
        sys.stdout.write(json.dumps(diff, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_diff_text(diff) + "\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "export":
        return _cmd_export(args[1:])
    if args and args[0] == "diff":
        return _cmd_diff(args[1:])
    return _cmd_serve(args)


if __name__ == "__main__":
    raise SystemExit(main())
