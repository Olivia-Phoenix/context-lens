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
