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

  const Z_MIN = 1;
  const Z_MAX = 16;

  function finite(value, fallback) {
    const n = Number(value);
    return Number.isFinite(n) ? n : fallback;
  }

  function clampZoom(value) {
    const n = finite(value, Z_MIN);
    return Math.round(Math.min(Z_MAX, Math.max(Z_MIN, n)) * 100) / 100;
  }

  function nextZoom(current, factor) {
    return clampZoom(finite(current, Z_MIN) * finite(factor, 1));
  }

  function wheelZoom(current, deltaY) {
    const zoom = clampZoom(current);
    const delta = finite(deltaY, 0);
    if (delta < 0) return nextZoom(zoom, 1.25);
    if (delta > 0) return nextZoom(zoom, 0.8);
    return zoom;
  }

  function anchoredScroll(currentScrollLeft, anchorX, viewportWidth, oldWidth, newWidth) {
    const vw = finite(viewportWidth, 0);
    const oldW = finite(oldWidth, 0);
    const newW = finite(newWidth, 0);
    if (vw <= 0 || oldW <= 0 || newW <= 0) return 0;
    const anchor = Math.min(vw, Math.max(0, finite(anchorX, vw / 2)));
    const scroll = finite(currentScrollLeft, 0);
    const pos = (scroll + anchor) / oldW;
    const target = pos * newW - anchor;
    const maxScroll = Math.max(0, newW - vw);
    return Math.round(Math.min(maxScroll, Math.max(0, target)));
  }

  function navDirection(key, code) {
    if (key === "ArrowLeft" || key === "[" || code === "BracketLeft") return -1;
    if (key === "ArrowRight" || key === "]" || code === "BracketRight") return 1;
    return 0;
  }

  function adjacentKey(keys, currentKey, direction) {
    if (!Array.isArray(keys) || !keys.length) return null;
    const step = direction < 0 ? -1 : 1;
    const index = keys.indexOf(currentKey);
    if (index === -1) return step > 0 ? keys[0] : keys[keys.length - 1];
    const next = Math.min(keys.length - 1, Math.max(0, index + step));
    return keys[next];
  }

  function panPixels(deltaY, deltaX, deltaMode, viewportWidth) {
    const y = finite(deltaY, 0);
    const x = finite(deltaX, 0);
    const raw = y !== 0 ? y : x;
    if (!raw) return 0;
    const mode = finite(deltaMode, 0);
    const width = Math.max(0, finite(viewportWidth, 0));
    const scale = mode === 1 ? 32 : mode === 2 ? width : 1;
    return raw * scale;
  }

  function shouldRevealSelection(previousKey, currentKey) {
    return previousKey !== currentKey || currentKey === null;
  }

  // Per-kind item colors: the user's own input and the agent's reasoning get
  // their own colors inside the shared "Chat & reasoning" group.
  const KIND_COLORS = {
    user: "#5fb3ff",
    reasoning: "#b58cff",
  };

  function itemColor(item, fallback) {
    const kind = item && item.kind;
    if (kind && Object.prototype.hasOwnProperty.call(KIND_COLORS, kind)) {
      return KIND_COLORS[kind];
    }
    return fallback || null;
  }

  function itemKindLabel(kind, fallback) {
    if (kind === "user") return "Your input";
    if (kind === "reasoning") return "Agent reasoning";
    if (kind === "assistant") return "Agent text";
    if (kind === "compaction") return "Compaction checkpoint";
    return fallback || "Context";
  }

  // Byte size of an item: exact UTF-8 bytes of the extracted content when
  // available, otherwise the raw part's reported char count as a fallback.
  function itemBytes(item) {
    if (!item) return 0;
    const bytes = item.bytes;
    if (bytes !== null && bytes !== undefined && Number.isFinite(Number(bytes))) {
      return Math.max(0, Number(bytes));
    }
    return Math.max(0, Number(item.chars) || 0);
  }

  function formatBytes(value) {
    const n = Math.max(0, Number(value) || 0);
    if (n >= 1000000) return (n / 1000000).toFixed(1) + " MB";
    if (n >= 1000) return (n / 1000).toFixed(1) + " kB";
    return Math.round(n) + " B";
  }

  // Session picker list: root sessions only (subagent sessions are reached by
  // clicking them in the Subagents panel), plus the current session when it is
  // itself a child so the picker always shows where you are.
  function visibleSessions(sessions, currentId) {
    if (!Array.isArray(sessions)) return [];
    const out = [];
    let hasCurrent = false;
    for (const session of sessions) {
      if (!session || !session.id) continue;
      const isChild = !!session.parentID;
      if (!isChild || session.id === currentId) {
        out.push(session);
      }
      if (session.id === currentId) hasCurrent = true;
    }
    if (currentId && !hasCurrent) {
      out.push({ id: currentId, title: "", parentID: null });
    }
    return out;
  }

  return {
    KIND_COLORS: KIND_COLORS,
    itemColor: itemColor,
    itemKindLabel: itemKindLabel,
    itemBytes: itemBytes,
    formatBytes: formatBytes,
    visibleSessions: visibleSessions,
    contentCacheKey: contentCacheKey,
    timelineLayout: timelineLayout,
    Z_MIN: Z_MIN,
    Z_MAX: Z_MAX,
    clampZoom: clampZoom,
    nextZoom: nextZoom,
    wheelZoom: wheelZoom,
    anchoredScroll: anchoredScroll,
    navDirection: navDirection,
    adjacentKey: adjacentKey,
    panPixels: panPixels,
    shouldRevealSelection: shouldRevealSelection,
  };
});
