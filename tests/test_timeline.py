from context_lens.timeline import build_timeline


def part(mid, tokens, category="chat", slot="messages", kind="part", title="x"):
    ref = {"kind": kind, "messageID": mid} if mid else {"kind": kind}
    return {"slot": slot, "category": category, "tokens": tokens, "title": title, "ref": ref}


def test_attribution_uses_first_step_strictly_after_the_part_message():
    context = [{"id": "u1"}, {"id": "a1"}, {"id": "a2"}, {"id": "u2"}]
    steps = [
        {
            "seq": 10,
            "messageID": "a1",
            "prompt": 100,
            "delta": 100,
            "primary": "chat",
            "label": "first",
        },
        {
            "seq": 20,
            "messageID": "a2",
            "prompt": 150,
            "delta": 50,
            "primary": "skills",
            "label": "brainstorming",
        },
    ]
    parts = [
        part(None, 10, "baseline", "system", "system"),
        part("u1", 5, "chat", kind="message"),
        part("a1", 40, "skills"),
        part("a2", 7),
        part("u2", 3),
    ]
    tl = build_timeline(steps, parts, context)
    assert [r["key"] for r in tl.requests] == ["10:a1", "20:a2"]
    assert tl.request_parts == {"10:a1": [0, 1], "20:a2": [2]}
    assert tl.pending_parts == [3, 4]
    assert tl.positive_total == 150 and tl.pending_tokens == 10
    assert tl.requests[1]["groupId"] == "skills" and tl.requests[1]["color"] == "#ad93fb"


def test_reductions_missing_ids_and_unknown_primary_are_kept_selectable():
    steps = [
        {
            "seq": 1,
            "messageID": "a1",
            "prompt": 100,
            "delta": 100,
            "primary": "mystery",
            "label": "a",
        },
        {
            "seq": 2,
            "messageID": "a2",
            "prompt": 70,
            "delta": -30,
            "primary": "compaction",
            "label": "pruned",
        },
        {"seq": 3, "prompt": 80, "delta": 10, "label": "no id"},
    ]
    tl = build_timeline(steps, [part("a1", 4)], [{"id": "a1"}, {"id": "a2"}])
    assert [r["key"] for r in tl.requests] == ["1:a1", "2:a2", "3:i2"]
    assert [r["added"] for r in tl.requests] == [100, 0, 10]
    assert tl.positive_total == 110
    assert tl.requests[0]["groupId"] == "other" and tl.requests[0]["color"] == "#9ca3af"
    assert tl.requests[1]["groupId"] == "compaction"
    assert tl.requests[2]["groupId"] == "other"
    assert tl.request_parts["2:a2"] == [0] and tl.pending_parts == []


def test_no_steps_puts_everything_in_pending():
    tl = build_timeline([], [part("x", 3), part(None, 2, "baseline", "system")], [])
    assert tl.requests == [] and tl.request_parts == {}
    assert tl.pending_parts == [0, 1] and tl.pending_tokens == 5 and tl.positive_total == 0
