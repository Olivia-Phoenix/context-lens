# AGENTS.md — context-lens

Read-only local viewer for an OpenCode V2 session's context window. Python 3.13
+ `uv`; stdlib-only HTTP server; vanilla-JS page with no build step. Local-only
repo, no remote. Design and plan history live under `docs/superpowers/`
(specs + plans; the approved design is
`docs/superpowers/specs/2026-12-27-context-lens-design.md`).

## Paths

- `src/context_lens/opencode.py` — the **only** module that knows OpenCode API
  paths and response wrappers. Every call is `opencode api get <path>` (resolved
  through PATH/PATHEXT so `opencode.cmd` works on Windows); unwraps the `data`
  envelope; validates shapes; raises `OpenCodeUnavailable` /
  `OpenCodeProtocolError`. `is_valid_session_id` enforces
  `^ses_[A-Za-z0-9]+$`.
- `src/context_lens/model.py` — turns usage/raw/context responses into the
  normalized snapshot (groups, bands, timeline requests, tokens, items, labels
  for measured vs estimated numbers; `normalize_session` and `build_subagents`
  attribute child sessions via `parentID`, recursively, with token/cost
  totals and per-agent rollups). Snapshot carries `subagents` (count, tokens,
  cost, byAgent, breadth-first items with depth). Each item carries a
  semantic `kind` (`user`, `reasoning`, `assistant`, `tool`, `system`,
  `compaction`, `other`) derived from slot/role/category/ref; UI colors user
  input blue and agent reasoning violet inside the Chat & reasoning group.
  Items also carry `chars` (raw part count) and `bytes` (exact UTF-8 length of
  the extracted content, or null when no content was extracted). Compaction
  checkpoints (`ref.kind == "compaction"`) read the context message's
  `summary` and `metadata.recent` strings; their content entry carries
  `sections` (`[{label, text}]`) for labelled display. Tool parts carry a
  `tool` block (`name`, `status`, `exit`, `error`, `errorMessage`,
  `truncated`, `truncationMarkers`) from `content.extract_tool_info`;
  `problems.find_problems` exposes failed/truncated tool calls as the
  snapshot's `problems` list (item key, reasons, tokens/bytes, requestKey).
- `src/context_lens/exporting.py` — `build_export(client, session_id)` builds
  the portable JSON export (`format: context-lens-export`, version 1:
  exportedAt, session, snapshot incl. subagents, contents);
  `validate_export` rejects malformed documents.
- `src/context_lens/diffing.py` — `diff_exports(old, new)` (window delta,
  changed groups, added/removed/changed items with content-change and
  group-move info, request changes, subagent changes) and
  `format_diff_text(diff)`.
- `src/context_lens/groups.py` — group classification; `content.py` — item
  content selection/truncation plus tool outcome/truncation-marker extraction;
  `problems.py` — pure failed/truncated tool-call detector; `timeline.py` —
  pure zoom/scroll/key-step helpers.
- `src/context_lens/server.py` — stdlib HTTP server (`ThreadingHTTPServer`),
  JSON endpoints, static file serving, read-only caching/polling logic.
  `LensService` caches the session list (`SESSIONS_LIMIT = 100`, enough to see
  subagent children) and passes it to `build_snapshot` for attribution.
- `src/context_lens/cli.py` — argparse entry point. Default (no subcommand):
  serve the viewer; binds `127.0.0.1` (port 0 = free port) and opens the
  browser. Subcommands: `export` (writes a JSON export to `--out` or stdout;
  defaults to the same session resolution) and `diff OLD NEW [--json]`
  (compares two export files; no OpenCode access). Default-session resolution:
  `--session` → `$OPENCODE_SESSION_ID` → session whose directory matches cwd
  → most recent.
- `src/context_lens/web/` — `index.html`, `styles.css`, `app.js` (UI),
  `logic.js` (pure JS helpers, tested under `node --test`). `renderSubagents`
  shows the snapshot's `subagents` attribution (summary + per-child rows,
  clickable to switch sessions, textContent only). `logic.js` `itemColor` /
  `itemKindLabel` map `kind` to colors/labels ("Your input", "Agent
  reasoning", "Agent text"); list rows set `data-kind` so CSS can accent the
  subtitle. `itemBytes`/`formatBytes` power byte totals: the timeline request
  summary/list head shows the total bytes of the highlighted entry's items,
  and the preview meta shows the selected item's byte count. Content with
  `sections` (compaction checkpoints) renders as labelled boxes ("Summary",
  "Recent messages"); the `/content` endpoint passes `sections` through.
  `logic.js` `parseRecent` / `filterRecentGroups` parse the recent transcript
  into user/assistant messages and paired tool call/result groups (tool-call
  args pretty-printed from JSON when valid), and `buildRecentExplorer` renders
  filters, search, a raw-text toggle and a detail pane; malformed or
  marker-free text falls back to the raw preformatted box. A
  `back-to-parent` button appears for child sessions (parentID) and switches
  to the parent session. Timeline is the default line mode (reset on session
  switch); the Subagents panel is its own card after the inspector, the
  lowest block on the page. The Problems panel (between overview and
  inspector, hidden when clean) lists failed/truncated tool calls with
  reasons, tokens/bytes and request sequence; clicking a row pins that
  request/selects the item in the timeline and scrolls to the inspector.
- `tests/` — pytest suite (79 tests). `tests/js/logic.test.cjs` is the node
  frontend-logic test, run from `tests/test_js_logic.py` (which skips when
  `node` is absent — the gate script runs it explicitly so it cannot be
  skipped silently).
- `tests/fixtures/opencode/` — sanitized **synthetic** API fixtures shaped like
  live `opencode api get` responses (`sessions.json`, `basic/`, `estimated/`),
  with golden normalized outputs (`golden_snapshot.json`, `golden_contents.json`,
  `sessions_golden.json`). `tests/test_golden.py` drives the real adapter and
  normalizer over them. Regenerate after an intentional output change with
  `UPDATE_GOLDEN=1 uv run pytest tests/test_golden.py` and review the diff.
  Fixtures must stay synthetic: never paste real session text, ids, paths or
  personal data into them.
- `scripts/gate.py` — cross-platform gate: pytest + explicit node logic test,
  both with timeouts.
- `scripts/install.py` — global command installer wrapping `uv tool install
  --force` (flags: `--editable`, `--uninstall`, `--repo PATH`, `--uv PATH`).
  Starts no server and never touches OpenCode; it only runs `uv tool ...`,
  locates the installed shim via `uv tool dir --bin`, verifies it with
  `context-lens --help`, and exits non-zero on any failure. Tested with a fake
  runner in `tests/test_install.py`.
- `docs/` — user-facing documentation in LaTeX, built to PDF and committed:
  `docs/user-guide.tex` -> `docs/user-guide.pdf`; shared `docs/templates/preamble.tex`
  and skeleton `docs/templates/userguide.tex`; `docs/build.ps1` builds/checks
  with `latexmk` (TeX Live). Do not add hand-maintained Markdown user guides.
- `LICENSE` — MIT + NO CLAUDE License (MITNC-1.0), copied from the workspace
  standard.

## Invariants — do not break

1. **Read-only and local.** The tool only ever runs `opencode api get ...`
   (never another verb) and only talks to the local OpenCode service and its
   own `127.0.0.1` page. It never writes to OpenCode, never reads its
   database/credentials/logs, and never talks to a model provider. Tests
   assert the single-verb rule and the loopback bind.
2. **One adapter owns the API.** Endpoint paths, query strings, response
   envelopes and shape checks live only in `opencode.py`; every other module
   consumes normalized data. The two `context/*` endpoints are experimental —
   validate defensively, surface clear errors, never crash the server.
3. **Session ids are validated** with `is_valid_session_id` before being put
   in a URL or passed to the CLI.
4. **Numbers trace to OpenCode's usage data.** Every displayed number either
   comes from OpenCode's own usage data or is a derived estimate that is
   explicitly labelled as such (`measured` vs `estimated`); never present an
   estimate as measured.
5. **Transcript content is never rendered as HTML.** It is shown as
   preformatted text, truncated in the page with a notice and full content in
   a dialog; no Markdown/HTML rendering, no highlighting (v1 non-goals in the
   design).
6. **No build step, no services, stdlib Python only.** The page is served
   from `src/context_lens/web/`; `pyproject.toml` has no runtime dependencies.
   Pure frontend logic stays in `web/logic.js` so `node --test` covers it.
7. **Read-only viewer, not a manager.** Do not add editing, compaction,
   model/agent switching, session management, direct SQLite access, or
   non-goals from the design without a new spec.
8. **Golden fixtures are synthetic and sanitized.** Never copy real transcript
   content, session ids, user paths or personal information into
   `tests/fixtures/`; when recording new shapes from a live session, extract
   field names/shapes only and hand-write the values.
9. **Exports contain transcript text.** `context-lens export` writes only to
   stdout or the user-named `--out` file (never into OpenCode or the repo);
   diff/export still only use `opencode api get`. Treat export files as
   sensitive local artifacts and clean up temp exports.

## Commands

```powershell
uv sync                                   # once
uv run pytest -q                          # 79 tests (includes node logic test if node is on PATH)
uv run python scripts/install.py          # install `context-lens` as a uv tool (global command)
uv run python scripts/install.py --uninstall   # remove the installed tool
UPDATE_GOLDEN=1 uv run pytest tests/test_golden.py   # regenerate golden outputs (review diff)
node --test tests/js/logic.test.cjs       # explicit frontend-logic test (requires node)
uv run python scripts/gate.py             # gate: pytest + explicit node test, with timeouts
uv run context-lens                       # default session; opens browser
uv run context-lens --session ses_... --port 8765 --no-open
uv run context-lens export --session ses_... --out session.json   # JSON export (or stdout)
uv run context-lens diff old.json new.json                        # text diff
uv run context-lens diff --json old.json new.json                 # machine-readable diff
.\docs\build.ps1                           # build docs PDFs (requires TeX Live/latexmk)
.\docs\build.ps1 -Check                    # verify committed PDFs are current
```

The gate (`scripts/gate.py`) exits non-zero if pytest fails, if `node` is
missing, or if the node logic test fails; each subprocess has a timeout so a
hang cannot stall the gate. Run it before claiming a change is verified.
