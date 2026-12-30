"""Local HTTP server and snapshot cache for Context Lens."""

from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .model import SnapshotBundle, build_snapshot, normalize_session
from .opencode import OpenCodeError, is_valid_session_id

WEB_DIR = Path(__file__).resolve().parent / "web"

STATIC_FILES: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/logic.js": ("logic.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}

SECURITY_HEADERS: dict[str, str] = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'"
    ),
}

SESSIONS_LIMIT = 100

SNAPSHOT_RE = re.compile(r"^/api/sessions/([^/]+)/snapshot$")
CONTENT_RE = re.compile(r"^/api/sessions/([^/]+)/items/([^/]+)/content$")
ITEM_KEY_RE = re.compile(r"^p\d+$")
LOOPBACK_HOST_RE = re.compile(
    r"^(127\.0\.0\.1|localhost)(?::([0-9]+))?$", re.IGNORECASE
)


class BadRequest(ValueError):
    """The request named an invalid session or item."""


class NotFound(LookupError):
    """The request named something the current snapshot does not contain."""


class LensService:
    """Read-only service layer with a short per-session cache."""

    def __init__(
        self,
        client: Any,
        default_session: str | None = None,
        cache_ttl: float = 1.0,
        clock: Any = time.monotonic,
    ) -> None:
        self.client = client
        self.default_session = default_session
        self.cache_ttl = cache_ttl
        self.clock = clock
        self._lock = threading.Lock()
        self._bundles: dict[str, tuple[float, SnapshotBundle]] = {}
        self._inflight: dict[str, threading.Event] = {}
        self._sessions: tuple[float, list[dict]] | None = None

    @staticmethod
    def _validate(session_id: str) -> str:
        if not is_valid_session_id(session_id):
            raise BadRequest(f"Invalid OpenCode session id: {session_id!r}")
        return session_id

    def sessions(self) -> list[dict]:
        now = self.clock()
        with self._lock:
            if self._sessions is not None and now - self._sessions[0] < self.cache_ttl:
                return [dict(session) for session in self._sessions[1]]

        # Ask for enough sessions to see subagent children of recent sessions.
        raw_sessions = self.client.list_sessions(limit=SESSIONS_LIMIT)
        summaries: list[dict] = []
        if isinstance(raw_sessions, list):
            for item in raw_sessions:
                if isinstance(item, dict) and item.get("id"):
                    summary = normalize_session(item)
                    if summary["id"]:
                        summaries.append(summary)
        summaries.sort(key=lambda session: session["updated"], reverse=True)

        with self._lock:
            self._sessions = (now, summaries)
        return [dict(session) for session in summaries]

    def _bundle(self, session_id: str) -> SnapshotBundle:
        self._validate(session_id)
        while True:
            now = self.clock()
            with self._lock:
                entry = self._bundles.get(session_id)
                if entry is not None and now - entry[0] < self.cache_ttl:
                    return entry[1]
                event = self._inflight.get(session_id)
                if event is None:
                    event = threading.Event()
                    self._inflight[session_id] = event
                    leader = True
                else:
                    leader = False
            if leader:
                break
            # Another thread is already running the three upstream calls for
            # this session. Wait for it, then reuse its bundle or retry.
            event.wait(timeout=30)

        try:
            usage = self.client.session_usage(session_id)
            raw = self.client.session_raw(session_id)
            context = self.client.session_context(session_id)
            sessions = self.sessions()
            session = next(
                (item for item in sessions if item.get("id") == session_id),
                {"id": session_id},
            )
            bundle = build_snapshot(usage, raw, context, session, sessions=sessions)
            with self._lock:
                self._bundles[session_id] = (self.clock(), bundle)
            return bundle
        finally:
            with self._lock:
                self._inflight.pop(session_id, None)
            event.set()

    def snapshot(self, session_id: str) -> dict:
        return self._bundle(session_id).snapshot

    def content(self, session_id: str, item_key: str) -> dict:
        bundle = self._bundle(session_id)
        if not isinstance(item_key, str) or not ITEM_KEY_RE.fullmatch(item_key):
            raise NotFound("That context item is not in the current snapshot.")
        content = bundle.contents.get(item_key)
        if content is None:
            raise NotFound("That context item is not in the current snapshot.")
        payload = {
            "key": item_key,
            "text": content["text"],
            "truncated": bool(content["truncated"]),
        }
        sections = content.get("sections")
        if isinstance(sections, list) and sections:
            payload["sections"] = sections
        return payload


class LensHttpServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], handler: Any) -> None:
        self.service: LensService | None = None
        super().__init__(server_address, handler)


class LensHandler(BaseHTTPRequestHandler):
    server_version = "ContextLens/0.1"

    @property
    def service(self) -> LensService:
        service = self.server.service  # type: ignore[attr-defined]
        if service is None:
            raise RuntimeError("LensHttpServer has no service")
        return service

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_bytes(
        self, status: int, data: bytes, content_type: str
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        if data:
            self.wfile.write(data)

    def _send_json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, data, "application/json; charset=utf-8")

    def _send_error(self, status: int, code: str, message: str) -> None:
        self._send_json(status, {"error": {"code": code, "message": message}})

    def _has_loopback_host(self) -> bool:
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1:
            return False
        match = LOOPBACK_HOST_RE.fullmatch(hosts[0])
        if match is None:
            return False
        if match.group(2) is not None and not 1 <= int(match.group(2)) <= 65535:
            return False
        return True

    def _route_get(self) -> None:
        if not self._has_loopback_host():
            self._safe_error(400, "bad_request", "Invalid Host header.")
            return
        path = urlparse(self.path).path

        if path in STATIC_FILES:
            filename, content_type = STATIC_FILES[path]
            file_path = WEB_DIR / filename
            if not file_path.is_file():
                raise NotFound("Static asset not found.")
            self._send_bytes(200, file_path.read_bytes(), content_type)
            return

        if path == "/api/health":
            self._send_json(200, {"data": {"ok": True}})
            return

        if path == "/api/sessions":
            self._send_json(
                200,
                {
                    "data": {
                        "sessions": self.service.sessions(),
                        "defaultSession": self.service.default_session,
                    }
                },
            )
            return

        match = SNAPSHOT_RE.fullmatch(path)
        if match:
            session_id = unquote(match.group(1))
            self._send_json(200, {"data": self.service.snapshot(session_id)})
            return

        match = CONTENT_RE.fullmatch(path)
        if match:
            session_id = unquote(match.group(1))
            item_key = unquote(match.group(2))
            self._send_json(200, {"data": self.service.content(session_id, item_key)})
            return

        raise NotFound("Not found.")

    def _safe_error(self, status: int, code: str, message: str) -> None:
        try:
            self._send_error(status, code, message)
        except (ConnectionError, OSError):
            return

    def do_GET(self) -> None:
        try:
            self._route_get()
        except ConnectionError:
            # The browser navigated away or aborted a poll while the body was
            # being written. There is nobody left to send an error to.
            return
        except BadRequest as exc:
            self._safe_error(400, "bad_request", str(exc) or "Bad request.")
        except NotFound as exc:
            self._safe_error(404, "not_found", str(exc) or "Not found.")
        except OpenCodeError as exc:
            self._safe_error(
                502, "opencode_error", str(exc) or "OpenCode request failed."
            )
        except Exception:
            self._safe_error(500, "internal_error", "Unexpected Context Lens error.")

    def _method_not_allowed(self) -> None:
        self._send_error(
            405,
            "method_not_allowed",
            "Context Lens is read-only; only GET is supported.",
        )

    def do_POST(self) -> None:
        self._method_not_allowed()

    def do_PUT(self) -> None:
        self._method_not_allowed()

    def do_PATCH(self) -> None:
        self._method_not_allowed()

    def do_DELETE(self) -> None:
        self._method_not_allowed()

    def do_OPTIONS(self) -> None:
        self._method_not_allowed()

    def do_HEAD(self) -> None:
        self._method_not_allowed()


def create_server(
    service: LensService, host: str = "127.0.0.1", port: int = 0
) -> LensHttpServer:
    if host != "127.0.0.1":
        raise ValueError("Context Lens only binds to 127.0.0.1")
    server = LensHttpServer((host, port), LensHandler)
    server.service = service
    return server
