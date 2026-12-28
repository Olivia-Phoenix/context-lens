from context_lens.content import (
    MAX_CONTENT_CHARS,
    PREVIEW_CHARS,
    cap_content,
    extract_part_text,
    make_preview,
)
from context_lens.groups import GROUPS, GROUPS_BY_ID, group_for_bucket


def test_bucket_mapping_and_unknowns():
    assert [g.id for g in GROUPS] == [
        "tools",
        "instructions",
        "skills",
        "system",
        "chat",
        "compaction",
        "other",
    ]
    assert GROUPS_BY_ID["tools"].color == "#f2a33a"
    assert group_for_bucket("codemode") == "tools"
    assert group_for_bucket("agents_global") == "instructions"
    assert group_for_bucket("notices") == "system"
    assert group_for_bucket("compaction") == "compaction"
    assert group_for_bucket("mystery") == "other" and group_for_bucket(None) == "other"


def test_system_prompt_and_tool_schema_text():
    prompt = {
        "system": [{"label": "Base", "text": "BASE"}],
        "tools": [{"label": "read", "text": "READ"}],
    }
    system_part = {
        "slot": "system",
        "title": "Base",
        "category": "baseline",
        "ref": {"kind": "system", "source": "core/system"},
    }
    tools_part = {
        "slot": "tools",
        "title": "Tool definitions (1)",
        "category": "cm_catalog",
        "ref": {"kind": "tools"},
    }
    assert extract_part_text(system_part, prompt, {}) == "BASE"
    assert extract_part_text(tools_part, prompt, {}) == "## read\nREAD"


def test_message_parts_and_html_are_kept_literal():
    messages = {
        "u1": {"id": "u1", "type": "user", "text": "<script>alert(1)</script>"},
        "a1": {
            "id": "a1",
            "type": "assistant",
            "content": [
                {"type": "reasoning", "text": "thinking"},
                {"type": "text", "text": "answer"},
                {
                    "type": "tool",
                    "id": "call_1",
                    "name": "webfetch",
                    "input": {"url": "x"},
                    "state": {
                        "status": "completed",
                        "content": [{"type": "text", "text": "RESULT"}],
                    },
                },
            ],
        },
    }
    user = {
        "slot": "messages",
        "role": "user",
        "ref": {"kind": "message", "messageID": "u1"},
    }
    reasoning = {
        "slot": "messages",
        "role": "assistant",
        "ref": {"kind": "part", "messageID": "a1", "index": 0},
    }
    text = {
        "slot": "messages",
        "role": "assistant",
        "ref": {"kind": "part", "messageID": "a1", "index": 1},
    }
    tool = {
        "slot": "messages",
        "role": "tool",
        "ref": {
            "kind": "part",
            "messageID": "a1",
            "partID": "call_1",
            "toolName": "webfetch",
        },
    }
    assert extract_part_text(user, {}, messages) == "<script>alert(1)</script>"
    assert extract_part_text(reasoning, {}, messages) == "thinking"
    assert extract_part_text(text, {}, messages) == "answer"
    tool_text = extract_part_text(tool, {}, messages)
    assert "webfetch" in tool_text and '"url": "x"' in tool_text and "RESULT" in tool_text


def test_attachment_and_unavailable_content():
    messages = {"a1": {"id": "a1", "type": "assistant", "content": []}}
    image = {
        "slot": "messages",
        "role": "tool",
        "ref": {
            "kind": "part",
            "messageID": "a1",
            "partID": "call_1",
            "index": 1,
            "name": "shot.png",
            "toolName": "execute",
        },
    }
    missing = {
        "slot": "messages",
        "role": "assistant",
        "ref": {"kind": "part", "messageID": "nope", "index": 0},
    }
    assert extract_part_text(image, {}, messages) == "[attachment: shot.png]"
    assert extract_part_text(missing, {}, messages) is None
    assert (
        extract_part_text(
            {
                "slot": "messages",
                "title": "x",
                "ref": {"kind": "part", "messageID": "a1", "index": 99},
            },
            {},
            messages,
        )
        is None
    )


def test_preview_and_content_cap():
    assert make_preview(None) == ""
    assert len(make_preview("x" * 1000)) == PREVIEW_CHARS
    assert cap_content("short") == ("short", False)
    text, truncated = cap_content("x" * (MAX_CONTENT_CHARS + 50))
    assert truncated is True and len(text) == MAX_CONTENT_CHARS
