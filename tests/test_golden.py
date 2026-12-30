"""Golden tests over recorded OpenCode API fixtures.

The fixtures under ``tests/fixtures/opencode/`` are **sanitized synthetic**
payloads shaped like real ``opencode api get`` responses (recorded 2026-12-30
from the local OpenCode V2 service; all text, ids and paths replaced). They
exist so the adapter + normalizer stay pinned to the exact response shapes of
the (experimental) endpoints without needing a live service in the gate.

Regenerate the golden files after an intentional output change::

    UPDATE_GOLDEN=1 uv run pytest tests/test_golden.py
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from context_lens.model import build_snapshot, normalize_session
from context_lens.opencode import OpenCodeClient

FIXTURES = Path(__file__).parent / "fixtures" / "opencode"
SCENARIOS = ("basic", "estimated")


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: Any) -> None:
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


class _FakeRunner:
    """Stands in for ``opencode api get <path>`` with fixture responses."""

    def __init__(self, responses: dict[str, Any]) -> None:
        self.responses = responses
        self.commands: list[list[str]] = []

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.commands.append(list(cmd))
        path = cmd[-1]
        if path not in self.responses:
            return subprocess.CompletedProcess(cmd, 1, "", f"unexpected path {path}")
        return subprocess.CompletedProcess(
            cmd, 0, json.dumps({"data": self.responses[path]}), ""
        )


def _fixture_client(scenario: str) -> tuple[OpenCodeClient, _FakeRunner, dict[str, Any]]:
    folder = FIXTURES / scenario
    usage = _load(folder / "usage.json")
    raw = _load(folder / "raw.json")
    context = _load(folder / "context.json")
    sessions = _load(FIXTURES / "sessions.json")
    sid = usage["sessionID"]
    responses = {
        "/api/session?limit=20": sessions,
        f"/api/experimental/session/{sid}/context/usage?includeText=true": usage,
        f"/api/experimental/session/{sid}/context/raw": raw,
        f"/api/session/{sid}/context": context,
    }
    runner = _FakeRunner(responses)
    client = OpenCodeClient(binary="opencode-fixture", runner=runner)
    return client, runner, {
        "usage": usage,
        "raw": raw,
        "context": context,
        "sessions": sessions,
    }


def _update_golden() -> bool:
    return bool(os.environ.get("UPDATE_GOLDEN"))


def test_sessions_fixture_golden() -> None:
    sessions = _load(FIXTURES / "sessions.json")
    got = [normalize_session(item) for item in sessions]
    golden = FIXTURES / "sessions_golden.json"
    if _update_golden():
        _write(golden, got)
        return
    assert got == _load(golden)
    by_id = {item["id"]: item for item in got}
    assert by_id["ses_fixtureAlpha000000000001"]["title"] == "Fixture alpha"
    assert by_id["ses_fixtureBravo000000000002"]["title"] == "(untitled)"
    assert (
        by_id["ses_fixtureAlphaKid000000001"]["parentID"]
        == "ses_fixtureAlpha000000000001"
    )


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_fixture_shapes_match_contract(scenario: str) -> None:
    """The recorded shapes still carry the fields the adapter and model read."""
    folder = FIXTURES / scenario
    usage = _load(folder / "usage.json")
    raw = _load(folder / "raw.json")
    context = _load(folder / "context.json")

    for key in ("sessionID", "throughSeq", "compacted", "compactionCount",
                "estimatedTotal", "window", "prompt", "buckets", "steps"):
        assert key in usage, f"usage.{key} missing"
    for key in ("measured", "limit", "compactionTrigger", "reserve", "model"):
        assert key in usage["window"], f"usage.window.{key} missing"
    assert isinstance(usage["prompt"].get("system"), list)
    assert isinstance(usage["prompt"].get("tools"), list)
    for bucket in usage["buckets"]:
        assert {"id", "tokens"} <= bucket.keys()
    for step in usage["steps"]:
        assert {"seq", "messageID", "prompt", "delta", "primary", "label"} <= step.keys()

    assert raw["sessionID"] == usage["sessionID"]
    for key in ("throughSeq", "parts"):
        assert key in raw, f"raw.{key} missing"
    for part in raw["parts"]:
        assert {"index", "slot", "role", "category", "title", "tokens", "ref"} <= part.keys()
        assert isinstance(part["ref"], dict)

    assert isinstance(context, list)
    for message in context:
        assert {"id", "type"} <= message.keys()


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_scenario_golden(scenario: str) -> None:
    """Drive the adapter with fixture responses and compare to golden output."""
    client, runner, fx = _fixture_client(scenario)
    folder = FIXTURES / scenario
    usage_fixture = _load(folder / "usage.json")
    sid = usage_fixture["sessionID"]

    sessions = client.list_sessions(limit=20)
    session = next(
        normalize_session(item) for item in sessions if item.get("id") == sid
    )
    usage = client.session_usage(sid)
    raw = client.session_raw(sid)
    context = client.session_context(sid)

    # The adapter only ever uses the read-only GET verb, even through fixtures.
    assert runner.commands
    assert all(cmd[1:3] == ["api", "get"] for cmd in runner.commands)

    bundle = build_snapshot(usage, raw, context, session, sessions=fx["sessions"])
    snap_path = folder / "golden_snapshot.json"
    contents_path = folder / "golden_contents.json"
    if _update_golden():
        _write(snap_path, bundle.snapshot)
        _write(contents_path, bundle.contents)
        return
    assert bundle.snapshot == _load(snap_path)
    assert bundle.contents == _load(contents_path)


def test_basic_scenario_semantics() -> None:
    client, _, fx = _fixture_client("basic")
    sid = "ses_fixtureAlpha000000000001"
    session = next(
        normalize_session(item)
        for item in client.list_sessions(limit=20)
        if item.get("id") == sid
    )
    bundle = build_snapshot(
        client.session_usage(sid),
        client.session_raw(sid),
        client.session_context(sid),
        session,
        sessions=fx["sessions"],
    )
    snap = bundle.snapshot
    assert snap["window"]["estimated"] is False
    assert snap["window"]["measured"] == 2300
    assert snap["flags"]["promptSource"] == "live"
    assert snap["flags"]["compacted"] is False
    assert snap["flags"]["throughSeq"] == 42
    assert snap["timeline"]["hasReductions"] is False
    assert snap["pending"] is not None
    # two requests: the first gets the prompt/system items, the second gets msg_a1's parts
    assert [req["seq"] for req in snap["requests"]] == [1, 2]
    assert set(snap["requestItems"]["1:msg_fix_a1"]) == {"p0", "p1", "p2", "p3"}
    assert set(snap["requestItems"]["2:msg_fix_a2"]) == {"p4", "p5"}
    assert set(snap["pending"]["items"]) == {"p6", "p7", "p8"}
    # every part here has readable content in this scenario
    assert all(item["hasContent"] for item in snap["items"].values())
    assert snap["problems"] == []
    assert snap["items"]["p8"]["tool"]["name"] == "shell"
    assert snap["items"]["p8"]["tool"]["exit"] == 0
    assert snap["items"]["p8"]["tool"]["truncated"] is False
    # semantic kinds drive the per-item colors (user input vs agent reasoning)
    assert {key: item["kind"] for key, item in snap["items"].items()} == {
        "p0": "system",
        "p1": "system",
        "p2": "system",
        "p3": "user",
        "p4": "reasoning",
        "p5": "assistant",
        "p6": "user",
        "p7": "reasoning",
        "p8": "tool",
    }
    # byte sizes: exact UTF-8 bytes of extracted content, raw chars alongside
    assert snap["items"]["p3"]["chars"] == 13
    assert snap["items"]["p3"]["bytes"] == 13          # "Hello fixture"
    assert snap["items"]["p4"]["bytes"] == 24          # "Thinking about greeting."
    assert snap["items"]["p5"]["bytes"] == 8           # "Hi there"
    assert snap["items"]["p8"]["bytes"] > 0            # tool text extracted
    # subagents: child (depth 1) and grandchild (depth 2) attributed to alpha
    subs = snap["subagents"]
    assert subs["count"] == 2
    assert [item["id"] for item in subs["items"]] == [
        "ses_fixtureAlphaKid000000001",
        "ses_fixtureAlphaKid000000002",
    ]
    assert [item["depth"] for item in subs["items"]] == [1, 2]
    assert [item["agent"] for item in subs["items"]] == ["general", "explore"]
    assert subs["tokens"]["total"] == 785
    assert subs["tokens"]["input"] == 150
    assert subs["tokens"]["cacheRead"] == 600
    assert subs["cost"] == 0.012
    assert [slot["agent"] for slot in subs["byAgent"]] == ["explore", "general"]


def test_estimated_compacted_scenario_semantics() -> None:
    client, _, fx = _fixture_client("estimated")
    sid = "ses_fixtureBravo000000000002"
    session = next(
        normalize_session(item)
        for item in client.list_sessions(limit=20)
        if item.get("id") == sid
    )
    bundle = build_snapshot(
        client.session_usage(sid),
        client.session_raw(sid),
        client.session_context(sid),
        session,
        sessions=fx["sessions"],
    )
    snap = bundle.snapshot
    assert snap["window"]["estimated"] is True
    assert snap["window"]["measured"] == 1500  # estimatedTotal fallback
    assert snap["flags"]["promptSource"] == "estimated"
    assert snap["flags"]["compacted"] is True
    assert snap["flags"]["compactionCount"] == 1
    assert snap["timeline"]["hasReductions"] is True
    assert any(group["id"] == "compaction" for group in snap["groups"])
    # the negative-delta request contributes no items; the msg_b1 part arrives there
    keys = [req["key"] for req in snap["requests"]]
    assert keys == ["5:msg_fix_b1", "7:msg_fix_b2"]
    assert set(snap["requestItems"][keys[0]]) == {"p0", "p1"}
    assert snap["requestItems"][keys[1]] == []
    assert set(snap["pending"]["items"]) == {"p3"}
    assert {key: item["kind"] for key, item in snap["items"].items()} == {
        "p0": "system",
        "p1": "user",
        "p2": "reasoning",
        "p3": "assistant",
    }
    subs = snap["subagents"]
    assert subs["count"] == 1
    assert subs["items"][0]["id"] == "ses_fixtureBravoKid0000000001"
    assert subs["items"][0]["depth"] == 1
    assert subs["tokens"]["total"] == 45
