"""Extract readable text for context items, with preview and content caps."""

from __future__ import annotations

import json
from typing import Any

PREVIEW_CHARS = 600
MAX_CONTENT_CHARS = 262144


def make_preview(text: str | None) -> str:
    if not text:
        return ""
    return text[:PREVIEW_CHARS]


def cap_content(text: str) -> tuple[str, bool]:
    return text[:MAX_CONTENT_CHARS], len(text) > MAX_CONTENT_CHARS


def _text_parts(content: list[Any], kind: str) -> list[str]:
    values: list[str] = []
    for entry in content:
        if not isinstance(entry, dict) or entry.get("type") != kind:
            continue
        text = entry.get("text")
        if isinstance(text, str) and text:
            values.append(text)
    return values


def _render_content_part(entry: Any) -> str | None:
    if not isinstance(entry, dict):
        return None
    kind = entry.get("type")
    if kind in ("text", "reasoning"):
        text = entry.get("text")
        return text if isinstance(text, str) and text else None
    if kind != "tool":
        name = entry.get("name") or entry.get("filename")
        if isinstance(name, str) and name:
            return f"[{kind or 'attachment'}: {name}]"
        return None

    name = entry.get("name")
    if not isinstance(name, str) or not name:
        name = "tool"
    input_value = entry.get("input", {})
    try:
        input_text = json.dumps(input_value, indent=2, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        input_text = str(input_value)
    lines = [f"{name} {input_text}"]

    state = entry.get("state")
    if not isinstance(state, dict):
        state = {}
    content = state.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "text":
                text = item.get("text")
                if isinstance(text, str) and text:
                    lines.append(text)
            elif item.get("type") == "file":
                filename = item.get("filename") or item.get("name") or "attachment"
                lines.append(f"[file: {filename}]")
    error = state.get("error")
    if error:
        message = error.get("message") if isinstance(error, dict) else None
        lines.append(message if isinstance(message, str) and message else str(error))
    elif state.get("status") == "error":
        lines.append("[error]")
    return "\n".join(lines)


def _tool_entry(
    part: dict, messages_by_id: dict[str, dict]
) -> dict | None:
    """Find the context content entry backing a tool part, if any."""
    if not isinstance(part, dict) or part.get("slot") != "messages":
        return None
    ref = part.get("ref")
    if not isinstance(ref, dict) or ref.get("kind") != "part":
        return None
    message = messages_by_id.get(ref.get("messageID")) if messages_by_id else None
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if not isinstance(content, list):
        return None
    part_id = ref.get("partID")
    if part_id:
        for entry in content:
            if (
                isinstance(entry, dict)
                and entry.get("type") == "tool"
                and entry.get("id") == part_id
            ):
                return entry
    index = ref.get("index")
    if isinstance(index, int) and not isinstance(index, bool):
        if 0 <= index < len(content):
            entry = content[index]
            if isinstance(entry, dict) and entry.get("type") == "tool":
                return entry
    return None


def extract_tool_info(
    part: dict, messages_by_id: dict[str, dict]
) -> dict | None:
    """Structured outcome metadata for a tool part, else None."""
    try:
        entry = _tool_entry(part, messages_by_id)
        if entry is None:
            return None
        ref = part.get("ref")
        state = entry.get("state") if isinstance(entry.get("state"), dict) else {}
        meta = state.get("metadata") if isinstance(state.get("metadata"), dict) else {}
        name = entry.get("name")
        if not isinstance(name, str) or not name:
            name = ref.get("toolName") if isinstance(ref, dict) else None
        if not isinstance(name, str) or not name:
            name = "tool"
        status = state.get("status")
        if not isinstance(status, str) or not status:
            status = "unknown"
        raw_exit = meta.get("exit")
        exit_code = (
            raw_exit
            if isinstance(raw_exit, int) and not isinstance(raw_exit, bool)
            else None
        )
        error = state.get("error")
        error_message = ""
        if isinstance(error, dict):
            message = error.get("message")
            error_message = message if isinstance(message, str) else str(error)
        elif error:
            error_message = str(error)
        return {
            "name": name,
            "status": status,
            "exit": exit_code,
            "error": bool(error) or status == "error",
            "errorMessage": error_message[:1000],
            "truncated": meta.get("truncated") is True,
            "truncationMarkers": [],
        }
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def truncation_markers(text: str | None) -> list[str]:
    """Recognised boilerplate truncation markers in a tool result text."""
    if not isinstance(text, str) or not text:
        return []
    found: list[str] = []
    lowered = text.lower()
    if "output truncated" in lowered:
        found.append("Output truncated")
    if "results are truncated" in lowered:
        found.append("Results truncated")
    if "[truncated]" in lowered:
        found.append("[truncated]")
    return found


def _compaction_sections(message: dict) -> list[dict]:
    """Labelled text blocks of an OpenCode compaction checkpoint."""
    sections: list[dict] = []
    summary = message.get("summary")
    if isinstance(summary, str) and summary:
        sections.append({"label": "Summary", "text": summary})
    metadata = message.get("metadata")
    if isinstance(metadata, dict):
        recent = metadata.get("recent")
        if isinstance(recent, str) and recent:
            sections.append({"label": "Recent messages", "text": recent})
    return sections


def extract_part_sections(
    part: dict, prompt: dict, messages_by_id: dict[str, dict]
) -> list[dict] | None:
    """Labelled sections for a compaction checkpoint, else None."""
    try:
        if not isinstance(part, dict) or part.get("slot") != "messages":
            return None
        ref = part.get("ref")
        if not isinstance(ref, dict) or ref.get("kind") != "compaction":
            return None
        message = messages_by_id.get(ref.get("messageID")) if messages_by_id else None
        if not isinstance(message, dict):
            return None
        sections = _compaction_sections(message)
        return sections or None
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _extract(part: dict, prompt: dict, messages_by_id: dict[str, dict]) -> str | None:
    if not isinstance(part, dict):
        return None

    direct = part.get("text")
    if isinstance(direct, str) and direct:
        return direct

    slot = part.get("slot")
    prompt = prompt if isinstance(prompt, dict) else {}

    if slot == "system":
        for entry in prompt.get("system") or []:
            if not isinstance(entry, dict):
                continue
            text = entry.get("text")
            if entry.get("label") == part.get("title") and isinstance(text, str) and text:
                return text
        return None

    if slot == "tools":
        blocks: list[str] = []
        for entry in prompt.get("tools") or []:
            if not isinstance(entry, dict):
                continue
            text = entry.get("text")
            if isinstance(text, str) and text:
                label = entry.get("label") or "tool"
                blocks.append(f"## {label}\n{text}")
        return "\n\n".join(blocks) or None

    if slot != "messages":
        return None

    ref = part.get("ref")
    if not isinstance(ref, dict):
        return None
    message = messages_by_id.get(ref.get("messageID")) if messages_by_id else None
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if not isinstance(content, list):
        content = []
    kind = ref.get("kind")

    if kind == "compaction":
        sections = _compaction_sections(message)
        if not sections:
            return None
        return "\n\n".join(
            f"{section['label']}\n{section['text']}" for section in sections
        )

    if kind == "message":
        if message.get("type") == "assistant":
            texts = _text_parts(content, "text")
            if texts:
                return "\n".join(texts)
            thinking = _text_parts(content, "reasoning")
            return "\n".join(thinking) or None
        text = message.get("text")
        if isinstance(text, str) and text:
            return text
        texts = _text_parts(content, "text")
        return "\n".join(texts) or None

    if kind == "part":
        name = ref.get("name")
        if isinstance(name, str) and name and name not in ("reasoning", "text"):
            return f"[attachment: {name}]"

        selected: Any = None
        part_id = ref.get("partID")
        if part_id:
            for entry in content:
                if (
                    isinstance(entry, dict)
                    and entry.get("type") == "tool"
                    and entry.get("id") == part_id
                ):
                    selected = entry
                    break
        index = ref.get("index")
        if selected is None and isinstance(index, int) and not isinstance(index, bool):
            if 0 <= index < len(content):
                selected = content[index]
        return _render_content_part(selected)

    return None


def extract_part_text(
    part: dict, prompt: dict, messages_by_id: dict[str, dict]
) -> str | None:
    """Return readable text for one raw context part, or None if unavailable."""
    try:
        return _extract(part, prompt, messages_by_id)
    except (AttributeError, KeyError, TypeError, ValueError, IndexError):
        return None
