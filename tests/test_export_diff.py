"""Export / diff tests: JSON export document, subagent diff, CLI subcommands."""

from __future__ import annotations

import copy
import json
import re

import pytest

from context_lens import cli
from context_lens.diffing import diff_exports, format_diff_text
from context_lens.exporting import build_export, validate_export


class FakeClient:
    """Minimal read-only client over synthetic sample data (ses_x)."""

    def __init__(self, sample_data):
        usage, raw, context = sample_data
        self.usage, self.raw, self.context = usage, raw, context
        self.sessions = [
            {
                "id": "ses_x",
                "title": "Sample",
                "location": {"directory": "D:\\work"},
                "time": {"created": 1, "updated": 30},
                "agent": "build",
                "outcome": "succeeded",
                "cost": 0.0,
                "tokens": {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}},
            },
            {
                "id": "ses_child",
                "parentID": "ses_x",
                "title": "Child task",
                "agent": "general",
                "location": {"directory": "D:\\work"},
                "time": {"created": 5, "updated": 25},
                "outcome": "succeeded",
                "cost": 0.02,
                "tokens": {"input": 100, "output": 10, "reasoning": 5, "cache": {"read": 50, "write": 0}},
            },
            {
                "id": "ses_child2",
                "parentID": "ses_x",
                "title": "Second child",
                "agent": "general",
                "location": {"directory": "D:\\work"},
                "time": {"created": 6, "updated": 26},
                "outcome": "succeeded",
                "cost": 0.01,
                "tokens": {"input": 20, "output": 2, "reasoning": 0, "cache": {"read": 0, "write": 0}},
            },
        ]

    def list_sessions(self, limit=100):
        return copy.deepcopy(self.sessions)

    def session_usage(self, session_id):
        return copy.deepcopy(self.usage)

    def session_raw(self, session_id):
        return copy.deepcopy(self.raw)

    def session_context(self, session_id):
        return copy.deepcopy(self.context)


@pytest.fixture
def fake(sample_data):
    return FakeClient(sample_data)


def test_build_export_document(fake):
    export = build_export(fake, "ses_x")
    assert export["format"] == "context-lens-export"
    assert export["version"] == 1
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", export["exportedAt"])
    assert export["session"]["id"] == "ses_x"
    assert export["session"]["title"] == "Sample"
    snap = export["snapshot"]
    assert snap["window"]["measured"] == 100
    assert snap["subagents"]["count"] == 2
    assert snap["subagents"]["tokens"]["total"] == 187  # child 165 + child2 22
    assert export["contents"]["p2"]["text"].endswith("RESULT")
    assert validate_export(export) is export
    assert validate_export(json.loads(json.dumps(export))) == export


def test_validate_export_rejects_bad_input():
    good = {"format": "context-lens-export", "version": 1, "snapshot": {}, "contents": {}}
    assert validate_export(good) is good
    for bad in (
        [],
        "nope",
        {},
        {"format": "other", "version": 1, "snapshot": {}, "contents": {}},
        {"format": "context-lens-export", "version": 2, "snapshot": {}, "contents": {}},
        {"format": "context-lens-export", "version": 1, "snapshot": [], "contents": {}},
        {"format": "context-lens-export", "version": 1, "snapshot": {}, "contents": []},
    ):
        with pytest.raises(ValueError):
            validate_export(bad)


def _mutate(old):
    """Build a 'new' export from an old one with one change of each kind."""
    new = copy.deepcopy(old)
    snap = new["snapshot"]
    snap["window"]["measured"] += 100
    snap["window"]["usedTokens"] += 100
    for group in snap["groups"]:
        if group["id"] == "chat":
            group["tokens"] += 50
    # remove p0, change p2 tokens/content, add p99
    del snap["items"]["p0"]
    snap["groupItems"]["system"] = [k for k in snap["groupItems"]["system"] if k != "p0"]
    snap["items"]["p2"]["tokens"] += 30
    snap["items"]["p2"]["contentId"] = "changed-content-id"
    snap["items"]["p99"] = {
        "key": "p99",
        "groupId": "chat",
        "name": "New item",
        "subtitle": "new",
        "tokens": 12,
        "eventTokens": 12,
        "arrival": "pending",
        "preview": "new",
        "hasContent": False,
        "contentId": "none",
    }
    snap["pending"]["items"].append("p99")
    snap["pending"]["tokens"] += 12
    snap["requests"][0]["delta"] += 10
    snap["requests"][0]["added"] += 10
    snap["requests"].append(
        {
            "key": "30:a3",
            "seq": 30,
            "messageID": "a3",
            "prompt": 200,
            "delta": 40,
            "added": 40,
            "label": "third",
            "primary": "chat",
            "groupId": "chat",
            "color": "#fb7b8f",
        }
    )
    # subagent change: child grows, child2 disappears, a new child appears
    snap["subagents"]["items"][0]["tokens"]["input"] += 50
    snap["subagents"]["items"][0]["tokens"]["total"] += 50
    snap["subagents"]["items"].pop(1)
    snap["subagents"]["items"].append(
        {
            "id": "ses_child3",
            "title": "Fresh child",
            "agent": "explore",
            "parentID": "ses_x",
            "depth": 1,
            "outcome": "succeeded",
            "created": 7,
            "updated": 8,
            "cost": 0.0,
            "tokens": {"input": 1, "output": 0, "reasoning": 0, "cacheRead": 0, "cacheWrite": 0, "total": 1},
        }
    )
    snap["subagents"]["count"] = 2
    snap["subagents"]["tokens"]["total"] += 50 - 22 + 1
    return new


def test_diff_exports_fields(fake):
    old = build_export(fake, "ses_x")
    new = _mutate(old)
    diff = diff_exports(old, new)
    assert diff["format"] == "context-lens-diff"
    assert diff["version"] == 1
    assert diff["oldSession"] == diff["newSession"] == "ses_x"

    w = diff["window"]
    assert w["delta"] == {"measured": 100, "usedTokens": 100, "limit": 0}
    assert w["estimatedChanged"] is False

    assert [g["id"] for g in diff["groups"]] == ["chat"]
    assert diff["groups"][0]["delta"] == 50

    items = diff["items"]
    assert [row["key"] for row in items["added"]] == ["p99"]
    assert items["added"][0]["tokens"] == 12
    assert [row["key"] for row in items["removed"]] == ["p0"]
    assert [row["key"] for row in items["changed"]] == ["p2"]
    assert items["changed"][0]["delta"] == 30
    assert items["changed"][0]["contentChanged"] is True

    reqs = diff["requests"]
    assert [row["key"] for row in reqs["added"]] == ["30:a3"]
    assert [row["key"] for row in reqs["changed"]] == ["10:a1"]
    assert reqs["changed"][0]["deltaChange"] == 10

    sub = diff["subagents"]
    assert sub["beforeCount"] == 2 and sub["afterCount"] == 2
    assert sub["tokensDelta"] == 50 - 22 + 1
    assert [row["id"] for row in sub["changed"]] == ["ses_child"]
    assert sub["changed"][0]["delta"] == 50
    assert [row["id"] for row in sub["removed"]] == ["ses_child2"]
    assert [row["id"] for row in sub["added"]] == ["ses_child3"]

    text = format_diff_text(diff)
    assert "window: used 100 -> 200 (+100)" in text
    assert "groups (1 changed):" in text and "chat: " in text
    assert "items: +1 added, -1 removed, 1 changed" in text
    assert "  + p99 'New item' (chat) 12" in text
    assert "  - p0 'Base' (system) 10" in text
    assert "  ~ p2 'webfetch'" in text and "content changed" in text
    assert "requests: +1 added, -0 removed, 1 changed" in text
    assert "subagents: 2 -> 2, tokens 187 -> 216 (+29)" in text
    assert "  + ses_child3 'Fresh child' (explore) 1" in text
    assert "  - ses_child2 'Second child' (general) 22" in text


def test_diff_identical_exports_is_empty(fake):
    old = build_export(fake, "ses_x")
    diff = diff_exports(old, copy.deepcopy(old))
    assert diff["window"]["delta"] == {"measured": 0, "usedTokens": 0, "limit": 0}
    assert diff["groups"] == []
    assert diff["items"] == {"added": [], "removed": [], "changed": []}
    assert diff["requests"] == {"added": [], "removed": [], "changed": []}
    assert diff["subagents"]["tokensDelta"] == 0
    assert diff["subagents"]["added"] == []
    assert diff["subagents"]["removed"] == []
    assert diff["subagents"]["changed"] == []
    text = format_diff_text(diff)
    assert "groups: unchanged" in text
    assert "items: +0 added, -0 removed, 0 changed" in text


def test_diff_rejects_invalid_export(fake):
    old = build_export(fake, "ses_x")
    with pytest.raises(ValueError):
        diff_exports({"format": "nope"}, old)
    with pytest.raises(ValueError):
        diff_exports(old, {"format": "context-lens-export", "version": 99})


def test_cli_diff_text_and_json(fake, tmp_path, capsys):
    old = build_export(fake, "ses_x")
    new = _mutate(old)
    old_path = tmp_path / "old.json"
    new_path = tmp_path / "new.json"
    old_path.write_text(json.dumps(old), encoding="utf-8")
    new_path.write_text(json.dumps(new), encoding="utf-8")

    assert cli.main(["diff", str(old_path), str(new_path)]) == 0
    out = capsys.readouterr().out
    assert "window: used 100 -> 200 (+100)" in out
    assert "items: +1 added, -1 removed, 1 changed" in out

    assert cli.main(["diff", "--json", str(old_path), str(new_path)]) == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["format"] == "context-lens-diff"
    assert parsed["window"]["delta"]["measured"] == 100

    assert cli.main(["diff", str(old_path), str(tmp_path / "missing.json")]) == 2
    assert "cannot read" in capsys.readouterr().err
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    assert cli.main(["diff", str(old_path), str(bad)]) == 2
    assert "not valid JSON" in capsys.readouterr().err
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps({"format": "other"}), encoding="utf-8")
    assert cli.main(["diff", str(old_path), str(wrong)]) == 2
    assert "not a Context Lens export" in capsys.readouterr().err


def test_cli_export_to_file_and_stdout(fake, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli, "OpenCodeClient", lambda binary="opencode": fake)
    out_path = tmp_path / "export.json"
    rc = cli.main(["export", "--session", "ses_x", "--out", str(out_path)])
    assert rc == 0
    data = json.loads(out_path.read_text(encoding="utf-8"))
    assert data["format"] == "context-lens-export"
    assert data["session"]["id"] == "ses_x"
    assert data["snapshot"]["subagents"]["count"] == 2
    assert "exported ses_x" in capsys.readouterr().err

    rc = cli.main(["export", "--session", "ses_x"])
    assert rc == 0
    from_stdout = json.loads(capsys.readouterr().out)
    assert from_stdout["format"] == "context-lens-export"
    assert from_stdout["snapshot"]["window"]["measured"] == 100

    # Default session resolution uses list_sessions (cwd/env fallback).
    monkeypatch.setenv("OPENCODE_SESSION_ID", "ses_x")
    rc = cli.main(["export"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["session"]["id"] == "ses_x"

    rc = cli.main(["export", "--session", "bad id"])
    assert rc == 2
    assert "Invalid OpenCode session id" in capsys.readouterr().err

    rc = cli.main(["export", "--session", "ses_x", "--out", str(tmp_path / "no" / "dir" / "x.json")])
    assert rc == 1
    assert "cannot write" in capsys.readouterr().err
