"""Read-only adapter for the local OpenCode service.

Every call goes through ``opencode api get <path>``. The adapter is the only
module that knows OpenCode endpoint paths and response wrappers.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any, Callable

SESSION_ID_RE = re.compile(r"^ses_[A-Za-z0-9]+$")


class OpenCodeError(RuntimeError):
    """Base class for failures talking to OpenCode."""


class OpenCodeUnavailable(OpenCodeError):
    """The OpenCode CLI or service could not answer the request."""


class OpenCodeProtocolError(OpenCodeError):
    """OpenCode answered, but not with the JSON shape we depend on."""


def is_valid_session_id(value: object) -> bool:
    """Return True when *value* is a syntactically valid OpenCode session id."""
    return isinstance(value, str) and SESSION_ID_RE.fullmatch(value) is not None


class OpenCodeClient:
    """Call the OpenCode local API using only ``opencode api get``."""

    def __init__(
        self,
        binary: str = "opencode",
        timeout: float = 30.0,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ) -> None:
        # Windows finds console scripts such as ``opencode.cmd`` only through
        # PATH/PATHEXT; giving subprocess the resolved path makes the shim work
        # without a shell.
        self.binary = shutil.which(binary) or binary
        self.timeout = timeout
        self.runner = runner

    def get(self, path: str) -> Any:
        if not isinstance(path, str) or not path.startswith("/api/"):
            raise ValueError("OpenCode API path must start with /api/")

        try:
            completed = self.runner(
                [self.binary, "api", "get", path],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=self.timeout,
            )
        except FileNotFoundError as exc:
            raise OpenCodeUnavailable(
                f"OpenCode CLI not found: '{self.binary}'. Is OpenCode installed and on PATH?"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise OpenCodeUnavailable(
                f"OpenCode did not answer within {self.timeout:g}s."
            ) from exc
        except OSError as exc:
            raise OpenCodeUnavailable(f"OpenCode request failed: {exc}") from exc

        if completed.returncode != 0:
            detail = (
                completed.stderr
                or completed.stdout
                or f"exit code {completed.returncode}"
            ).strip()
            raise OpenCodeUnavailable(f"OpenCode request failed: {detail}")

        try:
            body = json.loads(completed.stdout)
        except (json.JSONDecodeError, TypeError) as exc:
            raise OpenCodeProtocolError("OpenCode returned invalid JSON.") from exc

        if isinstance(body, dict) and "data" in body:
            return body["data"]
        return body

    @staticmethod
    def _session_id(session_id: str) -> str:
        if not is_valid_session_id(session_id):
            raise ValueError(f"Invalid OpenCode session id: {session_id!r}")
        return session_id

    def list_sessions(self, limit: int = 20) -> list[dict]:
        data = self.get(f"/api/session?limit={int(limit)}")
        if not isinstance(data, list):
            raise OpenCodeProtocolError("Unexpected sessions response from OpenCode.")
        return data

    def session_usage(self, session_id: str) -> dict:
        sid = self._session_id(session_id)
        data = self.get(
            f"/api/experimental/session/{sid}/context/usage?includeText=true"
        )
        if not isinstance(data, dict):
            raise OpenCodeProtocolError(
                "Unexpected context usage response from OpenCode."
            )
        return data

    def session_raw(self, session_id: str) -> dict:
        sid = self._session_id(session_id)
        data = self.get(f"/api/experimental/session/{sid}/context/raw")
        if not isinstance(data, dict):
            raise OpenCodeProtocolError(
                "Unexpected context raw response from OpenCode."
            )
        return data

    def session_context(self, session_id: str) -> list[dict]:
        sid = self._session_id(session_id)
        data = self.get(f"/api/session/{sid}/context")
        if not isinstance(data, list):
            raise OpenCodeProtocolError(
                "Unexpected session context response from OpenCode."
            )
        return data
