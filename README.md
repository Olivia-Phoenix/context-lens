# Context Lens

Read-only local viewer for an OpenCode session's context window.

Prerequisites: OpenCode V2 installed with its local service available; Python 3.13 and `uv`.

## Run

```powershell
uv sync
uv run context-lens
uv run context-lens --session ses_... --port 8765 --no-open
```

The page opens in the default browser; Ctrl+C stops the server. It binds only to `127.0.0.1` and only reads from OpenCode.

## Test

```powershell
uv run pytest -q
```

Design: `docs/superpowers/specs/2026-12-27-context-lens-design.md`.
