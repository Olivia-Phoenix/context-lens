from context_lens.model import (
    SnapshotBundle,
    allocate,
    build_snapshot,
    build_subagents,
    normalize_session,
)


def test_allocate_is_exact_largest_remainder():
    assert allocate(100, [1, 1, 1]) == [34, 33, 33]
    assert allocate(10, [0, 0]) == [0, 0]
    assert allocate(7, []) == []
    assert sum(allocate(1000, [1] * 500)) == 1000


def test_sample_snapshot_scales_groups_items_requests_and_pending(sample_data):
    usage, raw, context = sample_data
    bundle = build_snapshot(usage, raw, context)
    assert isinstance(bundle, SnapshotBundle)
    s = bundle.snapshot
    w = s["window"]
    assert (w["measured"], w["estimated"], w["limit"], w["trigger"], w["reserve"]) == (
        100,
        False,
        1000,
        850,
        150,
    )
    assert (w["usedTokens"], w["headroomTokens"], w["reserveTokens"]) == (100, 750, 150)
    assert (
        w["usedPct"],
        w["headroomPct"],
        w["reservePct"],
        w["triggerPct"],
        w["freeUntilCompaction"],
    ) == (10.0, 75.0, 15.0, 85.0, 750)
    assert {g["id"]: g["tokens"] for g in s["groups"]} == {
        "tools": 50,
        "system": 10,
        "chat": 30,
        "other": 10,
    }
    assert sum(g["tokens"] for g in s["groups"]) == 100
    assert [r["key"] for r in s["requests"]] == ["10:a1", "20:a2"]
    assert s["timeline"] == {"positiveTotal": 100, "hasReductions": False}
    p = s["items"]
    assert (
        p["p0"]["groupId"],
        p["p0"]["arrival"],
        p["p0"]["tokens"],
        p["p0"]["eventTokens"],
    ) == ("system", "10:a1", 10, 20)
    assert (p["p1"]["tokens"], p["p1"]["eventTokens"]) == (30, 20)
    assert (p["p2"]["tokens"], p["p2"]["eventTokens"]) == (50, 60)
    assert (p["p3"]["arrival"], p["p3"]["tokens"], p["p3"]["eventTokens"]) == (
        "pending",
        0,
        5,
    )
    assert p["p0"]["preview"] == "BASE" and p["p0"]["hasContent"] is True
    assert "webfetch" in p["p2"]["preview"] and "RESULT" in p["p2"]["preview"]
    assert s["groupItems"] == {
        "tools": ["p2"],
        "instructions": [],
        "skills": [],
        "system": ["p0"],
        "chat": ["p1"],
        "compaction": [],
        "other": [],
    }
    assert s["requestItems"] == {"10:a1": ["p0", "p1"], "20:a2": ["p2"]}
    assert s["pending"] == {"tokens": 5, "items": ["p3"]}
    assert set(bundle.contents) == {"p0", "p1", "p2", "p3"}
    assert (
        bundle.contents["p1"]["text"] == "Hello"
        and bundle.contents["p2"]["truncated"] is False
    )


def test_tool_outcomes_and_problems_are_reported(sample_data):
    import copy

    usage, raw, context = copy.deepcopy(sample_data)
    # p2 is the webfetch tool call in the sample fixture; make it fail and truncate
    tool_entry = context[1]["content"][0]
    tool_entry["state"] = {
        "status": "completed",
        "metadata": {"exit": 1, "truncated": True},
        "content": [
            {
                "type": "text",
                "text": "RESULT\n[Output truncated. Continue reading with offset: 5]",
            }
        ],
    }
    bundle = build_snapshot(usage, raw, context)
    item = bundle.snapshot["items"]["p2"]
    assert item["tool"] == {
        "name": "webfetch",
        "status": "completed",
        "exit": 1,
        "error": False,
        "errorMessage": "",
        "truncated": True,
        "truncationMarkers": ["Output truncated"],
    }
    problems = bundle.snapshot["problems"]
    assert len(problems) == 1
    problem = problems[0]
    assert problem["itemKey"] == "p2"
    assert problem["tool"] == "webfetch"
    assert problem["kind"] == "failed+truncated"
    assert problem["failed"] is True and problem["truncated"] is True
    assert problem["reasons"] == ["exit 1", "metadata: truncated", "Output truncated"]
    assert problem["requestKey"] == "20:a2"
    assert problem["exit"] == 1
    assert problem["bytes"] > 0 and problem["tokens"] > 0

    # clean sample data has no problems
    assert build_snapshot(*sample_data).snapshot["problems"] == []


def test_tool_error_status_is_a_failure_problem(sample_data):
    import copy

    usage, raw, context = copy.deepcopy(sample_data)
    tool_entry = context[1]["content"][0]
    tool_entry["state"] = {
        "status": "error",
        "error": {"message": "edit failed: oldString not found", "type": "EditError"},
    }
    bundle = build_snapshot(usage, raw, context)
    item = bundle.snapshot["items"]["p2"]
    assert item["tool"]["status"] == "error"
    assert item["tool"]["error"] is True
    assert item["tool"]["errorMessage"] == "edit failed: oldString not found"
    problems = bundle.snapshot["problems"]
    assert len(problems) == 1
    assert problems[0]["kind"] == "failed"
    assert problems[0]["reasons"] == ["status: error"]
    assert problems[0]["truncated"] is False
    assert "oldString not found" in bundle.contents["p2"]["text"]


def test_compaction_checkpoint_kind_bytes_and_sections(sample_data):
    import copy

    usage, raw, context = copy.deepcopy(sample_data)
    raw["parts"].append(
        {
            "index": 4,
            "slot": "messages",
            "wire": "messages[3]",
            "role": "user",
            "category": "compaction",
            "title": "Compaction checkpoint",
            "chars": 500,
            "tokens": 20,
            "offsetTokens": 75,
            "ref": {"kind": "compaction", "messageID": "c1"},
        }
    )
    context.append(
        {
            "id": "c1",
            "type": "compaction",
            "summary": "Summary text",
            "metadata": {"recent": "Recent text"},
        }
    )
    bundle = build_snapshot(usage, raw, context)
    item = bundle.snapshot["items"]["p4"]
    assert item["groupId"] == "compaction"
    assert item["kind"] == "compaction"
    assert item["hasContent"] is True
    assert "Summary" in item["preview"] and "Recent text" in item["preview"]
    content = bundle.contents["p4"]
    assert content["sections"] == [
        {"label": "Summary", "text": "Summary text"},
        {"label": "Recent messages", "text": "Recent text"},
    ]
    expected_text = "Summary\nSummary text\n\nRecent messages\nRecent text"
    assert content["text"] == expected_text
    assert item["bytes"] == len(expected_text.encode("utf-8"))
    # ordinary items carry no sections key
    assert "sections" not in bundle.contents["p1"]


def test_estimated_fallback_and_window_edges(sample_data):
    usage, raw, context = sample_data
    usage["window"] = {
        "measured": 0,
        "limit": 80,
        "compactionTrigger": 70,
        "reserve": 30,
    }
    usage["estimatedTotal"] = 90
    s = build_snapshot(usage, raw, context).snapshot
    assert (
        s["window"]["measured"],
        s["window"]["estimated"],
        s["flags"]["promptSource"],
    ) == (90, True, "estimated")
    assert (
        s["window"]["usedTokens"],
        s["window"]["headroomTokens"],
        s["window"]["reserveTokens"],
    ) == (80, 0, 0)
    assert (s["window"]["usedPct"], s["window"]["freeUntilCompaction"]) == (100.0, 0)
    usage["window"] = {"measured": 50, "limit": 0}
    w = build_snapshot(usage, raw, context).snapshot["window"]
    assert (
        w["usedTokens"],
        w["usedPct"],
        w["triggerPct"],
        w["freeUntilCompaction"],
    ) == (50, 0.0, None, None)


def test_reduction_has_no_items_and_fully_attributed_session_has_no_pending(sample_data):
    usage, raw, context = sample_data
    usage["steps"] = [
        {
            "seq": 1,
            "messageID": "a1",
            "prompt": 10,
            "delta": 10,
            "primary": "chat",
            "label": "first",
        },
        {
            "seq": 2,
            "messageID": "a2",
            "prompt": 5,
            "delta": -5,
            "primary": "compaction",
            "label": "pruned",
        },
    ]
    raw["parts"] = [
        raw["parts"][0],
        {
            **raw["parts"][2],
            "ref": {
                "kind": "part",
                "messageID": "a1",
                "partID": "call_1",
                "toolName": "webfetch",
            },
        },
    ]
    context[:] = [{"id": "a1"}, {"id": "a2", "type": "assistant", "content": []}]
    s = build_snapshot(usage, raw, context).snapshot
    assert (
        s["timeline"]["hasReductions"] is True and s["timeline"]["positiveTotal"] == 10
    )
    assert s["pending"] is None and s["requestItems"]["2:a2"] == []
    assert s["items"]["p1"]["arrival"] == "2:a2" and s["items"]["p1"]["eventTokens"] == 0


def test_large_content_is_capped_and_preview_is_short(sample_data):
    usage, raw, context = sample_data
    context[0]["text"] = "<b>" + "x" * 300000
    bundle = build_snapshot(usage, raw, context)
    assert len(bundle.snapshot["items"]["p1"]["preview"]) == 600
    assert (
        len(bundle.contents["p1"]["text"]) == 262144
        and bundle.contents["p1"]["truncated"] is True
    )
    assert bundle.contents["p1"]["text"].startswith("<b>xxx")


def test_item_content_id_tracks_content_not_position(sample_data):
    usage, raw, context = sample_data
    first = build_snapshot(usage, raw, context).snapshot
    assert first["items"]["p0"]["contentId"] != first["items"]["p1"]["contentId"]
    assert first["items"]["p1"]["contentId"] != "none"
    context[0]["text"] = "Changed"
    second = build_snapshot(usage, raw, context).snapshot
    assert second["items"]["p0"]["contentId"] == first["items"]["p0"]["contentId"]
    assert second["items"]["p1"]["contentId"] != first["items"]["p1"]["contentId"]


def test_many_raw_parts_keep_totals_exact(sample_data):
    usage, raw, context = sample_data
    usage["steps"] = [
        {
            "seq": 1,
            "messageID": "a1",
            "prompt": 600,
            "delta": 600,
            "primary": "cm_catalog",
            "label": "bulk",
        }
    ]
    usage["buckets"] = [{"id": "cm_catalog", "tokens": 600}]
    usage["window"]["measured"] = 600
    context[:] = [{"id": "a1", "type": "assistant", "content": []}]
    raw["parts"] = [
        {
            "index": i,
            "slot": "system",
            "role": "system",
            "category": "cm_catalog",
            "title": f"p{i}",
            "tokens": 1,
            "ref": {"kind": "system"},
        }
        for i in range(600)
    ]
    s = build_snapshot(usage, raw, context).snapshot
    assert len(s["items"]) == 600
    assert sum(item["tokens"] for item in s["items"].values()) == 600
    assert sum(item["eventTokens"] for item in s["items"].values()) == 600
    assert len(s["groupItems"]["system"]) == 600


def test_normalize_session():
    raw = {
        "id": "ses_a",
        "title": "",
        "location": {"directory": "D:\\work"},
        "time": {"updated": 42},
    }
    assert normalize_session(raw) == {
        "id": "ses_a",
        "title": "(untitled)",
        "directory": "D:\\work",
        "updated": 42,
        "agent": "",
        "parentID": None,
        "created": 0,
        "outcome": "",
        "cost": 0.0,
        "tokens": {
            "input": 0,
            "output": 0,
            "reasoning": 0,
            "cacheRead": 0,
            "cacheWrite": 0,
            "total": 0,
        },
    }


def test_normalize_session_with_parent_and_tokens():
    raw = {
        "id": "ses_child",
        "parentID": "ses_parent",
        "agent": "general",
        "title": " Review task ",
        "location": {"directory": "D:\\work"},
        "time": {"created": 10, "updated": 20},
        "outcome": "succeeded",
        "cost": 0.5,
        "tokens": {
            "input": 100,
            "output": 20,
            "reasoning": 5,
            "cache": {"read": 300, "write": 7},
        },
    }
    got = normalize_session(raw)
    assert got["parentID"] == "ses_parent"
    assert got["agent"] == "general"
    assert got["title"] == "Review task"
    assert got["created"] == 10
    assert got["updated"] == 20
    assert got["cost"] == 0.5
    assert got["tokens"] == {
        "input": 100,
        "output": 20,
        "reasoning": 5,
        "cacheRead": 300,
        "cacheWrite": 7,
        "total": 432,
    }
    # idempotent on already-normalized summary
    assert normalize_session(got) == got


def test_build_subagents_attribution_and_cycles():
    sessions = [
        {"id": "ses_root", "time": {"created": 0, "updated": 100}},
        {
            "id": "ses_child_b",
            "parentID": "ses_root",
            "agent": "general",
            "title": "Second child",
            "time": {"created": 30, "updated": 40},
            "tokens": {"input": 10, "output": 5, "cache": {"read": 20}},
            "cost": 0.25,
        },
        {
            "id": "ses_child_a",
            "parentID": "ses_root",
            "agent": "general",
            "title": "First child",
            "time": {"created": 10, "updated": 20},
            "tokens": {"input": 100, "output": 10, "reasoning": 5, "cache": {"read": 300}},
            "cost": 0.5,
        },
        {
            "id": "ses_grandchild",
            "parentID": "ses_child_a",
            "agent": "explore",
            "title": "Grandchild",
            "time": {"created": 15, "updated": 18},
            "tokens": {"input": 7, "output": 3, "cache": {"read": 0}},
        },
        {"id": "ses_other", "parentID": "ses_unrelated"},
        "not-a-dict",
        {"id": "ses_cycle", "parentID": "ses_cycle"},
    ]
    got = build_subagents(sessions, "ses_root")
    assert got["count"] == 3
    # breadth-first, children sorted by created then id
    assert [item["id"] for item in got["items"]] == [
        "ses_child_a",
        "ses_child_b",
        "ses_grandchild",
    ]
    assert [item["depth"] for item in got["items"]] == [1, 1, 2]
    assert got["tokens"] == {
        "input": 117,
        "output": 18,
        "reasoning": 5,
        "cacheRead": 320,
        "cacheWrite": 0,
        "total": 460,
    }
    assert got["cost"] == 0.75
    assert [slot["agent"] for slot in got["byAgent"]] == ["explore", "general"]
    assert got["byAgent"][1]["count"] == 2
    assert got["byAgent"][1]["tokens"]["total"] == 450
    # unrelated/degenerate inputs are harmless
    assert build_subagents(sessions, "ses_nothing")["count"] == 0
    assert build_subagents(None, "ses_root")["count"] == 0
    assert build_subagents(sessions, None)["count"] == 0


def test_item_kinds_classify_user_reasoning_assistant_tool_system(sample_data):
    usage, raw, context = sample_data
    snap = build_snapshot(usage, raw, context).snapshot
    assert snap["items"]["p0"]["kind"] == "system"      # system slot
    assert snap["items"]["p1"]["kind"] == "user"        # user message
    assert snap["items"]["p2"]["kind"] == "tool"        # tool role / toolName
    assert snap["items"]["p3"]["kind"] == "assistant"   # assistant text

    # reasoning: assistant part whose category or ref name is reasoning
    raw2 = {
        "sessionID": "ses_x",
        "parts": [
            dict(raw["parts"][3], index=0, category="reasoning",
                 ref={"kind": "part", "messageID": "a2", "index": 0, "name": "reasoning"}),
            dict(raw["parts"][3], index=1, category="chat",
                 ref={"kind": "part", "messageID": "a2", "index": 1}),
        ],
    }
    snap2 = build_snapshot(usage, raw2, context).snapshot
    assert snap2["items"]["p0"]["kind"] == "reasoning"
    assert snap2["items"]["p1"]["kind"] == "assistant"


def test_item_bytes_and_chars_fields(sample_data):
    usage, raw, context = sample_data
    snap = build_snapshot(usage, raw, context).snapshot
    # "Hello": raw chars reported 5, extracted text bytes 5
    assert snap["items"]["p1"]["chars"] == 5
    assert snap["items"]["p1"]["bytes"] == 5
    # extracted tool text exists and is measured in UTF-8 bytes
    assert snap["items"]["p2"]["bytes"] > 0
    assert snap["items"]["p2"]["chars"] == 9
    # a part with non-ASCII text counts bytes, not just codepoints
    raw_utf8 = {
        "sessionID": "ses_x",
        "parts": [
            dict(raw["parts"][1], index=0, title="Caf\u00e9",
                 ref={"kind": "message", "messageID": "u1"}),
        ],
    }
    ctx = [{"id": "u1", "type": "user", "text": "Caf\u00e9 \u2615"}]
    s2 = build_snapshot(usage, raw_utf8, ctx).snapshot
    text = "Caf\u00e9 \u2615"
    assert s2["items"]["p0"]["bytes"] == len(text.encode("utf-8"))
    assert s2["items"]["p0"]["bytes"] > len(text)
    # no extracted content -> bytes is None (raw chars is the fallback)
    raw_missing = {
        "sessionID": "ses_x",
        "parts": [
            dict(raw["parts"][1], index=0, ref={"kind": "message", "messageID": "absent"}),
        ],
    }
    s3 = build_snapshot(usage, raw_missing, []).snapshot
    assert s3["items"]["p0"]["bytes"] is None
    assert s3["items"]["p0"]["chars"] == 5
