(() => {
  "use strict";

  const POLL_MS = 2000;
  const PAGE_ROWS = 100;
  const SESSION_RE = /^ses_[A-Za-z0-9]+$/;
  const Logic = window.ContextLensLogic;

  const state = {
    refreshing: false,
    timelineZoom: 1,
    timelineDrag: null,
    suppressTimelineClick: false,
    renderedTimelineKey: null,
    sessions: [],
    defaultSession: null,
    sessionId: null,
    snapshot: null,
    mode: "timeline",
    problemKey: null,
    problemFilter: "truncations",
    showProblems: false,
    groupId: null,
    groupItemKey: null,
    pinnedRequestKey: null,
    requestItemKey: null,
    contentCache: new Map(),
    error: null,
    stale: false,
    lastUpdated: null,
    notice: null,
    pollTimer: null,
    controller: null,
    contentController: null,
    groupShown: PAGE_ROWS,
    sessionsFailed: false,
    previewKey: null,
    previewName: null,
  };

  function byId(id) {
    return document.getElementById(id);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function fmtTokens(value) {
    const n = Number(value) || 0;
    const abs = Math.abs(n);
    if (abs >= 1000000) return (n / 1000000).toFixed(1) + "M";
    if (abs >= 1000) return (n / 1000).toFixed(1) + "k";
    return String(Math.round(n));
  }

  function fmtPct(value, digits = 1) {
    return (Number(value) || 0).toFixed(digits) + "%";
  }

  function fmtSigned(value) {
    const n = Number(value) || 0;
    if (n > 0) return "+" + fmtTokens(n);
    if (n < 0) return "−" + fmtTokens(Math.abs(n));
    return fmtTokens(0);
  }

  function clampPct(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return 0;
    return Math.max(0, Math.min(100, n));
  }

  function fmtClock(date) {
    if (!(date instanceof Date)) return "";
    return date.toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }

  function formatUpdated(ms) {
    const value = Number(ms) || 0;
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function sessionLabel(session) {
    const title = session && session.title ? session.title : "(untitled)";
    const when = formatUpdated(session && session.updated);
    return when ? title + " · " + when : title;
  }

  function currentSession() {
    const found = state.sessions.find((session) => session.id === state.sessionId);
    if (found) return found;
    if (state.snapshot && state.snapshot.session) return state.snapshot.session;
    return null;
  }

  async function apiGet(path, options = {}) {
    const response = await fetch(path, {
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal: options.signal,
    });
    let body = null;
    try {
      body = await response.json();
    } catch (error) {
      body = null;
    }
    if (!response.ok) {
      const message =
        body && body.error && body.error.message
          ? body.error.message
          : "Request failed (" + response.status + ")";
      throw new Error(message);
    }
    if (!body || !("data" in body)) {
      throw new Error("Unexpected response from the local server.");
    }
    return body.data;
  }

  /* ---------------- snapshot accessors ---------------- */

  function snapshotGroups() {
    return state.snapshot && Array.isArray(state.snapshot.groups)
      ? state.snapshot.groups
      : [];
  }

  function groupById(id) {
    return snapshotGroups().find((group) => group.id === id) || null;
  }

  function groupKeys(id) {
    if (!state.snapshot || !state.snapshot.groupItems) return [];
    const keys = state.snapshot.groupItems[id];
    return Array.isArray(keys) ? keys : [];
  }

  function itemByKey(key) {
    if (!state.snapshot || !state.snapshot.items || !key) return null;
    return state.snapshot.items[key] || null;
  }

  function activeGroupId() {
    if (groupById(state.groupId)) return state.groupId;
    const groups = snapshotGroups();
    return groups.length ? groups[0].id : null;
  }

  function activeGroupItemKey() {
    const gid = activeGroupId();
    if (!gid) return null;
    const keys = groupKeys(gid);
    if (keys.includes(state.groupItemKey)) return state.groupItemKey;
    return keys.length ? keys[0] : null;
  }

  function requestList() {
    return state.snapshot && Array.isArray(state.snapshot.requests)
      ? state.snapshot.requests
      : [];
  }

  function currentPending() {
    const pending = state.snapshot ? state.snapshot.pending : null;
    return pending && typeof pending === "object" ? pending : null;
  }

  function latestRequestKey() {
    const requests = requestList();
    return requests.length ? requests[requests.length - 1].key : null;
  }

  function pendingAvailable() {
    const pending = currentPending();
    return requestList().length > 0 && !!pending && Array.isArray(pending.items);
  }

  function requestByKey(key) {
    if (!key) return null;
    return requestList().find((request) => request.key === key) || null;
  }

  function requestKeysFor(key) {
    if (!state.snapshot || !key) return [];
    if (key === "pending") {
      const pending = currentPending();
      return pending && Array.isArray(pending.items) ? pending.items : [];
    }
    const groups = state.snapshot.requestItems || {};
    const keys = groups[key];
    return Array.isArray(keys) ? keys : [];
  }

  function effectiveRequestKey() {
    if (state.pinnedRequestKey) {
      if (requestByKey(state.pinnedRequestKey)) return state.pinnedRequestKey;
      if (state.pinnedRequestKey === "pending" && pendingAvailable()) return "pending";
    }
    return latestRequestKey();
  }

  function activeRequestItemKey(key) {
    const keys = requestKeysFor(key);
    if (keys.includes(state.requestItemKey)) return state.requestItemKey;
    return keys.length ? keys[0] : null;
  }

  function timelineLayout(snapshot) {
    return Logic.timelineLayout(snapshot);
  }

  function contentCacheKey(sessionId, itemKey, contentId) {
    return Logic.contentCacheKey(sessionId, itemKey, contentId);
  }

  function itemCacheKey(item) {
    return contentCacheKey(state.sessionId, item.key, item.contentId);
  }

  /* ---------------- sessions ---------------- */

  function renderSessions() {
    const select = byId("session-select");
    clear(select);
    if (!state.sessions.length) {
      select.disabled = true;
      const option = el("option", "", "No sessions");
      option.value = "";
      select.append(option);
      return;
    }
    select.disabled = false;
    const visible = Logic.visibleSessions(state.sessions, state.sessionId);
    const ids = new Set(visible.map((session) => session.id));
    for (const session of visible) {
      const option = el("option", "", sessionLabel(session));
      option.value = session.id;
      select.append(option);
    }
    if (state.sessionId && !ids.has(state.sessionId)) {
      const option = el("option", "", state.sessionId);
      option.value = state.sessionId;
      select.append(option);
    }
    const fallback = state.sessionId || state.defaultSession || (visible[0] && visible[0].id) || state.sessions[0].id;
    select.value = fallback;
  }

  async function loadSessions() {
    try {
      const data = await apiGet("/api/sessions");
      state.sessions = Array.isArray(data.sessions) ? data.sessions : [];
      state.defaultSession = data.defaultSession || null;
      state.sessionsFailed = false;
      renderSessions();
      return true;
    } catch (error) {
      state.sessions = [];
      state.defaultSession = null;
      state.sessionsFailed = true;
      renderSessions();
      showError(error && error.message ? error.message : "Could not load OpenCode sessions.");
      return false;
    }
  }

  async function selectSession(id, options = {}) {
    if (!id) return;
    if (state.controller) {
      state.controller.abort();
      state.controller = null;
    }
    state.refreshing = false;
    if (state.contentController) state.contentController.abort();
    state.contentController = null;
    state.sessionId = id;
    state.snapshot = null;
    state.mode = "timeline";
    state.problemKey = null;
    state.groupId = null;
    state.groupItemKey = null;
    state.pinnedRequestKey = null;
    state.requestItemKey = null;
    state.contentCache = new Map();
    state.error = null;
    state.stale = false;
    state.lastUpdated = null;
    state.notice = null;
    state.groupShown = PAGE_ROWS;
    state.previewKey = null;
    state.previewName = null;
    state.timelineZoom = 1;
    state.timelineDrag = null;
    state.suppressTimelineClick = false;
    state.renderedTimelineKey = null;
    state.sessionsFailed = false;

    // Re-render the picker so a child session (now current) gets an option.
    renderSessions();
    if (options.push !== false) {
      const url = new URL(window.location.href);
      url.searchParams.set("session", id);
      window.history.replaceState(null, "", url);
    }
    clearError();
    renderAll();
    await refreshSnapshot(false);
  }

  /* ---------------- live status and errors ---------------- */

  function renderLiveStatus() {
    const node = byId("live-status");
    node.classList.remove("ok", "stale", "error", "loading", "idle");
    if (state.error) {
      if (state.lastUpdated) {
        node.classList.add("stale");
        node.textContent = "Stale · " + fmtClock(state.lastUpdated);
      } else {
        node.classList.add("error");
        node.textContent = "Offline";
      }
      return;
    }
    if (!state.sessionId) {
      node.classList.add("idle");
      node.textContent = "No sessions";
      return;
    }
    if (!state.lastUpdated) {
      node.classList.add("loading");
      node.textContent = "Connecting…";
      return;
    }
    node.classList.add("ok");
    node.textContent = "Live · " + fmtClock(state.lastUpdated);
  }

  function showError(message) {
    state.error = message;
    if (state.snapshot) state.stale = true;
    byId("error-message").textContent = message;
    byId("error-banner").hidden = false;
    renderLiveStatus();
  }

  function clearError() {
    state.error = null;
    state.stale = false;
    byId("error-banner").hidden = true;
    renderLiveStatus();
  }

  /* ---------------- snapshot refresh ---------------- */

  async function refreshSnapshot(manual) {
    if (!state.sessionId) return;
    // Timer ticks never abort a snapshot that is still being fetched: a slow
    // OpenCode service would otherwise be cancelled every two seconds and
    // never get a chance to answer. A manual refresh may still restart it.
    if (state.refreshing && !manual) return;
    if (state.controller) state.controller.abort();
    const controller = new AbortController();
    state.controller = controller;
    state.refreshing = true;
    const sid = state.sessionId;
    try {
      const data = await apiGet(
        "/api/sessions/" + encodeURIComponent(sid) + "/snapshot",
        { signal: controller.signal }
      );
      if (state.sessionId !== sid || controller.signal.aborted) return;
      state.snapshot = data || null;
      state.lastUpdated = new Date();
      state.sessionsFailed = false;
      clearError();
      reconcileSelection();
      renderAll();
    } catch (error) {
      if (error && error.name === "AbortError") return;
      if (state.sessionId !== sid) return;
      showError(
        error && error.message ? error.message : "Could not refresh the context snapshot."
      );
      renderAll();
    } finally {
      if (state.controller === controller) {
        state.controller = null;
        state.refreshing = false;
      }
    }
    void manual;
  }

  function startPolling() {
    if (state.pollTimer) return;
    state.pollTimer = window.setInterval(() => {
      if (
        !document.hidden &&
        state.sessionId &&
        !state.sessionsFailed &&
        !state.refreshing
      ) {
        refreshSnapshot(false);
      }
    }, POLL_MS);
  }

  /* ---------------- rendering ---------------- */

  function setModeButtons() {
    byId("mode-switch")
      .querySelectorAll(".seg-btn")
      .forEach((button) => {
        button.classList.toggle("on", button.dataset.mode === state.mode);
      });
  }

  function legendItem(dotClass, label, value) {
    const item = el("span", "legend-item");
    item.append(el("i", "dot " + dotClass));
    item.append(document.createTextNode(label));
    if (value) item.append(el("span", "num", value));
    return item;
  }

  function renderWindow() {
    const title = byId("session-title");
    const modelLine = byId("window-model");
    const headline = byId("window-headline");
    const bar = byId("window-bar");
    const legend = byId("window-legend");
    const note = byId("window-bar-note");
    clear(bar);
    clear(legend);
    note.textContent = "";

    const snapshot = state.snapshot;
    if (!snapshot) {
      title.textContent = state.sessionId ? "Loading…" : "Context Lens";
      modelLine.textContent = state.sessionsFailed && !state.sessionId ? "" : "";
      headline.textContent = "—";
      return;
    }

    const session = currentSession();
    title.textContent = session && session.title ? session.title : "(untitled)";
    const w = snapshot.window || {};
    const model = w.model || {};
    modelLine.textContent = [model.providerID, model.id, model.variant]
      .filter(Boolean)
      .join(" / ");

    headline.textContent =
      fmtTokens(w.measured) +
      " of " +
      fmtTokens(w.limit) +
      " · " +
      fmtPct(w.usedPct) +
      (w.estimated ? " · estimated" : "");

    if (w.freeUntilCompaction !== null && w.freeUntilCompaction !== undefined) {
      note.textContent = "free until compaction " + fmtTokens(w.freeUntilCompaction);
    } else {
      note.textContent = w.estimated ? "estimated prompt" : "measured prompt";
    }

    const groups = snapshotGroups();
    const measured = Number(w.measured) || 0;

    const used = el("div", "w-used");
    used.style.flex = "0 0 " + clampPct(w.usedPct) + "%";
    if (groups.length && measured > 0) {
      for (const group of groups) {
        const seg = el("span", "w-used-seg");
        seg.style.width = clampPct((Number(group.tokens) || 0) / measured * 100) + "%";
        seg.style.background = group.color;
        used.append(seg);
      }
    } else if ((Number(w.usedTokens) || 0) > 0) {
      const seg = el("span", "w-used-seg");
      seg.style.flex = "1 1 auto";
      seg.style.background = "#5b6475";
      used.append(seg);
    }
    bar.append(used);

    const headroom = el("div", "w-headroom");
    headroom.style.flex = "0 0 " + clampPct(w.headroomPct) + "%";
    bar.append(headroom);

    const reserve = el("div", "w-reserve");
    reserve.style.flex = "0 0 " + clampPct(w.reservePct) + "%";
    bar.append(reserve);

    if (w.triggerPct !== null && w.triggerPct !== undefined) {
      const trigger = el("span", "w-trigger");
      trigger.style.left = clampPct(w.triggerPct) + "%";
      bar.append(trigger);
    }

    legend.append(
      legendItem(
        "used",
        "used context",
        fmtPct(w.usedPct) + " · " + fmtTokens(w.usedTokens)
      )
    );
    legend.append(
      legendItem(
        "",
        "headroom",
        fmtPct(w.headroomPct) + " · " + fmtTokens(w.headroomTokens)
      )
    );
    legend.append(
      legendItem(
        "hatch",
        "output reserve",
        fmtPct(w.reservePct) + " · " + fmtTokens(w.reserveTokens)
      )
    );
    if (w.trigger !== null && w.trigger !== undefined) {
      legend.append(
        legendItem(
          "trigger",
          "compaction trigger",
          fmtTokens(w.trigger) + (w.triggerPct !== null ? " · " + fmtPct(w.triggerPct) : "")
        )
      );
    }
    if (w.estimated) {
      legend.append(legendItem("used", "shares scaled to estimated total"));
    }
  }

  function renderGroupsLine() {
    const bar = byId("used-bar");
    const tiles = byId("group-tiles");
    const groups = snapshotGroups();
    const measured = Number(state.snapshot.window && state.snapshot.window.measured) || 0;
    tiles.hidden = false;
    clear(tiles);

    if (!groups.length || measured <= 0) {
      bar.append(el("div", "line-empty", "No context groups yet."));
      return;
    }

    const active = activeGroupId();
    let offset = 0;
    for (const group of groups) {
      const share = clampPct(((Number(group.tokens) || 0) / measured) * 100);
      const seg = el("button", "bar-seg group");
      seg.type = "button";
      seg.dataset.group = group.id;
      seg.style.left = offset + "%";
      seg.style.width = share + "%";
      seg.style.background = group.color;
      offset += share;
      seg.classList.toggle("selected", group.id === active);
      seg.classList.toggle("dim", group.id !== active);
      seg.title = group.label + " · " + fmtTokens(group.tokens) + " tokens";
      seg.setAttribute(
        "aria-label",
        group.label + ": " + fmtTokens(group.tokens) + " tokens, " + fmtPct(share) + " of used context"
      );
      bar.append(seg);
    }

    for (const group of groups) {
      const button = el("button", "group-tile");
      button.type = "button";
      button.dataset.group = group.id;
      button.style.setProperty("--c", group.color);
      button.classList.toggle("selected", group.id === active);
      button.setAttribute("aria-pressed", group.id === active ? "true" : "false");
      const top = el("span", "gt-top");
      top.append(el("i", "dot"));
      top.append(el("span", "gt-name", group.label));
      button.append(top);
      button.append(el("span", "gt-tok", fmtTokens(group.tokens)));
      button.append(
        el(
          "span",
          "gt-pct",
          "est. " + fmtPct(((Number(group.tokens) || 0) / measured) * 100) + " of used"
        )
      );
      tiles.append(button);
    }
  }

  function requestTotalKeys(key) {
    if (key === "pending") {
      const pending = currentPending();
      return pending && Array.isArray(pending.items) ? pending.items : [];
    }
    return requestKeysFor(key);
  }

  function requestByteTotal(keys) {
    let total = 0;
    for (const key of keys || []) {
      const item = itemByKey(key);
      if (item) total += Logic.itemBytes(item);
    }
    return total;
  }

  function appendByteTotal(node, keys, prefix) {
    node.append(el("span", "rs-sep", "\u00b7"));
    node.append(el("span", "", (prefix || "") + Logic.formatBytes(requestByteTotal(keys))));
  }

  function renderRequestSummary(key) {
    const summary = byId("request-summary");
    clear(summary);
    summary.dataset.key = key || "";
    if (!state.snapshot || !key) {
      summary.hidden = true;
      return;
    }
    if (key === "pending") {
      const pending = currentPending();
      if (!pending) {
        summary.hidden = true;
        return;
      }
      summary.append(el("strong", "", "Pending next request"));
      summary.append(el("span", "rs-sep", "·"));
      summary.append(
        el("span", "pos", "+≈" + fmtTokens(pending.tokens) + " tokens (estimated)")
      );
      summary.append(el("span", "rs-sep", "·"));
      summary.append(el("span", "", "not yet in the measured prompt"));
      appendByteTotal(summary, requestTotalKeys("pending"), "total ");
      summary.hidden = false;
      return;
    }
    const request = requestByKey(key);
    if (!request) {
      summary.hidden = true;
      return;
    }
    summary.append(el("strong", "", "Request seq " + request.seq));
    if (request.label) {
      summary.append(el("span", "rs-sep", "·"));
      summary.append(el("span", "", request.label));
    }
    summary.append(el("span", "rs-sep", "·"));
    summary.append(
      el("span", "", "prompt after " + fmtTokens(request.prompt) + " tokens")
    );
    summary.append(el("span", "rs-sep", "·"));
    const delta = Number(request.delta) || 0;
    if (delta < 0) {
      summary.append(
        el(
          "span",
          "neg",
          "−" + fmtTokens(Math.abs(delta)) + " tokens — context reduced"
        )
      );
    } else if (delta > 0) {
      const positive = el("span", "pos", "+" + fmtTokens(delta) + " tokens");
      if (request.color) positive.style.color = request.color;
      summary.append(positive);
    } else {
      summary.append(el("span", "pos", "+0 tokens"));
    }
    appendByteTotal(summary, requestTotalKeys(key), "total ");
    summary.hidden = false;
  }

  function renderTimelineZoomControls() {
    const zoom = state.timelineZoom;
    byId("timeline-zoom-level").textContent = zoom.toFixed(1) + "×";
    byId("timeline-zoom-out").disabled = zoom <= Logic.Z_MIN;
    byId("timeline-zoom-fit").disabled = zoom <= Logic.Z_MIN;
    byId("timeline-zoom-in").disabled = zoom >= Logic.Z_MAX;
  }

  function zoomTimeline(newZoom, options = {}) {
    const zoom = Logic.clampZoom(newZoom);
    if (zoom === state.timelineZoom) return;
    const viewport = byId("used-bar");
    const track = byId("timeline-track");
    if (!viewport || !track) {
      state.timelineZoom = zoom;
      renderTimelineZoomControls();
      return;
    }

    const oldWidth =
      track.getBoundingClientRect().width ||
      viewport.clientWidth * state.timelineZoom;
    const oldScroll = viewport.scrollLeft;
    let centreFraction = null;
    if (options.mode === "selected") {
      const selected = track.querySelector(".selected");
      if (selected) {
        const vpRect = viewport.getBoundingClientRect();
        const selRect = selected.getBoundingClientRect();
        const centre = oldScroll + (selRect.left - vpRect.left) + selRect.width / 2;
        centreFraction = oldWidth > 0 ? centre / oldWidth : null;
      }
    }

    state.timelineZoom = zoom;
    track.style.width = zoom * 100 + "%";
    renderTimelineZoomControls();

    const newWidth =
      track.getBoundingClientRect().width || viewport.clientWidth * zoom;
    const maxScroll = Math.max(0, track.scrollWidth - viewport.clientWidth);
    let nextScroll;
    if (options.mode === "fit") {
      nextScroll = 0;
    } else if (options.mode === "selected" && centreFraction !== null) {
      nextScroll = centreFraction * newWidth - viewport.clientWidth / 2;
    } else {
      const anchorX =
        options.anchorX === undefined
          ? viewport.clientWidth / 2
          : options.anchorX;
      nextScroll = Logic.anchoredScroll(
        oldScroll,
        anchorX,
        viewport.clientWidth,
        oldWidth,
        newWidth
      );
    }
    viewport.scrollLeft = Math.min(maxScroll, Math.max(0, Math.round(nextScroll)));
    if (options.mode === "selected") ensureTimelineSelectionVisible();
  }

  function ensureTimelineSelectionVisible() {
    const viewport = byId("used-bar");
    const track = byId("timeline-track");
    if (!viewport || !track) return;
    const selected = track.querySelector(".selected");
    if (!selected) return;
    const left = selected.offsetLeft;
    const right = left + selected.offsetWidth;
    const viewLeft = viewport.scrollLeft;
    const viewRight = viewLeft + viewport.clientWidth;
    const maxScroll = Math.max(0, track.scrollWidth - viewport.clientWidth);
    const margin = 24;
    if (left < viewLeft) {
      viewport.scrollLeft = Math.min(maxScroll, Math.max(0, left - margin));
    } else if (right > viewRight) {
      viewport.scrollLeft = Math.min(
        maxScroll,
        Math.max(0, right - viewport.clientWidth + margin)
      );
    }
  }

  function renderTimelineLine(previousTimeline) {
    const bar = byId("used-bar");
    const pending = byId("pending-strip");
    const requestSelect = byId("request-select");
    const jumpLatest = byId("jump-latest");
    const note = byId("mode-note");
    const requests = requestList();
    const effective = effectiveRequestKey();
    const latest = latestRequestKey();
    const pendingOk = pendingAvailable();

    note.textContent = "one band per request · oldest → newest · click a band";
    requestSelect.hidden = !requests.length;
    bar.classList.add("timeline-viewport");
    byId("timeline-controls").hidden = !requests.length;

    clear(requestSelect);
    for (const request of requests) {
      const option = el("option");
      option.value = request.key;
      const delta = Number(request.delta) || 0;
      const added = Number(request.added) || 0;
      const sign =
        added > 0
          ? "+" + fmtTokens(added)
          : delta < 0
            ? "−" + fmtTokens(Math.abs(delta))
            : "+0";
      option.textContent =
        "seq " + request.seq + " · " + sign + " · " + (request.label || "request");
      requestSelect.append(option);
    }
    if (pendingOk) {
      const option = el(
        "option",
        "",
        "Next request (pending, ≈" + fmtTokens(currentPending().tokens) + ")"
      );
      option.value = "pending";
      requestSelect.append(option);
    }
    if (effective) {
      const hasOption = Array.from(requestSelect.options).some(
        (option) => option.value === effective
      );
      if (hasOption) requestSelect.value = effective;
    }

    const showJump = !!state.pinnedRequestKey && state.pinnedRequestKey !== latest && !!latest;
    jumpLatest.hidden = !showJump;

    if (!requests.length) {
      bar.append(el("div", "line-empty", "No model requests yet."));
      renderRequestSummary(null);
      state.renderedTimelineKey = null;
      return;
    }

    renderRequestSummary(effective);
    renderTimelineZoomControls();

    const track = el("div", "timeline-track");
    track.id = "timeline-track";
    track.style.width = state.timelineZoom * 100 + "%";
    bar.append(track);

    const layout = timelineLayout(state.snapshot);
    if (!layout.length) {
      track.append(
        el("div", "line-empty", "No positive request additions in this epoch.")
      );
    } else {
      for (const entry of layout) {
        const request = entry.request;
        const selected = request.key === effective;
        if (entry.marker) {
          const marker = el("button", "bar-marker", "▾");
          marker.type = "button";
          marker.dataset.request = request.key;
          marker.style.left = entry.leftPct + "%";
          marker.classList.toggle("selected", selected);
          marker.title =
            "seq " +
            request.seq +
            " · " +
            fmtSigned(Number(request.delta) || 0) +
            " tokens · " +
            (request.label || "");
          marker.setAttribute(
            "aria-label",
            "Request seq " +
              request.seq +
              ", " +
              fmtSigned(Number(request.delta) || 0) +
              " tokens, context reduced, " +
              (request.label || "")
          );
          track.append(marker);
        } else {
          const seg = el("button", "bar-seg timeline");
          seg.type = "button";
          seg.dataset.request = request.key;
          seg.style.left = entry.leftPct + "%";
          seg.style.width = Math.max(entry.widthPct, 0.4) + "%";
          seg.style.background = request.color;
          seg.classList.toggle("selected", selected);
          seg.title =
            "seq " +
            request.seq +
            " · +" +
            fmtTokens(Number(request.added) || 0) +
            " tokens · " +
            (request.label || "");
          seg.setAttribute(
            "aria-label",
            "Request seq " +
              request.seq +
              ", plus " +
              fmtTokens(Number(request.added) || 0) +
              " tokens, " +
              (request.label || "") +
              ". Click to inspect."
          );
          track.append(seg);
        }
      }
    }

    const previousKey = previousTimeline ? previousTimeline.key : null;
    const reveal = Logic.shouldRevealSelection(previousKey, effective);
    if (reveal) {
      ensureTimelineSelectionVisible();
    } else {
      const maxScroll = Math.max(0, track.scrollWidth - bar.clientWidth);
      bar.scrollLeft = Math.min(
        maxScroll,
        Math.max(0, previousTimeline ? previousTimeline.scrollLeft : 0)
      );
    }
    state.renderedTimelineKey = effective;

    clear(pending);
    if (pendingOk) {
      const pendingData = currentPending();
      pending.hidden = false;
      pending.textContent =
        "Next request +≈" + fmtTokens(pendingData.tokens) + " · estimated";
      pending.dataset.request = "pending";
      pending.classList.toggle("selected", effective === "pending");
      pending.setAttribute(
        "aria-pressed",
        effective === "pending" ? "true" : "false"
      );
      pending.title =
        "Pending next request: about " +
        fmtTokens(pendingData.tokens) +
        " estimated tokens not yet in the measured prompt";
    } else {
      pending.hidden = true;
    }
  }

  function renderNotice() {
    const node = byId("context-notice");
    if (state.notice) {
      node.textContent = state.notice;
      node.hidden = false;
    } else {
      node.textContent = "";
      node.hidden = true;
    }
  }

  function renderUsedLine() {
    const bar = byId("used-bar");
    const tiles = byId("group-tiles");
    const pending = byId("pending-strip");
    const requestSelect = byId("request-select");
    const jumpLatest = byId("jump-latest");
    const summary = byId("request-summary");
    const note = byId("mode-note");
    const previousTimeline =
      state.mode === "timeline" && byId("timeline-track")
        ? { scrollLeft: bar.scrollLeft, key: state.renderedTimelineKey }
        : null;
    clear(bar);
    clear(tiles);
    clear(pending);
    pending.hidden = true;
    requestSelect.hidden = true;
    jumpLatest.hidden = true;
    summary.hidden = true;
    byId("timeline-controls").hidden = true;
    if (state.mode === "groups" || !state.snapshot) {
      bar.classList.remove("timeline-viewport", "dragging");
      state.timelineDrag = null;
      state.renderedTimelineKey = null;
    }
    setModeButtons();

    if (!state.snapshot) {
      note.textContent = "";
      return;
    }

    if (state.mode !== "groups") {
      tiles.hidden = true;
      renderTimelineLine(previousTimeline);
      return;
    }

    note.textContent =
      "groups · click a layer to filter the inspector · token counts are estimates scaled to the measured prompt";
    renderGroupsLine();
  }

  function renderEmptyPreview(message) {
    const preview = byId("inspector-preview");
    clear(preview);
    const wrap = el("div", "empty-state");
    wrap.append(el("p", "", message));
    preview.append(wrap);
    state.previewKey = null;
    state.previewName = null;
  }

  function emptyList(message) {
    const list = byId("inspector-list");
    clear(list);
    const wrap = el("div", "empty-state");
    wrap.append(el("p", "", message));
    list.append(wrap);
  }

  function buildRecentExplorer(parsed, rawText) {
    const root = el("div", "recent-explorer");
    const explorer = {
      filter: "all",
      query: "",
      selectedId: parsed.groups.length ? parsed.groups[0].id : null,
      raw: false,
    };
    const rowById = new Map();
    const toolbar = el("div", "recent-toolbar");
    const filters = el("div", "recent-filters");
    filters.setAttribute("role", "group");
    filters.setAttribute("aria-label", "Filter recent events");
    const filterDefs = [
      ["all", "All", parsed.counts.groups],
      ["messages", "Messages", parsed.counts.messages],
      ["tool-calls", "Tool calls", parsed.counts.toolCalls],
      ["tool-results", "Tool results", parsed.counts.toolResults],
    ];
    const filterButtons = new Map();
    for (const [key, label, count] of filterDefs) {
      const button = el("button", "recent-filter", label + " " + count);
      button.type = "button";
      button.dataset.filter = key;
      button.addEventListener("click", () => {
        explorer.filter = key;
        renderExplorer();
      });
      filterButtons.set(key, button);
      filters.append(button);
    }
    const searchWrap = el("div", "recent-search-wrap");
    const search = el("input", "recent-search");
    search.type = "search";
    search.placeholder = "Filter recent…";
    search.setAttribute("aria-label", "Filter recent events by text");
    search.addEventListener("input", () => {
      explorer.query = search.value;
      renderExplorer();
    });
    searchWrap.append(search);
    const rawButton = el("button", "recent-raw-toggle", "Raw text");
    rawButton.type = "button";
    rawButton.addEventListener("click", () => {
      explorer.raw = !explorer.raw;
      renderExplorer();
    });
    toolbar.append(filters, searchWrap, rawButton);

    const body = el("div", "recent-body");
    const list = el("div", "recent-list");
    const detail = el("div", "recent-detail");
    body.append(list, detail);
    const rawPre = el("pre", "pv-content recent-raw", rawText);
    rawPre.hidden = true;
    root.append(toolbar, body, rawPre);

    function detailHead(title, bytes, truncated) {
      const head = el("div", "recent-detail-head");
      head.append(el("strong", "recent-detail-title", title));
      if (bytes !== null && bytes !== undefined) {
        head.append(el("span", "recent-detail-size num", Logic.formatBytes(bytes)));
      }
      if (truncated) head.append(el("span", "recent-tag", "truncated"));
      return head;
    }

    function appendCallBody(node, call) {
      if (call.argsValid) {
        node.append(el("div", "recent-subhead", "Arguments (JSON)"));
        node.append(el("pre", "recent-detail-text", call.argsPretty));
        const raw = el("details", "recent-raw-call");
        raw.append(el("summary", "", "Raw call text"));
        raw.append(el("pre", "recent-detail-text", call.text));
        node.append(raw);
      } else {
        node.append(el("pre", "recent-detail-text", call.text));
      }
    }

    function renderRecentDetail(group) {
      clear(detail);
      if (!group) {
        detail.append(el("div", "recent-empty", "No event selected."));
        return;
      }
      if (group.kind !== "tool") {
        const event = group.event;
        detail.append(detailHead(event.label, event.bytes, event.truncated));
        detail.append(el("pre", "recent-detail-text", event.text));
        return;
      }
      const call = group.call;
      const result = group.result;
      const callSection = el("section", "recent-detail-section");
      if (call) {
        callSection.append(detailHead("Tool call · " + call.toolName, call.bytes, false));
        appendCallBody(callSection, call);
      }
      const resultSection = el("section", "recent-detail-section");
      if (result) {
        resultSection.append(detailHead("Tool result", result.bytes, result.truncated));
        resultSection.append(el("pre", "recent-detail-text", result.text));
      }
      if (explorer.filter === "tool-calls" && result) {
        detail.append(callSection);
        const extra = el("details", "recent-extra");
        extra.append(el("summary", "", "Tool result (" + Logic.formatBytes(result.bytes) + ")"));
        extra.append(resultSection);
        detail.append(extra);
      } else if (explorer.filter === "tool-results" && call) {
        detail.append(resultSection);
        const extra = el("details", "recent-extra");
        extra.append(el("summary", "", "Tool call (" + Logic.formatBytes(call.bytes) + ")"));
        extra.append(callSection);
        detail.append(extra);
      } else {
        if (call) detail.append(callSection);
        if (result) detail.append(resultSection);
      }
    }

    function selectGroup(id) {
      explorer.selectedId = id;
      for (const [groupId, row] of rowById) {
        const on = groupId === id;
        row.classList.toggle("selected", on);
        row.setAttribute("aria-pressed", on ? "true" : "false");
      }
      renderRecentDetail(parsed.groups.find((group) => group.id === id) || null);
    }

    function renderRecentList(visible) {
      clear(list);
      rowById.clear();
      if (!visible.length) {
        list.append(el("div", "recent-empty", "No matching events."));
        return;
      }
      for (const group of visible) {
        const row = el("button", "recent-row");
        row.type = "button";
        row.dataset.group = group.id;
        row.dataset.role = group.kind;
        const selected = group.id === explorer.selectedId;
        row.classList.toggle("selected", selected);
        row.setAttribute("aria-pressed", selected ? "true" : "false");
        const top = el("div", "recent-row-top");
        const sub = el("div", "recent-row-sub");
        if (group.kind === "tool") {
          const call = group.call;
          const result = group.result;
          const badge = call ? call.toolName || "tool" : "tool result";
          top.append(el("span", "recent-badge", badge));
          top.append(
            el("span", "recent-row-title", result ? result.preview || "Tool result" : call.preview || "Tool call")
          );
          top.append(
            el("span", "recent-row-size num", Logic.formatBytes(result ? result.bytes : call ? call.bytes : 0))
          );
          const bits = [];
          if (call) bits.push("call " + Logic.formatBytes(call.bytes));
          if (result) bits.push("result " + Logic.formatBytes(result.bytes));
          if (result && result.truncated) bits.push("truncated");
          sub.textContent = bits.join(" → ") || "tool";
        } else {
          const event = group.event;
          top.append(el("span", "recent-badge", event.label));
          top.append(el("span", "recent-row-title", event.preview || "(empty)"));
          top.append(el("span", "recent-row-size num", Logic.formatBytes(event.bytes)));
          if (event.truncated) sub.textContent = "truncated";
        }
        row.append(top);
        if (sub.textContent) row.append(sub);
        row.addEventListener("click", () => selectGroup(group.id));
        rowById.set(group.id, row);
        list.append(row);
      }
      const current = visible.find((group) => group.id === explorer.selectedId);
      renderRecentDetail(current || null);
    }

    function renderExplorer() {
      for (const [key, button] of filterButtons) {
        const on = key === explorer.filter;
        button.classList.toggle("on", on);
        button.setAttribute("aria-pressed", on ? "true" : "false");
      }
      rawButton.textContent = explorer.raw ? "Explorer" : "Raw text";
      rawButton.setAttribute("aria-pressed", explorer.raw ? "true" : "false");
      rawPre.hidden = !explorer.raw;
      body.hidden = explorer.raw;
      filters.hidden = explorer.raw;
      searchWrap.hidden = explorer.raw;
      if (explorer.raw) return;
      const visible = Logic.filterRecentGroups(parsed.groups, explorer.filter, explorer.query);
      if (!visible.some((group) => group.id === explorer.selectedId)) {
        explorer.selectedId = visible.length ? visible[0].id : null;
      }
      renderRecentList(visible);
    }

    renderExplorer();
    return root;
  }

  function renderItemPreview(info) {
    const preview = byId("inspector-preview");
    clear(preview);
    state.previewKey = info.pkey;
    state.previewName = info.item.name;

    const crumb = el("div", "pv-crumb");
    crumb.append(el("span", "", "All context"));
    crumb.append(el("span", "crumb-sep", "›"));
    crumb.append(el("span", "", info.groupLabel));
    crumb.append(el("span", "crumb-sep", "›"));
    crumb.append(el("span", "", info.item.name));
    preview.append(crumb);

    const head = el("div", "pv-head");
    head.append(el("h3", "", info.item.name));
    const chip = el("span", "chip", info.groupLabel);
    chip.style.setProperty("--chip", info.color);
    head.append(chip);
    preview.append(head);

    const meta = el("div", "pv-meta");
    meta.append(el("strong", "", fmtTokens(info.tokens)));
    meta.append(document.createTextNode(" tokens"));
    meta.append(el("span", "sep", "\u00b7"));
    meta.append(document.createTextNode(Logic.formatBytes(Logic.itemBytes(info.item))));
    meta.append(el("span", "sep", "·"));
    meta.append(document.createTextNode(info.shareText));
    if (info.item.subtitle) {
      meta.append(el("span", "sep", "·"));
      meta.append(document.createTextNode(info.item.subtitle));
    }
    preview.append(meta);

    if (!info.item.hasContent) {
      preview.append(el("pre", "pv-content", "Content unavailable for this item."));
      return;
    }

    const cached = state.contentCache.get(info.pkey);
    if (!cached) {
      preview.append(el("pre", "pv-content loading", "Loading content…"));
      loadContent(info.item.key, info.item.contentId, info.pkey);
      return;
    }
    if (cached.error) {
      preview.append(el("pre", "pv-content", "Content unavailable for this item."));
      return;
    }

    if (Array.isArray(cached.sections) && cached.sections.length) {
      const boxes = el("div", "pv-sections");
      for (const section of cached.sections) {
        const box = el("section", "pv-section");
        box.append(el("div", "pv-section-label", section.label));
        if (section.label === "Recent messages") {
          const parsed = Logic.parseRecent(section.text);
          if (parsed.events.length && !parsed.preamble) {
            box.append(buildRecentExplorer(parsed, section.text));
          } else {
            box.append(el("pre", "pv-content", section.text));
          }
        } else {
          box.append(el("pre", "pv-content", section.text));
        }
        boxes.append(box);
      }
      preview.append(boxes);
    } else {
      preview.append(el("pre", "pv-content", cached.text));
    }
    if (cached.truncated) {
      preview.append(el("p", "pv-note", "Showing the first 256 KiB of this item."));
    }
    const actions = el("div", "pv-actions");
    actions.append(
      el(
        "span",
        "",
        cached.truncated
          ? "Truncated for display"
          : "Full text loaded · " + cached.text.length.toLocaleString("en-US") + " characters"
      )
    );
    const open = el("button", "link-btn", "Open full content");
    open.type = "button";
    open.dataset.action = "open-content";
    actions.append(open);
    preview.append(actions);
  }

  async function loadContent(itemKey, contentId, pkey) {
    const sid = state.sessionId;
    if (!sid || !itemKey) return;
    const cacheKey = pkey || contentCacheKey(sid, itemKey, contentId);
    if (state.contentCache.has(cacheKey)) {
      if (state.previewKey === cacheKey) {
        state.previewKey = null;
        renderPreview();
      }
      return;
    }
    if (state.contentController) state.contentController.abort();
    const controller = new AbortController();
    state.contentController = controller;

    try {
      const data = await apiGet(
        "/api/sessions/" +
          encodeURIComponent(sid) +
          "/items/" +
          encodeURIComponent(itemKey) +
          "/content",
        { signal: controller.signal }
      );
      if (state.sessionId !== sid || controller.signal.aborted) return;
      const sections = Array.isArray(data.sections)
        ? data.sections
            .filter((section) => section && typeof section.label === "string")
            .map((section) => ({
              label: section.label,
              text: String(section.text === null || section.text === undefined ? "" : section.text),
            }))
        : null;
      state.contentCache.set(cacheKey, {
        text: String(data.text === null || data.text === undefined ? "" : data.text),
        truncated: Boolean(data.truncated),
        sections: sections && sections.length ? sections : null,
      });
    } catch (error) {
      if (error && error.name === "AbortError") return;
      if (state.sessionId !== sid) return;
      state.contentCache.set(cacheKey, { error: true });
    }

    if (state.sessionId === sid && state.previewKey === cacheKey) {
      state.previewKey = null;
      renderPreview();
    }
  }

  function openContentDialog() {
    let item = null;
    if (state.mode === "groups") {
      item = itemByKey(activeGroupItemKey());
    } else {
      const requestKey = effectiveRequestKey();
      if (!requestKey || !requestList().length) return;
      item = itemByKey(activeRequestItemKey(requestKey));
    }
    if (!item) return;
    const cached = state.contentCache.get(itemCacheKey(item));
    if (!cached || cached.error) return;
    byId("content-dialog-text").textContent = cached.text;
    const dialog = byId("content-dialog");
    if (!dialog.open) dialog.showModal();
  }

  function renderGroupsInspector() {
    const crumb = byId("inspector-crumb");
    const list = byId("inspector-list");
    const groups = snapshotGroups();
    const group = groupById(state.groupId) || groups[0] || null;

    if (!group) {
      crumb.append(el("span", "crumb-current", "All context"));
      emptyList("No context groups yet.");
      renderEmptyPreview("No context groups yet.");
      return;
    }

    state.groupId = group.id;
    const keys = groupKeys(group.id);
    const activeKey = activeGroupItemKey();
    if (activeKey !== state.groupItemKey) state.groupItemKey = activeKey;
    const item = itemByKey(activeKey);

    crumb.append(el("span", "", "All context"));
    crumb.append(el("span", "crumb-sep", "›"));
    crumb.append(el("span", "crumb-current", group.label));
    if (item) {
      crumb.append(el("span", "crumb-sep", "›"));
      crumb.append(el("span", "crumb-current", item.name));
    }

    const head = el("div", "list-head");
    head.append(el("span", "", group.label));
    head.append(
      el("span", "num", keys.length + " items · " + fmtTokens(group.tokens) + " tokens (est.)")
    );
    list.append(head);

    if (!keys.length) {
      emptyList("No items in this layer.");
      renderEmptyPreview("No items in this layer.");
      return;
    }

    const shown = Math.min(keys.length, Math.max(PAGE_ROWS, state.groupShown || PAGE_ROWS));
    let maxTokens = 1;
    for (const key of keys) {
      const rowItem = itemByKey(key);
      if (rowItem) maxTokens = Math.max(maxTokens, Number(rowItem.tokens) || 0);
    }

    for (const key of keys.slice(0, shown)) {
      const rowItem = itemByKey(key);
      if (!rowItem) continue;
      const row = el("button", "insp-row");
      row.type = "button";
      row.dataset.key = key;
      row.classList.toggle("selected", key === activeKey);
      row.setAttribute("aria-pressed", key === activeKey ? "true" : "false");
      row.dataset.kind = rowItem.kind || "";
      const top = el("span", "row-top");
      top.append(el("span", "row-name", rowItem.name));
      top.append(el("span", "row-tok", fmtTokens(rowItem.tokens)));
      row.append(top);
      row.append(
        el("span", "row-sub", Logic.itemKindLabel(rowItem.kind, rowItem.subtitle || "context"))
      );
      const bar = el("span", "row-bar");
      const fill = el("span", "row-bar-fill");
      fill.style.width =
        Math.max(3, Math.round(((Number(rowItem.tokens) || 0) / maxTokens) * 100)) + "%";
      fill.style.setProperty("--c", Logic.itemColor(rowItem, group.color));
      bar.append(fill);
      row.append(bar);
      list.append(row);
    }

    if (keys.length > shown) {
      const more = el("button", "show-more", "Show more (" + (keys.length - shown) + " remaining)");
      more.type = "button";
      more.dataset.action = "show-more";
      list.append(more);
    }
  }

  function renderTimelineInspector() {
    const crumb = byId("inspector-crumb");
    const list = byId("inspector-list");
    const requests = requestList();
    const requestKey = effectiveRequestKey();

    crumb.append(el("span", "", "All context"));
    crumb.append(el("span", "crumb-sep", "›"));
    crumb.append(el("span", "crumb-current", "Timeline"));

    if (!requests.length) {
      emptyList("No model requests yet.");
      return;
    }

    const request = requestByKey(requestKey);
    const pending = requestKey === "pending" ? currentPending() : null;
    const keys = requestKeysFor(requestKey);
    const activeKey = activeRequestItemKey(requestKey);
    if (activeKey !== state.requestItemKey) state.requestItemKey = activeKey;
    const item = itemByKey(activeKey);

    if (requestKey === "pending") {
      crumb.append(el("span", "crumb-sep", "›"));
      crumb.append(el("span", "crumb-current", "Pending next request"));
    } else if (request) {
      crumb.append(el("span", "crumb-sep", "›"));
      crumb.append(el("span", "crumb-current", "Request seq " + request.seq));
    }
    if (item) {
      crumb.append(el("span", "crumb-sep", "›"));
      crumb.append(el("span", "crumb-current", item.name));
    }

    const head = el("div", "list-head");
    if (requestKey === "pending") {
      head.append(el("span", "", "Pending next request"));
      head.append(
        el(
          "span",
          "num",
          "≈" + fmtTokens(pending ? pending.tokens : 0) + " tokens (estimated)"
        )
      );
    } else if (request) {
      head.append(el("span", "", "Request seq " + request.seq));
      const delta = Number(request.delta) || 0;
      const value =
        delta < 0
          ? "−" + fmtTokens(Math.abs(delta)) + " tokens"
          : "+" + fmtTokens(Number(request.added) || 0) + " tokens (est. shares)";
      head.append(el("span", "num", value));
    }
    head.append(
      el("span", "num", "total " + Logic.formatBytes(requestByteTotal(keys)))
    );
    list.append(head);

    if (!keys.length) {
      if (request && Number(request.delta) < 0) {
        emptyList("No items were added; this request reduced the context.");
      } else {
        emptyList("Item breakdown unavailable for this request.");
      }
      return;
    }

    const shown = Math.min(keys.length, Math.max(PAGE_ROWS, state.groupShown || PAGE_ROWS));
    let maxTokens = 1;
    for (const key of keys) {
      const rowItem = itemByKey(key);
      if (rowItem) {
        maxTokens = Math.max(maxTokens, Number(rowItem.eventTokens) || 0);
      }
    }

    for (const key of keys.slice(0, shown)) {
      const rowItem = itemByKey(key);
      if (!rowItem) continue;
      const rowGroup = groupById(rowItem.groupId);
      const color = Logic.itemColor(
        rowItem,
        rowGroup ? rowGroup.color : request ? request.color : "#7c8799"
      );
      const tokens = Number(rowItem.eventTokens) || 0;
      const row = el("button", "insp-row");
      row.type = "button";
      row.dataset.key = key;
      row.classList.toggle("selected", key === activeKey);
      row.setAttribute("aria-pressed", key === activeKey ? "true" : "false");
      row.dataset.kind = rowItem.kind || "";
      const top = el("span", "row-top");
      top.append(el("span", "row-name", rowItem.name));
      top.append(el("span", "row-tok", fmtTokens(tokens)));
      row.append(top);
      row.append(
        el("span", "row-sub", Logic.itemKindLabel(rowItem.kind, rowItem.subtitle || "context"))
      );
      const bar = el("span", "row-bar");
      const fill = el("span", "row-bar-fill");
      fill.style.width = Math.max(3, Math.round((tokens / maxTokens) * 100)) + "%";
      fill.style.setProperty("--c", color);
      bar.append(fill);
      row.append(bar);
      list.append(row);
    }

    if (keys.length > shown) {
      const more = el(
        "button",
        "show-more",
        "Show more (" + (keys.length - shown) + " remaining)"
      );
      more.type = "button";
      more.dataset.action = "show-more";
      list.append(more);
    }
  }

  function renderPreview() {
    if (!state.snapshot) {
      renderEmptyPreview(
        state.sessionId ? "Loading context…" : "No OpenCode sessions found."
      );
      return;
    }

    if (state.mode !== "groups") {
      if (!requestList().length) {
        renderEmptyPreview("No model requests yet.");
        return;
      }
      const requestKey = effectiveRequestKey();
      if (!requestKey) {
        renderEmptyPreview("No model requests yet.");
        return;
      }
      const item = itemByKey(activeRequestItemKey(requestKey));
      if (!item) {
        const request = requestByKey(requestKey);
        if (requestKey === "pending") {
          renderEmptyPreview("The pending request has no items yet.");
        } else if (request && Number(request.delta) < 0) {
          renderEmptyPreview(
            "This request reduced the context by " +
              fmtTokens(Math.abs(Number(request.delta) || 0)) +
              " tokens. No items were added."
          );
        } else {
          renderEmptyPreview("Item breakdown unavailable for this request.");
        }
        return;
      }
      const pkey = itemCacheKey(item);
      if (state.previewKey === pkey && state.previewName === item.name) return;
      const request = requestByKey(requestKey);
      const pending = currentPending();
      const group = groupById(item.groupId);
      const color = Logic.itemColor(item, group ? group.color : request ? request.color : "#9aa3b2");
      const itemLabel = Logic.itemKindLabel(item.kind, group ? group.label : "Context");
      const tokens = Number(item.eventTokens) || 0;
      const total =
        requestKey === "pending"
          ? Number(pending && pending.tokens) || 0
          : Math.max(0, Number(request && request.added) || 0);
      const share = total > 0 ? (tokens / total) * 100 : 0;
      renderItemPreview({
        pkey,
        item,
        color,
        groupLabel: itemLabel,
        tokens,
        shareText:
          fmtPct(share) +
          (requestKey === "pending"
            ? " est. share of the pending estimate"
            : " est. share of this request's addition"),
      });
      return;
    }

    const group = groupById(activeGroupId());
    const item = itemByKey(activeGroupItemKey());
    if (!group || !item) {
      renderEmptyPreview(group ? "No items in this layer." : "No context groups yet.");
      return;
    }
    const pkey = itemCacheKey(item);
    if (state.previewKey === pkey && state.previewName === item.name) return;
    const measured = Number(state.snapshot.window && state.snapshot.window.measured) || 0;
    const share =
      measured > 0 ? ((Number(item.tokens) || 0) / measured) * 100 : 0;
    renderItemPreview({
      pkey,
      item,
      color: Logic.itemColor(item, group.color),
      groupLabel: Logic.itemKindLabel(item.kind, group.label),
      tokens: item.tokens,
      shareText: fmtPct(share) + " est. share of used context",
    });
  }

  function renderInspector() {
    const crumb = byId("inspector-crumb");
    const list = byId("inspector-list");
    clear(crumb);
    clear(list);

    if (!state.snapshot) {
      renderEmptyPreview(
        state.sessionId ? "Loading context…" : "No OpenCode sessions found."
      );
      return;
    }

    if (state.mode !== "groups") {
      renderTimelineInspector();
      renderPreview();
      return;
    }

    renderGroupsInspector();
    renderPreview();
  }

  function renderSubagents() {
    const box = byId("subagents");
    const summary = byId("subagent-summary");
    const list = byId("subagent-list");
    if (!box || !summary || !list) return;
    clear(list);
    const subs = state.snapshot && state.snapshot.subagents;
    if (!subs || !(Number(subs.count) > 0)) {
      box.hidden = true;
      summary.textContent = "";
      return;
    }
    box.hidden = false;
    const t = subs.tokens || {};
    const fresh = (Number(t.input) || 0) + (Number(t.output) || 0) + (Number(t.reasoning) || 0);
    const parts = [
      Number(subs.count) + (Number(subs.count) === 1 ? " session" : " sessions"),
      fmtTokens(fresh) + " tokens (" + fmtTokens(t.input) + " in / " + fmtTokens(t.output) + " out / " + fmtTokens(t.reasoning) + " reasoning)",
      fmtTokens(t.cacheRead) + " cache read",
    ];
    if (Number(subs.cost) > 0) parts.push("$" + Number(subs.cost).toFixed(2));
    const agents = (subs.byAgent || []).map((slot) => (slot.agent || "agent") + " \u00d7" + Number(slot.count || 0));
    if (agents.length) parts.push("agents: " + agents.join(", "));
    summary.textContent = parts.join(" \u00b7 ");
    for (const item of subs.items || []) {
      const row = el("button", "subagent-row");
      row.type = "button";
      row.append(el("span", "subagent-agent", item.agent || "agent"));
      row.append(el("span", "subagent-title", item.title || "(untitled)"));
      const tk = item.tokens || {};
      row.append(el("span", "subagent-tokens num", fmtTokens(tk.total) + " tokens"));
      if (Number(item.depth) > 1) row.append(el("span", "subagent-depth", "depth " + item.depth));
      if (item.id) {
        row.title = item.id + " - open this subagent session";
        row.addEventListener("click", () => selectSession(item.id));
      }
      list.append(row);
    }
  }

  function renderParentLink() {
    const btn = byId("back-to-parent");
    if (!btn) return;
    const session = currentSession();
    const snapshotSession = state.snapshot && state.snapshot.session ? state.snapshot.session : null;
    const parent =
      (session && session.parentID) || (snapshotSession && snapshotSession.parentID) || "";
    if (!parent) {
      btn.hidden = true;
      btn.dataset.parent = "";
      btn.textContent = "";
      btn.title = "";
      return;
    }
    const parentSession = state.sessions.find((item) => item.id === parent);
    btn.hidden = false;
    btn.dataset.parent = parent;
    btn.textContent =
      parentSession && parentSession.title && parentSession.title !== "(untitled)"
        ? "Back to: " + parentSession.title
        : "Back to parent context";
    btn.title = parent + " - parent context";
  }

  function openProblem(problem) {
    if (!problem || !state.snapshot || !problem.itemKey) return;
    state.problemKey = problem.itemKey;
    state.notice = null;
    state.previewKey = null;
    state.previewName = null;
    const requestKey = problem.requestKey;
    const requestOk =
      !!requestKey &&
      (requestKey === "pending" ? pendingAvailable() : !!requestByKey(requestKey));
    if (requestOk) {
      state.mode = "timeline";
      state.pinnedRequestKey = requestKey;
      state.requestItemKey = problem.itemKey;
    } else {
      state.mode = "groups";
      state.groupId = problem.groupId;
      state.groupItemKey = problem.itemKey;
    }
    reconcileSelection();
    renderAll();
    const inspector = document.querySelector(".inspector");
    if (inspector && typeof inspector.scrollIntoView === "function") {
      inspector.scrollIntoView({ block: "start" });
    }
  }

  function renderProblems() {
    const section = byId("problems");
    const summary = byId("problems-summary");
    const filters = byId("problems-filters");
    const list = byId("problems-list");
    const toggle = byId("problems-toggle");
    if (!section || !summary || !filters || !list) return;
    clear(list);
    clear(summary);
    clear(filters);
    const problems =
      state.snapshot && Array.isArray(state.snapshot.problems)
        ? state.snapshot.problems
        : [];
    if (!problems.length) {
      section.hidden = true;
      if (toggle) {
        toggle.hidden = true;
        toggle.classList.remove("on");
        toggle.setAttribute("aria-pressed", "false");
        toggle.textContent = "Problems";
      }
      return;
    }
    if (toggle) {
      toggle.hidden = false;
      toggle.textContent = "Problems (" + problems.length + ")";
      toggle.classList.toggle("on", state.showProblems);
      toggle.setAttribute("aria-pressed", state.showProblems ? "true" : "false");
      toggle.title = state.showProblems ? "Hide problems panel" : "Show problems panel";
    }
    section.hidden = !state.showProblems;
    if (!state.showProblems) return;
    const failed = problems.filter((problem) => problem.failed).length;
    const truncated = problems.filter((problem) => problem.truncated).length;
    const tokens = problems.reduce((sum, problem) => sum + (Number(problem.tokens) || 0), 0);
    const bytes = problems.reduce((sum, problem) => sum + (Number(problem.bytes) || 0), 0);
    summary.textContent =
      problems.length +
      (problems.length === 1 ? " problem" : " problems") +
      " · " +
      failed +
      " failed · " +
      truncated +
      " truncated · " +
      fmtTokens(tokens) +
      " tokens · " +
      Logic.formatBytes(bytes);
    const truncations = problems.filter((problem) => problem.truncated);
    const failures = problems.filter((problem) => problem.failed);
    const filterDefs = [
      ["truncations", "Truncations", truncations.length],
      ["failed", "Failed", failures.length],
      ["all", "Clear filters", null],
      ["off", "\u2715", null],
    ];
    for (const [key, label, count] of filterDefs) {
      const button = el(
        "button",
        "problem-filter",
        count === null ? label : label + " (" + count + ")"
      );
      if (key === "all") button.classList.add("problem-filter-clear");
      if (key === "off") {
        button.classList.add("problem-filter-off");
        button.setAttribute("aria-label", "Turn Problems panel off");
        button.title = "Turn Problems panel off";
      }
      button.type = "button";
      button.dataset.problemFilter = key;
      const on = key === "off" ? !state.showProblems : key === state.problemFilter;
      button.classList.toggle("on", on);
      button.setAttribute("aria-pressed", on ? "true" : "false");
      button.addEventListener("click", () => {
        if (key === "off") {
          state.showProblems = false;
        } else {
          state.problemFilter = key;
          state.showProblems = true;
        }
        renderProblems();
      });
      filters.append(button);
    }
    const rows =
      state.problemFilter === "failed"
        ? failures
        : state.problemFilter === "all"
          ? problems
          : truncations;
    if (rows.length && !rows.some((row) => row.itemKey === state.problemKey)) {
      state.problemKey = rows[0].itemKey;
    }
    if (!rows.length) {
      list.append(el("div", "problems-empty", "No matching tool calls."));
      return;
    }
    for (const problem of rows) {
      const row = el("button", "problem-row");
      row.type = "button";
      row.dataset.itemKey = problem.itemKey;
      const selected = problem.itemKey === state.problemKey;
      row.classList.toggle("selected", selected);
      row.setAttribute("aria-pressed", selected ? "true" : "false");
      const top = el("div", "problem-row-top");
      const tags = el("span", "problem-tags");
      if (problem.failed) tags.append(el("span", "problem-tag failed", "failed"));
      if (problem.truncated) tags.append(el("span", "problem-tag truncated", "truncated"));
      top.append(tags);
      top.append(el("span", "problem-tool", problem.tool || "tool"));
      top.append(el("span", "problem-name", problem.name || "(untitled)"));
      top.append(
        el(
          "span",
          "problem-size num",
          fmtTokens(problem.tokens) + " tokens · " + Logic.formatBytes(problem.bytes)
        )
      );
      row.append(top);
      const request = requestByKey(problem.requestKey);
      const where =
        problem.requestKey === "pending"
          ? "pending"
          : request
            ? "request seq " + request.seq
            : "";
      const reasons = Array.isArray(problem.reasons) ? problem.reasons.join(" · ") : "";
      row.append(el("div", "problem-row-sub", [reasons, where].filter(Boolean).join("  ·  ")));
      row.addEventListener("click", () => openProblem(problem));
      list.append(row);
    }
  }

  function renderAll() {
    renderLiveStatus();
    renderNotice();
    renderWindow();
    renderUsedLine();
    renderProblems();
    renderSubagents();
    renderParentLink();
    renderInspector();
  }

  /* ---------------- selection and reconciliation ---------------- */

  function reconcileSelection() {
    if (!state.snapshot) return;

    if (state.mode !== "groups") {
      const requests = requestList();
      const pendingOk = pendingAvailable();
      const pin = state.pinnedRequestKey;
      const validPin =
        !!pin &&
        (pin === "pending"
          ? pendingOk
          : requests.some((request) => request.key === pin));
      if (pin && !validPin) {
        state.pinnedRequestKey = null;
        state.requestItemKey = null;
        state.previewKey = null;
        state.previewName = null;
        state.notice =
          "That request is no longer in the active epoch; showing the latest request.";
      }
      const key = effectiveRequestKey();
      const keys = requestKeysFor(key);
      if (!keys.includes(state.requestItemKey)) {
        state.requestItemKey = keys.length ? keys[0] : null;
        state.previewKey = null;
        state.previewName = null;
      }
      return;
    }

    const groups = snapshotGroups();
    if (!groups.some((group) => group.id === state.groupId)) {
      state.groupId = groups.length ? groups[0].id : null;
      state.groupItemKey = null;
      state.groupShown = PAGE_ROWS;
      state.previewKey = null;
      state.previewName = null;
    }
    const keys = state.groupId ? groupKeys(state.groupId) : [];
    if (!keys.includes(state.groupItemKey)) {
      state.groupItemKey = keys.length ? keys[0] : null;
      state.previewKey = null;
      state.previewName = null;
    }
  }

  function selectRequest(key) {
    if (!state.snapshot || !key) return;
    if (key !== "pending" && !requestByKey(key)) return;
    state.pinnedRequestKey = key;
    state.requestItemKey = null;
    state.notice = null;
    state.previewKey = null;
    state.previewName = null;
    reconcileSelection();
    renderAll();
  }

  function jumpToLatest() {
    if (!state.snapshot) return;
    state.pinnedRequestKey = null;
    state.requestItemKey = null;
    state.notice = null;
    state.previewKey = null;
    state.previewName = null;
    reconcileSelection();
    renderAll();
  }

  function selectGroup(groupId) {
    if (!state.snapshot) return;
    state.groupId = groupId;
    state.groupItemKey = null;
    state.groupShown = PAGE_ROWS;
    state.previewKey = null;
    state.previewName = null;
    state.notice = null;
    reconcileSelection();
    renderAll();
  }

  function selectItem(key) {
    if (!key) return;
    if (state.mode === "groups") {
      state.groupItemKey = key;
    } else {
      state.requestItemKey = key;
    }
    state.previewKey = null;
    state.previewName = null;
    state.notice = null;
    renderAll();
  }

  function setMode(mode) {
    if (mode !== "groups" && mode !== "timeline") return;
    if (state.mode === mode) return;
    state.mode = mode;
    state.notice = null;
    state.previewKey = null;
    state.previewName = null;
    reconcileSelection();
    renderAll();
  }

  function renderNoSessions(message) {
    state.sessionId = null;
    state.snapshot = null;
    state.lastUpdated = null;
    byId("session-title").textContent = "Context Lens";
    byId("window-model").textContent = "";
    byId("window-headline").textContent = "—";
    byId("window-bar-note").textContent = "";
    clear(byId("window-bar"));
    clear(byId("window-legend"));
    clear(byId("used-bar"));
    clear(byId("group-tiles"));
    clear(byId("pending-strip"));
    byId("pending-strip").hidden = true;
    byId("group-tiles").hidden = true;
    byId("request-select").hidden = true;
    byId("jump-latest").hidden = true;
    byId("request-summary").hidden = true;
    byId("context-notice").hidden = true;
    byId("mode-note").textContent = "";
    clear(byId("inspector-crumb"));
    byId("problems").hidden = true;
    clear(byId("problems-list"));
    byId("problems-toggle").hidden = true;
    emptyList(message);
    renderEmptyPreview(message);
    renderLiveStatus();
  }

  /* ---------------- bootstrap and events ---------------- */

  async function bootstrap() {
    const loaded = await loadSessions();
    if (!loaded) {
      renderNoSessions("Could not load OpenCode sessions.");
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const fromUrl = params.get("session");
    let chosen = null;
    if (fromUrl && SESSION_RE.test(fromUrl)) chosen = fromUrl;
    else if (state.defaultSession && SESSION_RE.test(state.defaultSession)) {
      chosen = state.defaultSession;
    } else if (state.sessions.length) chosen = state.sessions[0].id;

    if (!chosen) {
      renderNoSessions("No OpenCode sessions found.");
      startPolling();
      return;
    }
    await selectSession(chosen, { push: false });
    startPolling();
  }

  async function retry() {
    if (state.sessionsFailed || !state.sessionId) {
      await bootstrap();
    } else {
      await refreshSnapshot(true);
    }
  }

  function timelineNavKeys() {
    const keys = requestList().map((request) => request.key);
    if (pendingAvailable()) keys.push("pending");
    return keys;
  }

  function isEditableTarget(target) {
    if (!target || typeof target.closest !== "function") return false;
    if (target.closest("input, textarea, select, option")) return true;
    return Boolean(target.isContentEditable);
  }

  function handleTimelineKeydown(event) {
    if (state.mode !== "timeline" || !state.snapshot) return;
    if (event.defaultPrevented || event.ctrlKey || event.altKey || event.metaKey) {
      return;
    }
    const dialog = byId("content-dialog");
    if (dialog && dialog.open) return;
    if (isEditableTarget(event.target)) return;
    const direction = Logic.navDirection(event.key, event.code);
    if (!direction) return;
    const keys = timelineNavKeys();
    if (!keys.length) return;
    event.preventDefault();
    const current = effectiveRequestKey();
    const nextKey = Logic.adjacentKey(keys, current, direction);
    if (!nextKey || nextKey === current) return;
    selectRequest(nextKey);
    ensureTimelineSelectionVisible();
    const track = byId("timeline-track");
    const selected = track ? track.querySelector(".selected") : null;
    if (selected && typeof selected.focus === "function") {
      try {
        selected.focus({ preventScroll: true });
      } catch (error) {
        selected.focus();
      }
    }
  }

  function onTimelineWheel(event) {
    if (state.mode !== "timeline") return;
    const viewport = byId("used-bar");
    const track = byId("timeline-track");
    if (!viewport || !track) return;
    if (event.ctrlKey || event.metaKey) {
      event.preventDefault();
      const next = Logic.wheelZoom(state.timelineZoom, event.deltaY);
      if (next !== state.timelineZoom) {
        zoomTimeline(next, {
          mode: "anchor",
          anchorX: event.clientX - viewport.getBoundingClientRect().left,
        });
      }
    } else if (event.shiftKey) {
      event.preventDefault();
      viewport.scrollLeft += Logic.panPixels(
        event.deltaY,
        event.deltaX,
        event.deltaMode,
        viewport.clientWidth
      );
    }
  }

  function onTimelinePointerDown(event) {
    if (state.mode !== "timeline" || event.button !== 0) return;
    const viewport = byId("used-bar");
    if (!viewport || !byId("timeline-track")) return;
    state.suppressTimelineClick = false;
    state.timelineDrag = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startScroll: viewport.scrollLeft,
      moved: false,
    };
  }

  function onTimelinePointerMove(event) {
    const drag = state.timelineDrag;
    if (!drag || drag.pointerId !== event.pointerId || state.mode !== "timeline") {
      return;
    }
    const viewport = byId("used-bar");
    if (!viewport) return;
    const dx = event.clientX - drag.startX;
    if (!drag.moved) {
      if (Math.abs(dx) <= 4) return;
      drag.moved = true;
      viewport.classList.add("dragging");
      try {
        viewport.setPointerCapture(event.pointerId);
      } catch (error) {
        /* pointer capture is an enhancement */
      }
    }
    event.preventDefault();
    viewport.scrollLeft = drag.startScroll - dx;
  }

  function onTimelinePointerEnd(event) {
    const drag = state.timelineDrag;
    if (!drag || drag.pointerId !== event.pointerId) return;
    const viewport = byId("used-bar");
    state.timelineDrag = null;
    if (viewport) {
      viewport.classList.remove("dragging");
      try {
        if (viewport.hasPointerCapture(event.pointerId)) {
          viewport.releasePointerCapture(event.pointerId);
        }
      } catch (error) {
        /* already released */
      }
    }
    if (drag.moved) {
      state.suppressTimelineClick = true;
      window.setTimeout(() => {
        state.suppressTimelineClick = false;
      }, 0);
    }
  }

  function wireEvents() {
    byId("session-select").addEventListener("change", (event) => {
      if (event.target.value) selectSession(event.target.value, { push: true });
    });
    byId("refresh-button").addEventListener("click", () => refreshSnapshot(true));
    byId("problems-toggle").addEventListener("click", () => {
      state.showProblems = !state.showProblems;
      renderProblems();
    });
    byId("retry-button").addEventListener("click", () => retry());
    byId("back-to-parent").addEventListener("click", (event) => {
      const parent = event.currentTarget.dataset.parent;
      if (parent) selectSession(parent, { push: true });
    });
    byId("mode-switch").addEventListener("click", (event) => {
      const button = event.target.closest("[data-mode]");
      if (button) setMode(button.dataset.mode);
    });
    byId("group-tiles").addEventListener("click", (event) => {
      const target = event.target.closest("[data-group]");
      if (target) selectGroup(target.dataset.group);
    });
    const usedBar = byId("used-bar");
    usedBar.addEventListener("click", (event) => {
      if (state.suppressTimelineClick) {
        state.suppressTimelineClick = false;
        return;
      }
      const groupTarget = event.target.closest("[data-group]");
      if (groupTarget) {
        selectGroup(groupTarget.dataset.group);
        return;
      }
      const requestTarget = event.target.closest("[data-request]");
      if (requestTarget) selectRequest(requestTarget.dataset.request);
    });
    usedBar.addEventListener("wheel", onTimelineWheel, { passive: false });
    usedBar.addEventListener("pointerdown", onTimelinePointerDown);
    usedBar.addEventListener("pointermove", onTimelinePointerMove);
    usedBar.addEventListener("pointerup", onTimelinePointerEnd);
    usedBar.addEventListener("pointercancel", onTimelinePointerEnd);
    document.addEventListener("keydown", handleTimelineKeydown);
    byId("timeline-zoom-out").addEventListener("click", () => {
      zoomTimeline(Logic.nextZoom(state.timelineZoom, 1 / 1.5), {
        mode: "selected",
      });
    });
    byId("timeline-zoom-in").addEventListener("click", () => {
      zoomTimeline(Logic.nextZoom(state.timelineZoom, 1.5), { mode: "selected" });
    });
    byId("timeline-zoom-fit").addEventListener("click", () => {
      zoomTimeline(1, { mode: "fit" });
    });
    byId("pending-strip").addEventListener("click", () => selectRequest("pending"));
    byId("request-select").addEventListener("change", (event) => {
      if (event.target.value) selectRequest(event.target.value);
    });
    byId("jump-latest").addEventListener("click", () => jumpToLatest());
    byId("inspector-list").addEventListener("click", (event) => {
      const more = event.target.closest('[data-action="show-more"]');
      if (more) {
        state.groupShown = Math.max(PAGE_ROWS, state.groupShown || PAGE_ROWS) + PAGE_ROWS;
        renderInspector();
        return;
      }
      const row = event.target.closest(".insp-row[data-key]");
      if (row) selectItem(row.dataset.key);
    });
    byId("inspector-preview").addEventListener("click", (event) => {
      const open = event.target.closest('[data-action="open-content"]');
      if (open) openContentDialog();
    });
    byId("content-dialog-close").addEventListener("click", () => {
      const dialog = byId("content-dialog");
      if (dialog.open) dialog.close();
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && state.sessionId && !state.refreshing) {
        refreshSnapshot(false);
      }
    });
  }

  wireEvents();
  bootstrap();
})();
