from context_lens.content import (
    MAX_CONTENT_CHARS,
    PREVIEW_CHARS,
    cap_content,
    extract_part_sections,
    extract_part_text,
    extract_tool_info,
    make_preview,
    truncation_markers,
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


def test_tool_info_extracts_status_exit_error_and_truncation():
    messages = {
        "a1": {
            "id": "a1",
            "type": "assistant",
            "content": [
                {
                    "type": "tool",
                    "id": "t1",
                    "name": "shell",
                    "state": {
                        "status": "completed",
                        "metadata": {"exit": 1, "truncated": True},
                        "content": [{"type": "text", "text": "RESULT"}],
                    },
                },
                {
                    "type": "tool",
                    "id": "t2",
                    "name": "edit",
                    "state": {
                        "status": "error",
                        "error": {"message": "oldString not found", "type": "x"},
                    },
                },
            ],
        }
    }
    shell = {
        "slot": "messages",
        "role": "tool",
        "ref": {"kind": "part", "messageID": "a1", "partID": "t1", "toolName": "shell"},
    }
    edit = {
        "slot": "messages",
        "role": "tool",
        "ref": {"kind": "part", "messageID": "a1", "partID": "t2", "toolName": "edit"},
    }
    assert extract_tool_info(shell, messages) == {
        "name": "shell",
        "status": "completed",
        "exit": 1,
        "error": False,
        "errorMessage": "",
        "truncated": True,
        "truncationMarkers": [],
    }
    assert extract_tool_info(edit, messages) == {
        "name": "edit",
        "status": "error",
        "exit": None,
        "error": True,
        "errorMessage": "oldString not found",
        "truncated": False,
        "truncationMarkers": [],
    }
    # the rendered tool text shows the readable error message instead of a dict repr
    rendered = extract_part_text(edit, {}, messages)
    assert rendered.endswith("oldString not found")
    assert "EditError" not in rendered and "message" not in rendered
    assert extract_tool_info({"slot": "messages", "ref": {"kind": "message", "messageID": "a1"}}, messages) is None
    assert extract_tool_info(shell, {}) is None


def test_truncation_markers_recognise_tool_boilerplate():
    text = (
        "line\n[Output truncated. Continue reading with offset: 71]\n"
        "(Results are truncated: showing first 40 results. Consider using a more specific path.)\n"
        "[truncated]"
    )
    assert truncation_markers(text) == ["Output truncated", "Results truncated", "[truncated]"]
    assert truncation_markers("normal output") == []
    assert truncation_markers(None) == []


def test_compaction_checkpoint_has_summary_and_recent_sections():
    messages = {
        "c1": {
            "id": "c1",
            "type": "compaction",
            "summary": "CHECKPOINT SUMMARY",
            "metadata": {"recent": "RECENT TRANSCRIPT"},
        }
    }
    part = {
        "slot": "messages",
        "role": "user",
        "category": "compaction",
        "title": "Compaction checkpoint",
        "ref": {"kind": "compaction", "messageID": "c1"},
    }
    assert extract_part_sections(part, {}, messages) == [
        {"label": "Summary", "text": "CHECKPOINT SUMMARY"},
        {"label": "Recent messages", "text": "RECENT TRANSCRIPT"},
    ]
    text = extract_part_text(part, {}, messages)
    assert "Summary\nCHECKPOINT SUMMARY" in text
    assert "Recent messages\nRECENT TRANSCRIPT" in text

    # either field alone still yields a labelled section
    only_summary = {"c2": {"id": "c2", "type": "compaction", "summary": "ONLY S"}}
    part2 = dict(part, ref={"kind": "compaction", "messageID": "c2"})
    assert extract_part_sections(part2, {}, only_summary) == [
        {"label": "Summary", "text": "ONLY S"}
    ]
    only_recent = {
        "c3": {"id": "c3", "type": "compaction", "metadata": {"recent": "ONLY R"}}
    }
    part3 = dict(part, ref={"kind": "compaction", "messageID": "c3"})
    assert extract_part_sections(part3, {}, only_recent) == [
        {"label": "Recent messages", "text": "ONLY R"}
    ]

    # empty, missing, and non-compaction parts yield no sections
    empty = {"c4": {"id": "c4", "type": "compaction", "summary": "", "metadata": {}}}
    part4 = dict(part, ref={"kind": "compaction", "messageID": "c4"})
    assert extract_part_sections(part4, {}, empty) is None
    assert extract_part_text(part4, {}, empty) is None
    missing = dict(part, ref={"kind": "compaction", "messageID": "absent"})
    assert extract_part_sections(missing, {}, messages) is None
    user_part = dict(part, ref={"kind": "message", "messageID": "c1"})
    assert extract_part_sections(user_part, {}, messages) is None


def test_preview_and_content_cap():
    assert make_preview(None) == ""
    assert len(make_preview("x" * 1000)) == PREVIEW_CHARS
    assert cap_content("short") == ("short", False)
    text, truncated = cap_content("x" * (MAX_CONTENT_CHARS + 50))
    assert truncated is True and len(text) == MAX_CONTENT_CHARS
