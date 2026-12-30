from context_lens.server import WEB_DIR

CORE_IDS = [
    "session-select",
    "live-status",
    "refresh-button",
    "error-banner",
    "error-message",
    "retry-button",
    "session-title",
    "window-headline",
    "window-model",
    "window-bar",
    "window-legend",
    "mode-switch",
    "mode-note",
    "line-row",
    "used-bar",
    "pending-strip",
    "group-tiles",
    "request-select",
    "jump-latest",
    "request-summary",
    "inspector-crumb",
    "inspector-list",
    "inspector-preview",
    "content-dialog",
    "content-dialog-text",
    "content-dialog-close",
]


def test_index_has_core_hooks_and_no_inline_code():
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for hook in CORE_IDS:
        assert f'id="{hook}"' in html, hook
    assert "<script>" not in html and "onclick=" not in html
    assert "/app.js" in html and "/styles.css" in html


def test_frontend_uses_no_html_injection():
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert banned not in js


def test_timeline_hooks_exist():
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for hook in ("pending-strip", "request-select", "jump-latest", "request-summary"):
        assert f'id="{hook}"' in html


def test_estimate_labels_are_present():
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    for phrase in (
        "estimates scaled to the measured prompt",
        "est. share of used context",
        "est. share of this request's addition",
    ):
        assert phrase in js, phrase


def test_timeline_wiring_names_present():
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    for name in (
        "timelineLayout",
        "effectiveRequestKey",
        "request-select",
        "pending-strip",
        "jump-latest",
        "pinnedRequestKey",
    ):
        assert name in js, name


def test_timeline_zoom_hooks_and_wiring_exist():
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for hook in (
        "timeline-controls",
        "timeline-zoom-out",
        "timeline-zoom-level",
        "timeline-zoom-in",
        "timeline-zoom-fit",
        "timeline-key-hint",
    ):
        assert f'id="{hook}"' in html, hook
    assert "←/→ step · Ctrl+wheel zoom" in html
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    for name in (
        "timelineZoom",
        "timeline-track",
        "timeline-viewport",
        "anchoredScroll",
        "wheelZoom",
        "pointerdown",
        "shiftKey",
    ):
        assert name in js, name


def test_timeline_track_clips_overflow_at_its_edge():
    css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
    start = css.index(".timeline-track {")
    block = css[start : css.index("}", start)]
    assert "overflow: hidden" in block


def test_timeline_keyboard_navigation_wiring_exists():
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    for name in (
        "navDirection",
        "adjacentKey",
        "timelineNavKeys",
        "handleTimelineKeydown",
        'addEventListener("keydown"',
    ):
        assert name in js, name


def test_subagent_attribution_hooks_exist():
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for hook in ("subagents", "subagent-summary", "subagent-list"):
        assert f'id="{hook}"' in html, hook
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    assert "function renderSubagents()" in js
    assert "renderSubagents();" in js
    assert "snapshot.subagents" in js
    assert "subagent-row" in js
    assert "Logic.visibleSessions(state.sessions, state.sessionId)" in js
    assert 'addEventListener("click", () => selectSession(item.id))' in js
    assert "Logic.itemColor(rowItem, group.color)" in js
    assert "Logic.itemKindLabel(item.kind," in js
    assert 'row.dataset.kind = rowItem.kind || ""' in js


def test_parent_navigation_and_byte_totals_hooks_exist():
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="back-to-parent"' in html
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    for name in (
        "function renderParentLink()",
        "renderParentLink();",
        'dataset.parent = parent',
        'addEventListener("click", (event) => {',
        "requestByteTotal(keys)",
        "appendByteTotal(summary",
        "Logic.formatBytes(Logic.itemBytes(info.item))",
    ):
        assert name in js, name


def test_timeline_is_default_and_subagents_is_the_last_block():
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    assert 'class="seg-btn" data-mode="groups"' in html
    assert 'class="seg-btn on" data-mode="timeline"' in html
    assert 'mode: "timeline"' in js
    assert 'state.mode = "timeline"' in js
    overview = html.index('class="card overview"')
    inspector = html.index('class="card inspector"')
    subagents = html.index('id="subagents"')
    main_end = html.index("</main>")
    assert overview < inspector < subagents < main_end
    assert "<section" not in html[subagents:main_end]


def test_problems_panel_hooks_exist():
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for hook in (
        "problems",
        "problems-summary",
        "problems-list",
        "problems-filters",
        "problems-toggle",
    ):
        assert f'id="{hook}"' in html, hook
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    for name in (
        "function renderProblems()",
        "renderProblems();",
        "state.snapshot.problems",
        "function openProblem(problem)",
        "state.problemKey",
        "state.problemFilter",
        'problemFilter: "truncations"',
        "showProblems: false",
        '["truncations", "Truncations"',
        '["failed", "Failed"',
        '["all", "Clear filters"',
        '["off", "\\u2715"',
        "problem-filter-clear",
        "problem-filter-off",
        'setAttribute("aria-label", "Turn Problems panel off")',
        'byId("problems-toggle").addEventListener("click"',
        "section.hidden = !state.showProblems",
        "problem.requestKey",
        "inspector.scrollIntoView",
        'el("span", "problem-tag failed", "failed")',
        'el("span", "problem-tag truncated", "truncated")',
    ):
        assert name in js, name
    css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
    for selector in (
        ".problems-toggle {",
        ".problems-toggle.on {",
        ".problems-panel {",
        ".problem-filters {",
        ".problem-filter {",
        ".problem-filter.on {",
        ".problem-filter-off {",
        ".problem-filter-off.on {",
        ".problem-row {",
        ".problem-tag.failed {",
        ".problem-tag.truncated {",
    ):
        assert selector in css, selector


def test_compaction_sections_render_as_labelled_boxes():
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
    for name in (
        "Array.isArray(cached.sections) && cached.sections.length",
        'el("section", "pv-section")',
        'el("div", "pv-section-label", section.label)',
        "Array.isArray(data.sections)",
    ):
        assert name in js, name
    for selector in (".pv-sections {", ".pv-section {", ".pv-section-label {"):
        assert selector in css, selector


def test_compaction_recent_explorer_hooks_exist():
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
    for name in (
        "function buildRecentExplorer(",
        "Logic.parseRecent(section.text)",
        "Logic.filterRecentGroups(",
        "buildRecentExplorer(parsed, section.text)",
        'el("button", "recent-row")',
        "recent-raw-toggle",
        "explorer.raw",
        'el("pre", "recent-detail-text", call.argsPretty)',
    ):
        assert name in js, name
    for selector in (
        ".recent-explorer {",
        ".recent-filters {",
        ".recent-row {",
        ".recent-detail {",
        ".recent-detail-text {",
    ):
        assert selector in css, selector
    assert "Logic.parseRecent" in js
    assert "Logic.filterRecentGroups" in js
