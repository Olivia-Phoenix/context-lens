"""Detect failed and truncated tool calls in a normalized snapshot."""

from __future__ import annotations

from typing import Any


def _request_map(snapshot: dict) -> dict[str, str]:
    mapping: dict[str, str] = {}
    request_items = snapshot.get("requestItems")
    if isinstance(request_items, dict):
        for request_key, keys in request_items.items():
            if isinstance(keys, list):
                for key in keys:
                    if isinstance(key, str):
                        mapping[key] = request_key
    pending = snapshot.get("pending")
    if isinstance(pending, dict) and isinstance(pending.get("items"), list):
        for key in pending["items"]:
            if isinstance(key, str):
                mapping[key] = "pending"
    requests = snapshot.get("requests")
    valid_requests = {
        request["key"]
        for request in (requests if isinstance(requests, list) else [])
        if isinstance(request, dict) and isinstance(request.get("key"), str)
    }
    items = snapshot.get("items")
    if isinstance(items, dict):
        for key, item in items.items():
            if key in mapping or not isinstance(item, dict):
                continue
            arrival = item.get("arrival")
            if arrival == "pending" or arrival in valid_requests:
                mapping[key] = arrival
    return mapping


def find_problems(snapshot: dict) -> list[dict]:
    """Return failed or truncated tool-call items in snapshot order."""
    if not isinstance(snapshot, dict):
        return []
    items = snapshot.get("items")
    if not isinstance(items, dict):
        return []
    requests = _request_map(snapshot)
    problems: list[dict] = []
    for key, item in items.items():
        if not isinstance(item, dict):
            continue
        tool = item.get("tool")
        if not isinstance(tool, dict):
            continue
        status = tool.get("status") if isinstance(tool.get("status"), str) else "unknown"
        raw_exit = tool.get("exit")
        exit_code = (
            raw_exit
            if isinstance(raw_exit, int) and not isinstance(raw_exit, bool)
            else None
        )
        markers = [
            marker
            for marker in (
                tool.get("truncationMarkers")
                if isinstance(tool.get("truncationMarkers"), list)
                else []
            )
            if isinstance(marker, str) and marker
        ]
        failed = bool(tool.get("error")) or status == "error" or (
            exit_code is not None and exit_code != 0
        )
        truncated = tool.get("truncated") is True or bool(markers)
        if not failed and not truncated:
            continue
        reasons: list[str] = []
        if status == "error":
            reasons.append("status: error")
        elif tool.get("error"):
            reasons.append("error")
        if exit_code is not None and exit_code != 0:
            reasons.append(f"exit {exit_code}")
        if tool.get("truncated") is True:
            reasons.append("metadata: truncated")
        for marker in markers:
            if marker not in reasons:
                reasons.append(marker)
        if failed and truncated:
            kind = "failed+truncated"
        elif failed:
            kind = "failed"
        else:
            kind = "truncated"
        raw_bytes = item.get("bytes")
        if raw_bytes is None or isinstance(raw_bytes, bool):
            raw_bytes = item.get("chars")
        problems.append(
            {
                "itemKey": key,
                "tool": tool.get("name") or "tool",
                "name": item.get("name") or "(untitled)",
                "groupId": item.get("groupId"),
                "kind": kind,
                "failed": failed,
                "truncated": truncated,
                "reasons": reasons,
                "status": status,
                "exit": exit_code,
                "errorMessage": tool.get("errorMessage") or "",
                "tokens": item.get("tokens") if isinstance(item.get("tokens"), int) else 0,
                "eventTokens": (
                    item.get("eventTokens")
                    if isinstance(item.get("eventTokens"), int)
                    else 0
                ),
                "bytes": raw_bytes if isinstance(raw_bytes, int) else 0,
                "requestKey": requests.get(key),
            }
        )
    return problems
