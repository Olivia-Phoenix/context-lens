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
