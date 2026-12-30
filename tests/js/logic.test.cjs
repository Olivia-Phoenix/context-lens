"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");

const logic = require(
  path.join(__dirname, "..", "..", "src", "context_lens", "web", "logic.js")
);

test("content cache key changes when the content identity changes at the same position", () => {
  const oldKey = logic.contentCacheKey("ses_a", "p7", "fingerprint-old");
  const newKey = logic.contentCacheKey("ses_a", "p7", "fingerprint-new");
  assert.notEqual(oldKey, newKey);
  assert.equal(
    logic.contentCacheKey("ses_a", "p7", "fingerprint-old"),
    oldKey
  );
  assert.notEqual(
    logic.contentCacheKey("ses_b", "p7", "fingerprint-old"),
    oldKey
  );
  assert.equal(
    logic.contentCacheKey("ses_a", "p7", undefined),
    "ses_a:p7:none"
  );
});

test("timelineLayout places positive bands in order and markers without advancing", () => {
  const snapshot = {
    timeline: { positiveTotal: 100 },
    requests: [
      { key: "1:a", added: 40 },
      { key: "2:b", added: 0 },
      { key: "3:c", added: 60 },
    ],
  };
  const layout = logic.timelineLayout(snapshot);
  assert.deepEqual(
    layout.map((row) => [row.request.key, row.leftPct, row.widthPct, row.marker]),
    [
      ["1:a", 0, 40, false],
      ["2:b", 40, 0, true],
      ["3:c", 40, 60, false],
    ]
  );
  assert.deepEqual(logic.timelineLayout({ timeline: { positiveTotal: 0 }, requests: [] }), []);
});

test("zoom limits, button factor and wheel factor", () => {
  assert.equal(logic.Z_MIN, 1);
  assert.equal(logic.Z_MAX, 16);
  assert.equal(logic.clampZoom(0.5), 1);
  assert.equal(logic.clampZoom(25), 16);
  assert.equal(logic.clampZoom(2.344), 2.34);
  assert.equal(logic.clampZoom(NaN), 1);
  assert.equal(logic.nextZoom(1, 1.5), 1.5);
  assert.equal(logic.nextZoom(3, 1 / 1.5), 2);
  assert.equal(logic.nextZoom(1.5, 1 / 1.5), 1);
  assert.equal(logic.nextZoom(12, 1.5), 16);
  assert.equal(logic.nextZoom(16, 1.5), 16);
  assert.equal(logic.nextZoom(1, 1 / 1.5), 1);
  assert.equal(logic.wheelZoom(2, -100), 2.5);
  assert.equal(logic.wheelZoom(2, 100), 1.6);
  assert.equal(logic.wheelZoom(16, -100), 16);
  assert.equal(logic.wheelZoom(1, 100), 1);
  assert.equal(logic.wheelZoom(2, 0), 2);
});

test("anchoredScroll keeps the content under the pointer and clamps", () => {
  assert.equal(logic.anchoredScroll(0, 400, 800, 800, 1600), 400);
  assert.equal(logic.anchoredScroll(400, 600, 800, 1600, 3200), 1400);
  assert.equal(logic.anchoredScroll(400, 600, 800, 1600, 800), 0);
  assert.equal(logic.anchoredScroll(0, 900, 800, 800, 1600), 800);
  assert.equal(logic.anchoredScroll(0, 0, 0, 800, 1600), 0);
  assert.equal(logic.anchoredScroll(0, 400, 800, 0, 1600), 0);
});

test("navigation direction and adjacentKey do not wrap", () => {
  assert.equal(logic.navDirection("ArrowLeft", ""), -1);
  assert.equal(logic.navDirection("ArrowRight", ""), 1);
  assert.equal(logic.navDirection("[", ""), -1);
  assert.equal(logic.navDirection("]", ""), 1);
  assert.equal(logic.navDirection("å", "BracketLeft"), -1);
  assert.equal(logic.navDirection("å", "BracketRight"), 1);
  assert.equal(logic.navDirection("a", "KeyA"), 0);
  assert.equal(logic.navDirection("ArrowUp", ""), 0);

  const keys = ["a", "b", "c"];
  assert.equal(logic.adjacentKey(keys, "b", 1), "c");
  assert.equal(logic.adjacentKey(keys, "b", -1), "a");
  assert.equal(logic.adjacentKey(keys, "c", 1), "c");
  assert.equal(logic.adjacentKey(keys, "a", -1), "a");
  assert.equal(logic.adjacentKey(keys, "missing", 1), "a");
  assert.equal(logic.adjacentKey(keys, "missing", -1), "c");
  assert.equal(logic.adjacentKey([], "a", 1), null);
  assert.equal(logic.adjacentKey(["only"], "only", 1), "only");
});

test("panPixels normalises wheel delta modes", () => {
  assert.equal(logic.panPixels(120, 0, 0, 800), 120);
  assert.equal(logic.panPixels(3, 0, 1, 800), 96);
  assert.equal(logic.panPixels(1, 0, 2, 800), 800);
  assert.equal(logic.panPixels(0, 40, 0, 800), 40);
  assert.equal(logic.panPixels(-3, 0, 1, 800), -96);
  assert.equal(logic.panPixels(NaN, 0, 0, 800), 0);
});

test("shouldRevealSelection only when the effective item changes", () => {
  assert.equal(logic.shouldRevealSelection(null, "a"), true);
  assert.equal(logic.shouldRevealSelection("a", "b"), true);
  assert.equal(logic.shouldRevealSelection("a", "a"), false);
  assert.equal(logic.shouldRevealSelection("pending", "pending"), false);
  assert.equal(logic.shouldRevealSelection("a", null), true);
});

test("itemColor and itemKindLabel distinguish user input from agent reasoning", () => {
  assert.equal(logic.itemColor({ kind: "user" }, "#fb7b8f"), logic.KIND_COLORS.user);
  assert.equal(
    logic.itemColor({ kind: "reasoning" }, "#fb7b8f"),
    logic.KIND_COLORS.reasoning
  );
  assert.notEqual(logic.KIND_COLORS.user, logic.KIND_COLORS.reasoning);
  assert.equal(logic.itemColor({ kind: "assistant" }, "#fb7b8f"), "#fb7b8f");
  assert.equal(logic.itemColor({ kind: "tool" }, "#f2a33a"), "#f2a33a");
  assert.equal(logic.itemColor({}, "#123456"), "#123456");
  assert.equal(logic.itemColor(null, "#123456"), "#123456");
  assert.equal(logic.itemKindLabel("user", "x"), "Your input");
  assert.equal(logic.itemKindLabel("reasoning", "x"), "Agent reasoning");
  assert.equal(logic.itemKindLabel("assistant", "x"), "Agent text");
  assert.equal(logic.itemKindLabel("compaction", "x"), "Compaction checkpoint");
  assert.equal(logic.itemKindLabel("tool", "shell · tool"), "shell · tool");
  assert.equal(logic.itemKindLabel(undefined, "context"), "context");
  assert.equal(logic.itemKindLabel("other", undefined), "Context");
});

test("itemBytes prefers exact bytes and falls back to chars", () => {
  assert.equal(logic.itemBytes({ bytes: 1234, chars: 999 }), 1234);
  assert.equal(logic.itemBytes({ bytes: 0, chars: 999 }), 0);
  assert.equal(logic.itemBytes({ bytes: null, chars: 42 }), 42);
  assert.equal(logic.itemBytes({ chars: "17" }), 17);
  assert.equal(logic.itemBytes({}), 0);
  assert.equal(logic.itemBytes(null), 0);
});

test("formatBytes renders B, kB and MB", () => {
  assert.equal(logic.formatBytes(0), "0 B");
  assert.equal(logic.formatBytes(999), "999 B");
  assert.equal(logic.formatBytes(1000), "1.0 kB");
  assert.equal(logic.formatBytes(12500), "12.5 kB");
  assert.equal(logic.formatBytes(1500000), "1.5 MB");
  assert.equal(logic.formatBytes(-5), "0 B");
  assert.equal(logic.formatBytes(NaN), "0 B");
});

test("visibleSessions hides subagent children except the current session", () => {
  const sessions = [
    { id: "ses_root1", title: "Root 1", parentID: null },
    { id: "ses_child", title: "Child", parentID: "ses_root1" },
    { id: "ses_root2", title: "Root 2" },
    { id: "ses_grandchild", title: "Grandchild", parentID: "ses_child" },
  ];
  assert.deepEqual(
    logic.visibleSessions(sessions, "ses_root1").map((s) => s.id),
    ["ses_root1", "ses_root2"]
  );
  // a selected child stays in the picker so the current location is shown
  assert.deepEqual(
    logic.visibleSessions(sessions, "ses_child").map((s) => s.id),
    ["ses_root1", "ses_child", "ses_root2"]
  );
  // unknown current id is appended as a placeholder entry
  assert.deepEqual(
    logic.visibleSessions(sessions, "ses_missing").map((s) => s.id),
    ["ses_root1", "ses_root2", "ses_missing"]
  );
  assert.deepEqual(logic.visibleSessions(null, "x"), []);
  assert.deepEqual(logic.visibleSessions([null, {}, "bad"], null), []);
});
