"""Normalise OpenCode usage/raw/context payloads into one UI snapshot."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Sequence

from .content import (
    cap_content,
    extract_part_sections,
    extract_part_text,
    extract_tool_info,
    make_preview,
    truncation_markers,
)
from .groups import GROUPS, group_for_bucket
from .problems import find_problems
from .timeline import build_timeline


@dataclass
class SnapshotBundle:
    snapshot: dict
    contents: dict[str, dict]


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def allocate(total: int, weights: Sequence[int]) -> list[int]:
    """Split *total* across *weights* by largest remainder; the sum is exact."""
    clean = [max(0, _int(weight)) for weight in weights]
    if total <= 0 or not clean:
        return [0] * len(clean)
    weight_sum = sum(clean)
    if weight_sum <= 0:
        return [0] * len(clean)

    shares = [(weight * total) // weight_sum for weight in clean]
    remainders = [(weight * total) % weight_sum for weight in clean]
    leftover = total - sum(shares)
    order = sorted(range(len(clean)), key=lambda index: (-remainders[index], index))
    for index in order[:leftover]:
        shares[index] += 1
    return shares


def _tokens(raw_tokens: Any) -> dict:
    tokens = _dict(raw_tokens)
    if "cache" in tokens:
        cache = _dict(tokens.get("cache"))
        cache_read = cache.get("read")
        cache_write = cache.get("write")
    else:
        cache_read = tokens.get("cacheRead")
        cache_write = tokens.get("cacheWrite")
    inp = max(0, _int(tokens.get("input")))
    outp = max(0, _int(tokens.get("output")))
    reasoning = max(0, _int(tokens.get("reasoning")))
    cache_read = max(0, _int(cache_read))
    cache_write = max(0, _int(cache_write))
    return {
        "input": inp,
        "output": outp,
        "reasoning": reasoning,
        "cacheRead": cache_read,
        "cacheWrite": cache_write,
        "total": inp + outp + reasoning + cache_read + cache_write,
    }


def _cost(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def normalize_session(raw: dict) -> dict:
    raw = _dict(raw)
    location = _dict(raw.get("location"))
    time_info = _dict(raw.get("time"))
    title = raw.get("title")
    title = title.strip() if isinstance(title, str) else ""
    parent = raw.get("parentID")
    parent_id = parent if isinstance(parent, str) and parent else None
    directory = location.get("directory") if location else raw.get("directory")
    updated = time_info.get("updated") if time_info else raw.get("updated")
    created = time_info.get("created") if time_info else raw.get("created")
    return {
        "id": str(raw.get("id") or ""),
        "title": title or "(untitled)",
        "directory": str(directory or ""),
        "updated": _int(updated),
        "agent": str(raw.get("agent") or ""),
        "parentID": parent_id,
        "created": _int(created),
        "outcome": str(raw.get("outcome") or ""),
        "cost": _cost(raw.get("cost")),
        "tokens": _tokens(raw.get("tokens")),
    }


def _zero_tokens() -> dict:
    return {
        "input": 0,
        "output": 0,
        "reasoning": 0,
        "cacheRead": 0,
        "cacheWrite": 0,
        "total": 0,
    }


def _add_tokens(into: dict, tokens: Any) -> None:
    tokens = _dict(tokens)
    for key in ("input", "output", "reasoning", "cacheRead", "cacheWrite", "total"):
        into[key] += max(0, _int(tokens.get(key)))


def build_subagents(sessions: Sequence[Any] | None, parent_id: str | None) -> dict:
    """Attribute descendant sessions (OpenCode child sessions via parentID).

    OpenCode spawns subagents as child sessions whose summary carries
    ``parentID``.  Returns totals (count, tokens, cost), per-agent totals and
    a deterministic breadth-first item list (depth 1 = direct child, deeper
    descendants included).  Cycles and malformed entries are ignored.
    """
    result: dict = {
        "count": 0,
        "tokens": _zero_tokens(),
        "cost": 0.0,
        "byAgent": [],
        "items": [],
    }
    if not parent_id or not isinstance(sessions, (list, tuple)):
        return result

    children: dict[str, list[dict]] = {}
    for raw in sessions:
        if not isinstance(raw, dict):
            continue
        item = normalize_session(raw)
        pid = item.get("parentID")
        if pid and item["id"]:
            children.setdefault(pid, []).append(item)
    for pid in children:
        children[pid].sort(key=lambda s: (s.get("created") or 0, s.get("id") or ""))

    seen: set[str] = {parent_id}
    queue: list[tuple[dict, int]] = [
        (child, 1) for child in children.get(parent_id, [])
    ]
    by_agent: dict[str, dict] = {}
    items: list[dict] = []
    while queue:
        item, depth = queue.pop(0)
        sid = item["id"]
        if sid in seen:
            continue
        seen.add(sid)
        entry = {
            "id": sid,
            "title": item["title"],
            "agent": item["agent"],
            "parentID": item.get("parentID"),
            "depth": depth,
            "outcome": item.get("outcome", ""),
            "created": item.get("created", 0),
            "updated": item.get("updated", 0),
            "cost": item.get("cost", 0.0),
            "tokens": dict(item.get("tokens") or _zero_tokens()),
        }
        items.append(entry)
        result["count"] += 1
        _add_tokens(result["tokens"], entry["tokens"])
        result["cost"] += entry["cost"]
        agent = entry["agent"] or "unknown"
        slot = by_agent.get(agent)
        if slot is None:
            slot = {
                "agent": agent,
                "count": 0,
                "cost": 0.0,
                "tokens": _zero_tokens(),
            }
            by_agent[agent] = slot
        slot["count"] += 1
        slot["cost"] += entry["cost"]
        _add_tokens(slot["tokens"], entry["tokens"])
        for child in children.get(sid, []):
            queue.append((child, depth + 1))

    result["cost"] = round(result["cost"], 6)
    result["byAgent"] = []
    for key in sorted(by_agent):
        slot = by_agent[key]
        slot["cost"] = round(slot["cost"], 6)
        result["byAgent"].append(slot)
    result["items"] = items
    return result


def _window(usage: dict) -> dict:
    win = _dict(usage.get("window"))
    measured_raw = _int(win.get("measured"))
    estimated_total = _int(usage.get("estimatedTotal"))
    is_estimated = measured_raw <= 0
    measured = estimated_total if is_estimated else measured_raw
    limit = max(0, _int(win.get("limit")))
    reserve = max(0, _int(win.get("reserve")))

    raw_trigger = win.get("compactionTrigger")
    try:
        trigger = int(raw_trigger) if raw_trigger is not None else None
    except (TypeError, ValueError):
        trigger = None

    if limit > 0:
        used_tokens = min(measured, limit)
        free = limit - used_tokens
        reserve_tokens = min(reserve, free)
        headroom_tokens = free - reserve_tokens
        used_pct = used_tokens / limit * 100
        headroom_pct = headroom_tokens / limit * 100
        reserve_pct = reserve_tokens / limit * 100
        trigger_pct = trigger / limit * 100 if trigger is not None else None
    else:
        used_tokens = measured
        headroom_tokens = 0
        reserve_tokens = 0
        used_pct = 0.0
        headroom_pct = 0.0
        reserve_pct = 0.0
        trigger_pct = None

    return {
        "measured": measured,
        "estimated": is_estimated,
        "limit": limit,
        "trigger": trigger,
        "reserve": reserve,
        "model": _dict(win.get("model")),
        "usedTokens": used_tokens,
        "headroomTokens": headroom_tokens,
        "reserveTokens": reserve_tokens,
        "usedPct": used_pct,
        "headroomPct": headroom_pct,
        "reservePct": reserve_pct,
        "triggerPct": trigger_pct,
        "freeUntilCompaction": max(0, trigger - measured) if trigger is not None else None,
    }


def _content_id(text: str | None) -> str:
    if text is None:
        return "none"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _item_kind(part: dict) -> str:
    """Semantic kind of a context item: user / reasoning / assistant / tool / system."""
    slot = part.get("slot")
    role = part.get("role") if isinstance(part.get("role"), str) else ""
    category = part.get("category") if isinstance(part.get("category"), str) else ""
    ref = _dict(part.get("ref"))
    if category == "compaction" or ref.get("kind") == "compaction":
        return "compaction"
    if slot in ("system", "tools") or role in ("system", "tools"):
        return "system"
    if role == "user":
        return "user"
    if role in ("assistant", "tool"):
        if category == "reasoning" or ref.get("name") == "reasoning":
            return "reasoning"
        if role == "tool" or ref.get("toolName"):
            return "tool"
        return "assistant"
    if role:
        return role
    return "other"


def _subtitle(part: dict) -> str:
    ref = _dict(part.get("ref"))
    role = part.get("role") if isinstance(part.get("role"), str) else ""
    tool_name = ref.get("toolName")
    if isinstance(tool_name, str) and tool_name:
        return f"{tool_name} · {role}" if role else tool_name
    source = ref.get("source")
    if isinstance(source, str) and source:
        return source
    slot = part.get("slot")
    if slot == "system":
        return "system prompt"
    if slot == "tools":
        return "tool schema"
    if role:
        return role
    return "context"


def build_snapshot(
    usage: dict,
    raw: dict,
    context: list[dict],
    session: dict | None = None,
    sessions: Sequence[Any] | None = None,
) -> SnapshotBundle:
    usage = _dict(usage)
    raw = _dict(raw)
    context = context if isinstance(context, list) else []
    raw_parts = raw.get("parts")
    parts = raw_parts if isinstance(raw_parts, list) else []
    steps_raw = usage.get("steps")
    steps = (
        [step for step in steps_raw if isinstance(step, dict)]
        if isinstance(steps_raw, list)
        else []
    )
    prompt = _dict(usage.get("prompt"))
    messages_by_id = {
        message["id"]: message
        for message in context
        if isinstance(message, dict) and isinstance(message.get("id"), str)
    }

    window = _window(usage)
    measured = window["measured"]

    estimated = {group.id: 0 for group in GROUPS}
    buckets = usage.get("buckets")
    if isinstance(buckets, list):
        for bucket in buckets:
            if not isinstance(bucket, dict):
                continue
            group_id = group_for_bucket(bucket.get("id"))
            estimated[group_id] += max(0, _int(bucket.get("tokens")))

    group_ids = [group.id for group in GROUPS]
    allocated = allocate(measured, [estimated[group_id] for group_id in group_ids])
    group_tokens = dict(zip(group_ids, allocated))
    groups: list[dict] = []
    for group in GROUPS:
        tokens = group_tokens[group.id]
        if tokens > 0:
            groups.append(
                {
                    "id": group.id,
                    "label": group.label,
                    "color": group.color,
                    "tokens": tokens,
                    "estimatedTokens": estimated[group.id],
                }
            )

    timeline = build_timeline(steps, parts, context)
    pending_set = set(timeline.pending_parts)
    arrival: dict[int, str] = {index: "pending" for index in timeline.pending_parts}
    for request_key, indices in timeline.request_parts.items():
        for index in indices:
            arrival[index] = request_key

    item_group: dict[int, str] = {}
    raw_tokens: dict[int, int] = {}
    for index, part in enumerate(parts):
        part = part if isinstance(part, dict) else {}
        item_group[index] = group_for_bucket(part.get("category"))
        raw_tokens[index] = max(0, _int(part.get("tokens")))

    group_weights: dict[str, list[int]] = {group.id: [] for group in GROUPS}
    group_indices: dict[str, list[int]] = {group.id: [] for group in GROUPS}
    for index in range(len(parts)):
        if index in pending_set:
            continue
        group_id = item_group[index]
        group_weights[group_id].append(raw_tokens[index])
        group_indices[group_id].append(index)
    group_item_tokens: dict[int, int] = {}
    for group in GROUPS:
        indices = group_indices[group.id]
        values = allocate(group_tokens[group.id], group_weights[group.id])
        for index, value in zip(indices, values):
            group_item_tokens[index] = value

    event_item_tokens: dict[int, int] = {}
    for request in timeline.requests:
        indices = timeline.request_parts.get(request["key"], [])
        if request["added"] <= 0 or not indices:
            continue
        values = allocate(request["added"], [raw_tokens[index] for index in indices])
        for index, value in zip(indices, values):
            event_item_tokens[index] = value
    if timeline.pending_parts:
        values = allocate(
            timeline.pending_tokens,
            [raw_tokens[index] for index in timeline.pending_parts],
        )
        for index, value in zip(timeline.pending_parts, values):
            event_item_tokens[index] = value

    items: dict[str, dict] = {}
    contents: dict[str, dict] = {}
    for index, part in enumerate(parts):
        part = part if isinstance(part, dict) else {}
        key = f"p{index}"
        title = part.get("title")
        text = extract_part_text(part, prompt, messages_by_id)
        sections = extract_part_sections(part, prompt, messages_by_id)
        tool_info = extract_tool_info(part, messages_by_id)
        text_bytes = len(text.encode("utf-8")) if isinstance(text, str) else None
        arrival_key = arrival.get(index, "pending")
        item = {
            "key": key,
            "groupId": item_group[index],
            "kind": _item_kind(part),
            "chars": _int(part.get("chars")),
            "bytes": text_bytes,
            "name": str(title) if title not in (None, "") else "(untitled)",
            "subtitle": _subtitle(part),
            "tokens": group_item_tokens.get(index, 0),
            "eventTokens": event_item_tokens.get(index, 0),
            "arrival": arrival_key,
            "preview": make_preview(text),
            "hasContent": text is not None,
            "contentId": _content_id(text),
        }
        if tool_info is not None:
            tool_info["truncationMarkers"] = truncation_markers(text)
            item["tool"] = tool_info
        items[key] = item
        if text is not None:
            capped, truncated = cap_content(text)
            entry: dict[str, Any] = {"text": capped, "truncated": truncated}
            if sections:
                capped_sections = []
                for section in sections:
                    section_text, section_truncated = cap_content(section["text"])
                    truncated = truncated or section_truncated
                    capped_sections.append(
                        {"label": section["label"], "text": section_text}
                    )
                entry["truncated"] = truncated
                entry["sections"] = capped_sections
            contents[key] = entry

    group_items: dict[str, list[str]] = {group.id: [] for group in GROUPS}
    for index in range(len(parts)):
        key = f"p{index}"
        if items[key]["arrival"] == "pending":
            continue
        group_items[item_group[index]].append(key)
    for group_id in group_items:
        group_items[group_id].sort(key=lambda key: (-items[key]["tokens"], key))

    request_items: dict[str, list[str]] = {}
    for request in timeline.requests:
        key = request["key"]
        if request["added"] <= 0:
            request_items[key] = []
            continue
        request_keys = [f"p{index}" for index in timeline.request_parts.get(key, [])]
        request_keys.sort(key=lambda item_key: (-items[item_key]["eventTokens"], item_key))
        request_items[key] = request_keys

    pending: dict | None = None
    if timeline.pending_parts:
        pending_keys = [f"p{index}" for index in timeline.pending_parts]
        pending_keys.sort(
            key=lambda item_key: (-items[item_key]["eventTokens"], item_key)
        )
        pending = {"tokens": timeline.pending_tokens, "items": pending_keys}

    default_session = {
        "id": str(usage.get("sessionID") or raw.get("sessionID") or ""),
        "title": "(untitled)",
        "directory": "",
        "updated": 0,
    }
    if isinstance(session, dict):
        default_session.update(session)

    through_seq = raw.get("throughSeq")
    if through_seq is None:
        through_seq = usage.get("throughSeq")

    snapshot = {
        "session": default_session,
        "window": window,
        "flags": {
            "compacted": bool(usage.get("compacted")),
            "compactionCount": _int(usage.get("compactionCount")),
            "throughSeq": _int(through_seq),
            "promptSource": "estimated" if window["estimated"] else "live",
        },
        "groups": groups,
        "groupItems": group_items,
        "timeline": {
            "positiveTotal": timeline.positive_total,
            "hasReductions": any(request["added"] == 0 for request in timeline.requests),
        },
        "requests": timeline.requests,
        "requestItems": request_items,
        "pending": pending,
        "items": items,
    }
    snapshot["problems"] = find_problems(snapshot)
    session_id = str(
        usage.get("sessionID")
        or raw.get("sessionID")
        or default_session.get("id")
        or ""
    )
    snapshot["subagents"] = build_subagents(sessions, session_id)
    return SnapshotBundle(snapshot=snapshot, contents=contents)
