"""Timeline requests and arrival attribution for raw context parts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .groups import GROUPS_BY_ID, group_for_bucket


@dataclass(frozen=True)
class TimelineBuild:
    requests: list[dict]
    request_parts: dict[str, list[int]]
    pending_parts: list[int]
    positive_total: int
    pending_tokens: int


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _optional_id(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def build_timeline(
    steps: list[dict], parts: list[dict], context_messages: list[dict]
) -> TimelineBuild:
    """Build request rows and attribute each raw part to its arrival.

    A raw part arrives at the first request whose assistant message occurs
    strictly after the part's message in active-context order. Prompt/system
    parts arrive at the first request. Everything with no following request is
    pending for the next request.
    """
    requests: list[dict] = []
    request_parts: dict[str, list[int]] = {}
    seen_keys: set[str] = set()

    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            step = {}
        seq = _int(step.get("seq"))
        message_id = _optional_id(step.get("messageID"))
        key = f"{seq}:{message_id or f'i{index}'}"
        if key in seen_keys:
            key = f"{key}~{index}"
        seen_keys.add(key)

        primary = step.get("primary") if isinstance(step.get("primary"), str) else None
        group_id = group_for_bucket(primary)
        delta = _int(step.get("delta"))
        requests.append(
            {
                "key": key,
                "seq": seq,
                "messageID": message_id,
                "prompt": _int(step.get("prompt")),
                "delta": delta,
                "added": max(delta, 0),
                "label": str(step.get("label") or ""),
                "primary": primary,
                "groupId": group_id,
                "color": GROUPS_BY_ID[group_id].color,
            }
        )
        request_parts[key] = []

    pending_parts: list[int] = []

    if not requests:
        pending_parts = list(range(len(parts)))
    else:
        positions: dict[str, int] = {}
        for index, message in enumerate(context_messages):
            if isinstance(message, dict):
                message_id = message.get("id")
                if isinstance(message_id, str) and message_id and message_id not in positions:
                    positions[message_id] = index

        step_positions: list[int | None] = []
        for request in requests:
            message_id = request["messageID"]
            step_positions.append(positions.get(message_id) if message_id else None)

        for index, part in enumerate(parts):
            target: int | None = 0
            if isinstance(part, dict) and part.get("slot") == "messages":
                ref = part.get("ref")
                ref = ref if isinstance(ref, dict) else {}
                message_id = ref.get("messageID")
                if isinstance(message_id, str) and message_id in positions:
                    part_position = positions[message_id]
                    target = None
                    for step_index, step_position in enumerate(step_positions):
                        if step_position is not None and step_position > part_position:
                            target = step_index
                            break
            if target is None:
                pending_parts.append(index)
            else:
                request_parts[requests[target]["key"]].append(index)

    pending_tokens = 0
    for index in pending_parts:
        part = parts[index]
        if isinstance(part, dict):
            pending_tokens += _int(part.get("tokens"))

    return TimelineBuild(
        requests=requests,
        request_parts=request_parts,
        pending_parts=pending_parts,
        positive_total=sum(request["added"] for request in requests),
        pending_tokens=pending_tokens,
    )
