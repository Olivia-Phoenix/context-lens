"""Compare two Context Lens export documents (sessions or before/after runs)."""

from __future__ import annotations

from typing import Any

from .exporting import validate_export

DIFF_FORMAT = "context-lens-diff"
DIFF_VERSION = 1


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _by_id(seq: Any, key: str = "id") -> dict[str, dict]:
    out: dict[str, dict] = {}
    if isinstance(seq, list):
        for entry in seq:
            if isinstance(entry, dict) and isinstance(entry.get(key), str):
                out[entry[key]] = entry
    return out


def _tokens_sum(tokens: Any) -> int:
    if not isinstance(tokens, dict):
        return 0
    keys = ("input", "output", "reasoning", "cacheRead", "cacheWrite")
    if "total" in tokens:
        return _int(tokens.get("total"))
    return sum(_int(tokens.get(k)) for k in keys)


def _diff_subagents(old: dict, new: dict) -> dict:
    oi = _by_id(old.get("items"), "id") if isinstance(old, dict) else {}
    ni = _by_id(new.get("items"), "id") if isinstance(new, dict) else {}
    added, removed, changed = [], [], []
    for sid in sorted(set(oi) | set(ni)):
        o, n = oi.get(sid), ni.get(sid)
        if o is None and n is not None:
            added.append(
                {
                    "id": sid,
                    "title": n.get("title", ""),
                    "agent": n.get("agent", ""),
                    "tokens": _tokens_sum(n.get("tokens")),
                }
            )
        elif n is None and o is not None:
            removed.append(
                {
                    "id": sid,
                    "title": o.get("title", ""),
                    "agent": o.get("agent", ""),
                    "tokens": _tokens_sum(o.get("tokens")),
                }
            )
        elif o is not None and n is not None:
            before, after = _tokens_sum(o.get("tokens")), _tokens_sum(n.get("tokens"))
            if before != after or o.get("title") != n.get("title") or o.get("agent") != n.get("agent"):
                changed.append(
                    {
                        "id": sid,
                        "title": n.get("title", ""),
                        "agent": n.get("agent", ""),
                        "beforeTokens": before,
                        "afterTokens": after,
                        "delta": after - before,
                    }
                )
    before_total = _tokens_sum(old.get("tokens")) if isinstance(old, dict) else 0
    after_total = _tokens_sum(new.get("tokens")) if isinstance(new, dict) else 0
    return {
        "beforeCount": _int(old.get("count")) if isinstance(old, dict) else 0,
        "afterCount": _int(new.get("count")) if isinstance(new, dict) else 0,
        "beforeTokens": before_total,
        "afterTokens": after_total,
        "tokensDelta": after_total - before_total,
        "added": added,
        "removed": removed,
        "changed": changed,
    }


def diff_exports(old: dict, new: dict) -> dict:
    """Diff two validated export documents.  Raises ValueError on bad input."""
    validate_export(old)
    validate_export(new)
    osnap, nsnap = old["snapshot"], new["snapshot"]
    ow = osnap.get("window") if isinstance(osnap.get("window"), dict) else {}
    nw = nsnap.get("window") if isinstance(nsnap.get("window"), dict) else {}

    def _win(w: dict) -> dict:
        return {
            "measured": _int(w.get("measured")),
            "usedTokens": _int(w.get("usedTokens")),
            "limit": _int(w.get("limit")),
            "estimated": bool(w.get("estimated")),
        }

    before_w, after_w = _win(ow), _win(nw)
    window = {
        "before": before_w,
        "after": after_w,
        "delta": {
            "measured": after_w["measured"] - before_w["measured"],
            "usedTokens": after_w["usedTokens"] - before_w["usedTokens"],
            "limit": after_w["limit"] - before_w["limit"],
        },
        "estimatedChanged": before_w["estimated"] != after_w["estimated"],
    }

    og, ng = _by_id(osnap.get("groups")), _by_id(nsnap.get("groups"))
    groups = []
    for gid in sorted(set(og) | set(ng)):
        before = _int((og.get(gid) or {}).get("tokens"))
        after = _int((ng.get(gid) or {}).get("tokens"))
        if before != after or (gid in og) != (gid in ng):
            groups.append(
                {
                    "id": gid,
                    "label": (ng.get(gid) or og.get(gid) or {}).get("label", gid),
                    "before": before,
                    "after": after,
                    "delta": after - before,
                }
            )

    oi = osnap.get("items") if isinstance(osnap.get("items"), dict) else {}
    ni = nsnap.get("items") if isinstance(nsnap.get("items"), dict) else {}
    added, removed, changed = [], [], []
    for key in sorted(set(oi) | set(ni)):
        o, n = oi.get(key), ni.get(key)
        if o is None and n is not None:
            added.append(
                {
                    "key": key,
                    "name": n.get("name", ""),
                    "groupId": n.get("groupId", ""),
                    "tokens": _int(n.get("tokens")),
                }
            )
        elif n is None and o is not None:
            removed.append(
                {
                    "key": key,
                    "name": o.get("name", ""),
                    "groupId": o.get("groupId", ""),
                    "tokens": _int(o.get("tokens")),
                }
            )
        elif o is not None and n is not None:
            bt, at = _int(o.get("tokens")), _int(n.get("tokens"))
            content_changed = o.get("contentId") != n.get("contentId")
            group_moved = o.get("groupId") != n.get("groupId")
            name_changed = o.get("name") != n.get("name")
            if bt != at or content_changed or group_moved or name_changed:
                row = {
                    "key": key,
                    "name": n.get("name", ""),
                    "beforeTokens": bt,
                    "afterTokens": at,
                    "delta": at - bt,
                    "contentChanged": bool(content_changed),
                }
                if group_moved:
                    row["groupBefore"] = o.get("groupId", "")
                    row["groupAfter"] = n.get("groupId", "")
                changed.append(row)

    orq = _by_id(osnap.get("requests"), "key")
    nrq = _by_id(nsnap.get("requests"), "key")
    req_added, req_removed, req_changed = [], [], []
    for key in sorted(set(orq) | set(nrq)):
        o, n = orq.get(key), nrq.get(key)
        if o is None and n is not None:
            req_added.append(
                {"key": key, "label": n.get("label", ""), "delta": _int(n.get("delta")), "added": _int(n.get("added"))}
            )
        elif n is None and o is not None:
            req_removed.append(
                {"key": key, "label": o.get("label", ""), "delta": _int(o.get("delta")), "added": _int(o.get("added"))}
            )
        elif o is not None and n is not None:
            od, nd = _int(o.get("delta")), _int(n.get("delta"))
            oa, na = _int(o.get("added")), _int(n.get("added"))
            if od != nd or oa != na or o.get("label") != n.get("label") or o.get("primary") != n.get("primary"):
                req_changed.append(
                    {
                        "key": key,
                        "label": n.get("label", ""),
                        "beforeDelta": od,
                        "afterDelta": nd,
                        "deltaChange": nd - od,
                    }
                )

    return {
        "format": DIFF_FORMAT,
        "version": DIFF_VERSION,
        "oldSession": (old.get("session") or {}).get("id", ""),
        "newSession": (new.get("session") or {}).get("id", ""),
        "window": window,
        "groups": groups,
        "items": {"added": added, "removed": removed, "changed": changed},
        "requests": {"added": req_added, "removed": req_removed, "changed": req_changed},
        "subagents": _diff_subagents(
            osnap.get("subagents") or {}, nsnap.get("subagents") or {}
        ),
    }


def _signed(value: int) -> str:
    return f"+{value}" if value > 0 else str(value)


def format_diff_text(diff: dict) -> str:
    """Human-readable form of a diff document."""
    lines: list[str] = []
    old_sid, new_sid = diff.get("oldSession", ""), diff.get("newSession", "")
    if old_sid == new_sid:
        lines.append(f"session: {old_sid}")
    else:
        lines.append(f"session: {old_sid} -> {new_sid}")

    w = diff.get("window") or {}
    b, a = w.get("before") or {}, w.get("after") or {}
    d = w.get("delta") or {}
    est = ""
    if w.get("estimatedChanged"):
        est = f" (estimated {b.get('estimated')} -> {a.get('estimated')})"
    elif a.get("estimated"):
        est = " (estimated)"
    lines.append(
        f"window: used {b.get('usedTokens', 0)} -> {a.get('usedTokens', 0)} "
        f"({_signed(_int(d.get('usedTokens')))}), "
        f"measured {b.get('measured', 0)} -> {a.get('measured', 0)} "
        f"({_signed(_int(d.get('measured')))}), "
        f"limit {b.get('limit', 0)} -> {a.get('limit', 0)} "
        f"({_signed(_int(d.get('limit')))}){est}"
    )

    groups = diff.get("groups") or []
    if groups:
        lines.append(f"groups ({len(groups)} changed):")
        for row in groups:
            lines.append(
                f"  {row['id']}: {row['before']} -> {row['after']} "
                f"({_signed(_int(row.get('delta')))})"
            )
    else:
        lines.append("groups: unchanged")

    items = diff.get("items") or {}
    ia, ir, ic = items.get("added") or [], items.get("removed") or [], items.get("changed") or []
    lines.append(f"items: +{len(ia)} added, -{len(ir)} removed, {len(ic)} changed")
    for row in ia:
        lines.append(
            f"  + {row['key']} {row.get('name', '')!r} "
            f"({row.get('groupId', '')}) {row.get('tokens', 0)}"
        )
    for row in ir:
        lines.append(
            f"  - {row['key']} {row.get('name', '')!r} "
            f"({row.get('groupId', '')}) {row.get('tokens', 0)}"
        )
    for row in ic:
        extra = " content changed" if row.get("contentChanged") else ""
        if "groupBefore" in row:
            extra += f" {row['groupBefore']} -> {row['groupAfter']}"
        lines.append(
            f"  ~ {row['key']} {row.get('name', '')!r} "
            f"{row.get('beforeTokens', 0)} -> {row.get('afterTokens', 0)} "
            f"({_signed(_int(row.get('delta')))}){extra}"
        )

    requests = diff.get("requests") or {}
    ra, rr, rc = requests.get("added") or [], requests.get("removed") or [], requests.get("changed") or []
    lines.append(f"requests: +{len(ra)} added, -{len(rr)} removed, {len(rc)} changed")
    for row in ra:
        lines.append(f"  + {row['key']} {row.get('label', '')!r} delta {row.get('delta', 0)}")
    for row in rr:
        lines.append(f"  - {row['key']} {row.get('label', '')!r} delta {row.get('delta', 0)}")
    for row in rc:
        lines.append(
            f"  ~ {row['key']} {row.get('label', '')!r} "
            f"delta {row.get('beforeDelta', 0)} -> {row.get('afterDelta', 0)} "
            f"({_signed(_int(row.get('deltaChange')))})"
        )

    sub = diff.get("subagents") or {}
    lines.append(
        f"subagents: {sub.get('beforeCount', 0)} -> {sub.get('afterCount', 0)}, "
        f"tokens {sub.get('beforeTokens', 0)} -> {sub.get('afterTokens', 0)} "
        f"({_signed(_int(sub.get('tokensDelta')))})"
    )
    for row in sub.get("added") or []:
        lines.append(
            f"  + {row['id']} {row.get('title', '')!r} ({row.get('agent', '')}) "
            f"{row.get('tokens', 0)}"
        )
    for row in sub.get("removed") or []:
        lines.append(
            f"  - {row['id']} {row.get('title', '')!r} ({row.get('agent', '')}) "
            f"{row.get('tokens', 0)}"
        )
    for row in sub.get("changed") or []:
        lines.append(
            f"  ~ {row['id']} {row.get('title', '')!r} ({row.get('agent', '')}) "
            f"{row.get('beforeTokens', 0)} -> {row.get('afterTokens', 0)} "
            f"({_signed(_int(row.get('delta')))})"
        )
    return "\n".join(lines)
