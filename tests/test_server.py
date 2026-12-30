import copy
import http.client
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from context_lens.opencode import OpenCodeError
from context_lens.server import LensHandler, LensService, create_server


class FakeClient:
    def __init__(self, sample_data):
        self.usage, self.raw, self.context = sample_data
        self.calls = []
        self.fail = None
        self.list_sessions_data = [
            {
                "id": "ses_old",
                "title": "Old",
                "location": {"directory": "D:\\work"},
                "time": {"updated": 10},
            },
            {
                "id": "ses_x",
                "title": "Sample",
                "location": {"directory": "D:\\work"},
                "time": {"updated": 30},
            },
            {
                "id": "ses_other",
                "title": "Other",
                "location": {"directory": "D:\\other"},
                "time": {"updated": 20},
            },
            {
                "id": "ses_child",
                "parentID": "ses_x",
                "agent": "general",
                "title": "Child task",
                "location": {"directory": "D:\\work"},
                "time": {"created": 15, "updated": 25},
                "outcome": "succeeded",
                "cost": 0.01,
                "tokens": {
                    "input": 10,
                    "output": 2,
                    "reasoning": 1,
                    "cache": {"read": 100, "write": 0},
                },
            },
        ]

    def _check(self):
        if self.fail is not None:
            raise self.fail

    def list_sessions(self, limit=20):
        self.calls.append(("list_sessions", limit))
        self._check()
        return copy.deepcopy(self.list_sessions_data)

    def session_usage(self, session_id):
        self.calls.append(("session_usage", session_id))
        self._check()
        return copy.deepcopy(self.usage)

    def session_raw(self, session_id):
        self.calls.append(("session_raw", session_id))
        self._check()
        return copy.deepcopy(self.raw)

    def session_context(self, session_id):
        self.calls.append(("session_context", session_id))
        self._check()
        return copy.deepcopy(self.context)


def get_json(url, method="GET"):
    request = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            body = response.read().decode("utf-8")
            try:
                parsed = json.loads(body) if body else None
            except json.JSONDecodeError:
                parsed = body
            return response.status, dict(response.headers), parsed
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8")
        try:
            parsed = json.loads(body) if body else None
        except json.JSONDecodeError:
            parsed = body
        return error.code, dict(error.headers), parsed


@pytest.fixture
def live_server(sample_data):
    fake = FakeClient(sample_data)
    now = [100.0]
    service = LensService(
        fake, default_session="ses_x", cache_ttl=1.0, clock=lambda: now[0]
    )
    httpd = create_server(service, port=0)
    thread = threading.Thread(
        target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        yield base, fake, now, service
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def test_sessions_and_snapshot_endpoints(live_server):
    base, fake, now, _ = live_server
    status, _, body = get_json(base + "/api/sessions")
    assert status == 200
    assert body["data"]["defaultSession"] == "ses_x"
    assert [s["id"] for s in body["data"]["sessions"]] == [
        "ses_x",
        "ses_child",
        "ses_other",
        "ses_old",
    ]
    assert body["data"]["sessions"][0] == {
        "id": "ses_x",
        "title": "Sample",
        "directory": "D:\\work",
        "updated": 30,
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
    assert body["data"]["sessions"][1]["parentID"] == "ses_x"
    assert body["data"]["sessions"][1]["tokens"]["total"] == 113

    status, _, body = get_json(base + "/api/sessions/ses_x/snapshot")
    assert status == 200
    snapshot = body["data"]
    assert snapshot["window"]["measured"] == 100
    assert snapshot["window"]["limit"] == 1000
    assert [g["id"] for g in snapshot["groups"]] == [
        "tools",
        "system",
        "chat",
        "other",
    ]
    assert [r["key"] for r in snapshot["requests"]] == ["10:a1", "20:a2"]
    assert snapshot["session"]["id"] == "ses_x"
    assert snapshot["session"]["title"] == "Sample"
    assert snapshot["session"]["parentID"] is None
    assert snapshot["subagents"]["count"] == 1
    assert snapshot["subagents"]["items"][0]["id"] == "ses_child"
    assert snapshot["subagents"]["tokens"]["total"] == 113
    assert snapshot["problems"] == []
    calls_after_snapshot = len(fake.calls)
    assert [call[0] for call in fake.calls[-3:]] == [
        "session_usage",
        "session_raw",
        "session_context",
    ]

    status, _, _ = get_json(base + "/api/sessions/ses_x/snapshot")
    assert status == 200
    assert len(fake.calls) == calls_after_snapshot

    now[0] += 1.1
    status, _, _ = get_json(base + "/api/sessions/ses_x/snapshot")
    assert status == 200
    # sessions list (for subagent attribution) + usage + raw + context
    assert len(fake.calls) == calls_after_snapshot + 4


def test_content_endpoint_and_unknown_item(live_server):
    base, _, _, _ = live_server
    status, _, body = get_json(base + "/api/sessions/ses_x/items/p2/content")
    assert status == 200
    data = body["data"]
    assert data["key"] == "p2"
    assert "RESULT" in data["text"] and data["truncated"] is False

    for key in ("p999", "not-a-key"):
        status, headers, body = get_json(
            base + f"/api/sessions/ses_x/items/{key}/content"
        )
        assert status == 404 and "error" in body
        assert headers["Content-Type"].startswith("application/json")


def test_content_payload_includes_compaction_sections(sample_data):
    data = copy.deepcopy(sample_data)
    usage, raw, context = data
    raw["parts"].append(
        {
            "index": 4,
            "slot": "messages",
            "wire": "messages[3]",
            "role": "user",
            "category": "compaction",
            "title": "Compaction checkpoint",
            "chars": 14,
            "tokens": 5,
            "offsetTokens": 75,
            "ref": {"kind": "compaction", "messageID": "c1"},
        }
    )
    context.append(
        {
            "id": "c1",
            "type": "compaction",
            "summary": "CHECKPOINT SUMMARY",
            "metadata": {"recent": "RECENT TRANSCRIPT"},
        }
    )
    service = LensService(FakeClient(data), default_session="ses_x")
    payload = service.content("ses_x", "p4")
    assert payload["sections"] == [
        {"label": "Summary", "text": "CHECKPOINT SUMMARY"},
        {"label": "Recent messages", "text": "RECENT TRANSCRIPT"},
    ]
    assert payload["truncated"] is False
    assert "Summary" in payload["text"] and "RECENT TRANSCRIPT" in payload["text"]

    plain = service.content("ses_x", "p2")
    assert "sections" not in plain


def test_invalid_session_and_methods(live_server):
    base, _, _, _ = live_server
    for session_id in ("ses_bad-id", "not-a-session"):
        status, _, body = get_json(base + f"/api/sessions/{session_id}/snapshot")
        assert status == 400 and "error" in body

    status, _, _ = get_json(base + "/api/sessions/ses_x/snapshot", method="POST")
    assert status == 405
    status, _, _ = get_json(base + "/api/nope")
    assert status == 404
    status, _, body = get_json(base + "/api/health")
    assert status == 200 and body["data"] == {"ok": True}


def test_upstream_error_becomes_json_502(live_server):
    base, fake, _, _ = live_server
    fake.fail = OpenCodeError("boom")
    status, headers, body = get_json(base + "/api/sessions/ses_x/snapshot")
    assert status == 502
    assert body["error"]["message"] == "boom"
    assert headers["Content-Type"].startswith("application/json")


def test_concurrent_snapshots_share_one_upstream_fetch(sample_data):
    class BlockingClient(FakeClient):
        def __init__(self, data):
            super().__init__(data)
            self.entered = threading.Event()
            self.gate = threading.Event()

        def session_usage(self, session_id):
            self.calls.append(("session_usage", session_id))
            self.entered.set()
            self.gate.wait(5)
            self._check()
            return copy.deepcopy(self.usage)

    fake = BlockingClient(sample_data)
    service = LensService(fake, cache_ttl=100.0, clock=lambda: 100.0)
    results = []

    def call():
        results.append(service.snapshot("ses_x"))

    first = threading.Thread(target=call)
    first.start()
    assert fake.entered.wait(2)
    second = threading.Thread(target=call)
    second.start()
    time.sleep(0.1)
    usage_calls = [call for call in fake.calls if call[0] == "session_usage"]
    assert len(usage_calls) == 1
    fake.gate.set()
    first.join(5)
    second.join(5)
    assert len(results) == 2
    assert results[0]["window"]["measured"] == 100
    assert len([call for call in fake.calls if call[0] == "session_usage"]) == 1


def test_client_disconnect_during_get_is_swallowed_without_error_response():
    handler = object.__new__(LensHandler)
    handler._route_get = lambda: (_ for _ in ()).throw(
        ConnectionAbortedError("closed")
    )
    calls = []
    handler._send_error = lambda *args: calls.append(args)
    LensHandler.do_GET(handler)
    assert calls == []


def test_disconnect_while_sending_error_is_swallowed():
    handler = object.__new__(LensHandler)
    handler._route_get = lambda: (_ for _ in ()).throw(OpenCodeError("boom"))

    def fail(*args):
        raise ConnectionAbortedError("closed")

    handler._send_error = fail
    LensHandler.do_GET(handler)


def request_with_host(url, host):
    req = urllib.request.Request(url, headers={"Host": host})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def request_without_host(url):
    parsed = urllib.parse.urlsplit(url)
    connection = http.client.HTTPConnection(
        parsed.hostname, parsed.port, timeout=5
    )
    try:
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        connection.putrequest("GET", path, skip_host=True, skip_accept_encoding=True)
        connection.endheaders()
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def test_rejects_foreign_host_header(live_server):
    base, _, _, _ = live_server
    port = urllib.parse.urlsplit(base).port

    for path in (
        "/api/sessions",
        "/api/sessions/ses_x/snapshot",
        "/api/sessions/ses_x/items/p2/content",
        "/api/health",
        "/",
    ):
        status, body = request_with_host(base + path, "evil.example")
        assert status == 400
        payload = json.loads(body)
        assert payload["error"]["code"] == "bad_request"
        assert "sessions" not in payload

    for host in ("127.0.0.1.evil.example", f"evil.example:{port}", ""):
        status, body = request_with_host(base + "/api/health", host)
        assert status == 400
        assert json.loads(body)["error"]["code"] == "bad_request"

    status, body = request_without_host(base + "/api/health")
    assert status == 400
    assert json.loads(body)["error"]["code"] == "bad_request"

    for host in (
        f"127.0.0.1:{port}",
        f"localhost:{port}",
        "127.0.0.1",
        "localhost",
        "LOCALHOST",
    ):
        status, body = request_with_host(base + "/api/health", host)
        assert status == 200
        assert json.loads(body) == {"data": {"ok": True}}


def test_static_assets_served_with_security_headers(live_server):
    base, _, _, _ = live_server
    for path, content_type in (("/", "text/html"), ("/app.js", "text/javascript")):
        status, headers, body = get_json(base + path)
        assert status == 200
        assert headers["Content-Type"].startswith(content_type)
        assert "Context Lens" in body or "use strict" in body
        assert "default-src 'self'" in headers["Content-Security-Policy"]
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["Referrer-Policy"] == "no-referrer"
        assert headers["Cache-Control"] == "no-store"
    status, _, body = get_json(base + "/")
    assert status == 200 and 'id="window-bar"' in body
