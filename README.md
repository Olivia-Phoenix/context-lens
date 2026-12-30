# Context Lens

Read-only local viewer for an OpenCode session's context window.

Prerequisites: OpenCode V2 installed with its local service available; Python 3.13 and `uv`.

## Install (global `context-lens` command)

```powershell
uv run python scripts/install.py             # install into uv's tool bin (~/.local/bin)
uv run python scripts/install.py --editable  # editable install for development
uv run python scripts/install.py --uninstall # remove it
```

The installer wraps `uv tool install --force` and verifies the installed
`context-lens --help` runs. After installing, `context-lens` works from any
directory.

## Run

```powershell
uv sync
uv run context-lens
uv run context-lens --session ses_... --port 8765 --no-open
```

The page opens in the default browser; Ctrl+C stops the server. It binds only to `127.0.0.1` and only reads from OpenCode.

## Export and diff

```powershell
uv run context-lens export --session ses_... --out session.json   # or omit --out for stdout
uv run context-lens diff old.json new.json                        # human-readable diff
uv run context-lens diff --json old.json new.json                 # machine-readable diff
```

Exports are JSON documents with the normalized snapshot (including subagent
attribution: child sessions discovered via `parentID`, with token/cost totals
and per-agent rollups), item contents, and an `exportedAt` timestamp. Diffing
two exports shows the window/group/item/request/subagent changes between them.
Exports contain transcript text: keep them local and clean up temporary exports.

## Test

```powershell
uv run pytest -q
```

## Documentation

End-user guide: `docs/user-guide.pdf` (LaTeX source `docs/user-guide.tex`;
rebuild with `.\docs\build.ps1`). Design:
`docs/superpowers/specs/2026-12-27-context-lens-design.md`.

## License

MIT + NO CLAUDE License (MITNC-1.0); see `LICENSE`.
