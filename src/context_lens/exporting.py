"""Portable JSON export of a Context Lens snapshot (and validation on import)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .model import build_snapshot, normalize_session
from .server import SESSIONS_LIMIT

EXPORT_FORMAT = "context-lens-export"
EXPORT_VERSION = 1


def build_export(client: Any, session_id: str) -> dict:
    """Fetch one session through the client and build an export document.

    The export contains the normalized snapshot (including subagent
    attribution) and the item contents.  It therefore contains transcript
    text: treat export files as sensitive local artifacts.
    """
    usage = client.session_usage(session_id)
    raw = client.session_raw(session_id)
    context = client.session_context(session_id)
    raw_sessions = client.list_sessions(limit=SESSIONS_LIMIT)
    sessions: list[dict] = []
    if isinstance(raw_sessions, list):
        for item in raw_sessions:
            if isinstance(item, dict) and item.get("id"):
                sessions.append(normalize_session(item))
    session = next(
        (item for item in sessions if item.get("id") == session_id),
        {"id": session_id},
    )
    bundle = build_snapshot(usage, raw, context, session, sessions=sessions)
    return {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "exportedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session": bundle.snapshot["session"],
        "snapshot": bundle.snapshot,
        "contents": bundle.contents,
    }


def validate_export(data: Any) -> dict:
    """Raise ValueError unless *data* is a supported export document."""
    if not isinstance(data, dict):
        raise ValueError("export must be a JSON object")
    if data.get("format") != EXPORT_FORMAT:
        raise ValueError(
            f"not a Context Lens export (format {data.get('format')!r})"
        )
    if data.get("version") != EXPORT_VERSION:
        raise ValueError(f"unsupported export version {data.get('version')!r}")
    if not isinstance(data.get("snapshot"), dict) or not isinstance(
        data.get("contents"), dict
    ):
        raise ValueError("export is missing snapshot/contents")
    return data
