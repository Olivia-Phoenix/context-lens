import subprocess

import pytest

from context_lens.opencode import (
    OpenCodeClient,
    OpenCodeProtocolError,
    OpenCodeUnavailable,
    is_valid_session_id,
)


class FakeRunner:
    def __init__(self, stdout="", stderr="", code=0, exc=None):
        self.stdout, self.stderr, self.code, self.exc = stdout, stderr, code, exc
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        if self.exc:
            raise self.exc
        return subprocess.CompletedProcess(args, self.code, self.stdout, self.stderr)


def test_get_only_runs_api_get_and_unwraps_data():
    runner = FakeRunner(stdout='{"data":{"throughSeq":7}}')
    client = OpenCodeClient(binary="opencode-test", runner=runner)
    assert client.get("/api/session/x") == {"throughSeq": 7}
    args, kwargs = runner.calls[0]
    assert args == ["opencode-test", "api", "get", "/api/session/x"]
    assert kwargs["capture_output"] is True and kwargs["text"] is True
    assert kwargs["encoding"] == "utf-8" and "shell" not in kwargs
    with pytest.raises(ValueError):
        client.get("/etc/passwd")


def test_endpoint_paths_and_session_id_validation():
    runner = FakeRunner(stdout='{"data":{}}')
    client = OpenCodeClient(runner=runner)
    client.session_usage("ses_abc123")
    client.session_raw("ses_abc123")
    assert runner.calls[0][0][-1] == "/api/experimental/session/ses_abc123/context/usage?topItems=50&includeText=true"
    assert runner.calls[1][0][-1] == "/api/experimental/session/ses_abc123/context/raw"
    assert is_valid_session_id("ses_abc123") and not is_valid_session_id("ses_abc-123")
    with pytest.raises(ValueError):
        client.session_raw("../etc")


def test_failures_raise_typed_errors():
    with pytest.raises(OpenCodeUnavailable, match="not found"):
        OpenCodeClient(runner=FakeRunner(exc=FileNotFoundError("x"))).get("/api/x")
    with pytest.raises(OpenCodeUnavailable, match="request failed"):
        OpenCodeClient(runner=FakeRunner(code=1, stderr="boom")).get("/api/x")
    with pytest.raises(OpenCodeProtocolError, match="invalid JSON"):
        OpenCodeClient(runner=FakeRunner(stdout="not json")).get("/api/x")
    with pytest.raises(OpenCodeProtocolError):
        OpenCodeClient(runner=FakeRunner(stdout='{"data": 5}')).list_sessions()
