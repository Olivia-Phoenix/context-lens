(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.ContextLensLogic = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function contentCacheKey(sessionId, itemKey, contentId) {
    return String(sessionId) + ":" + String(itemKey) + ":" + String(contentId || "none");
  }

  function timelineLayout(snapshot) {
    const requests =
      snapshot && Array.isArray(snapshot.requests) ? snapshot.requests : [];
    const total =
      Number(snapshot && snapshot.timeline && snapshot.timeline.positiveTotal) || 0;
    if (total <= 0) return [];
    let offset = 0;
    const rows = [];
    for (const request of requests) {
      const added = Math.max(0, Number(request.added) || 0);
      if (added > 0) {
        rows.push({
          request: request,
          leftPct: (offset / total) * 100,
          widthPct: (added / total) * 100,
          marker: false,
        });
        offset += added;
      } else {
        rows.push({
          request: request,
          leftPct: (offset / total) * 100,
          widthPct: 0,
          marker: true,
        });
      }
    }
    return rows;
  }

  return { contentCacheKey: contentCacheKey, timelineLayout: timelineLayout };
});
