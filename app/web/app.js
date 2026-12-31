/**
 * Arvolt app layer — runs after frontend/js/land.js, only inside the native app.
 *
 * Turns the map view into a phone layout (full-screen map, search on top,
 * panel as a draggable sheet) and connects it to the native side (location,
 * share sheet, haptics).  All analysis logic stays in land.js; the names used
 * from there are checked by backend/tests/test_app_layer.py.
 */
(() => {
  const style = document.createElement("style");
  style.textContent = window.ARVOLT_APP_CSS || "";
  document.head.append(style);
  document.querySelector('meta[name="viewport"]').content =
    "width=device-width, initial-scale=1, maximum-scale=1, viewport-fit=cover";

  /** Message to the native side; resolves with its answer. */
  const native = async (type, data = {}) =>
    window.webkit?.messageHandlers?.arvolt?.postMessage({ type, ...data });

  // ── Layout: search and errors on top, panel into the sheet ───────
  const panel = $("panel");
  const top = document.createElement("div");
  top.className = "app-top";
  top.innerHTML = `<div class="app-top-row"><button type="button" class="app-home" aria-label="Startseite"><img src="img/logo.svg" alt=""></button></div>`;
  top.firstChild.append($("search-form"));
  top.append(errorBanner);
  top.querySelector(".app-home").addEventListener("click", () => $("back-btn").click());
  errorBanner.addEventListener("click", hideError);

  const sheet = document.createElement("div");
  sheet.className = "app-sheet";
  sheet.innerHTML = `<button type="button" class="app-sheet-head"><strong></strong><span></span></button>`;
  const head = sheet.firstChild;
  sheet.append(panel);
  app.append(sheet, top);

  const toMap = document.createElement("button");
  toMap.type = "button";
  toMap.className = "app-to-map";
  toMap.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 4-6 2.5V20l6-2.5 6 2.5 6-2.5V4l-6 2.5zM9 4v13.5M15 6.5V20"/></svg>Zur Karte`;
  toMap.addEventListener("click", () => enterApp());
  document.body.append(toMap);

  // ── Sheet: three heights, moved by dragging or tapping its head ──
  const wide = window.matchMedia("(min-width: 761px)");
  let detent = "half";
  const visible = {
    peek: () => head.offsetHeight + (parseFloat(getComputedStyle(panel).paddingBottom) - 16) + 6,
    half: () => Math.round(window.innerHeight * 0.5),
    full: () => sheet.offsetHeight,
  };

  function place(px) {
    sheet.style.setProperty("--sheet-y", `calc(100% - ${px}px)`);
  }

  function setDetent(name) {
    if (detent === "full" && name !== "full") panel.scrollTop = 0;
    detent = name;
    sheet.dataset.detent = name;
    head.setAttribute("aria-label", name === "peek" ? "Details anzeigen" : "Karte anzeigen");
    place(visible[name]());
    // At full height the map is covered anyway; its controls keep their place
    const covers = wide.matches ? 0 : visible[name === "full" ? "half" : name]();
    document.documentElement.style.setProperty("--sheet-visible", `${covers}px`);
  }

  function raise(name = "half") {                    // never lowers the sheet
    const order = ["peek", "half", "full"];
    if (order.indexOf(name) > order.indexOf(detent)) setDetent(name);
  }

  head.addEventListener("click", () => setDetent(detent === "peek" ? "half" : "peek"));
  window.addEventListener("resize", () => { if (!app.hidden) setDetent(detent); });

  let drag = null;
  sheet.addEventListener("touchstart", (e) => {
    if (wide.matches || e.touches.length > 1 || e.target.closest('input[type="range"]')) { drag = null; return; }
    const y = e.touches[0].clientY;
    drag = { y0: y, y, t: e.timeStamp, v: 0, from: visible[detent](), active: false, onHead: head.contains(e.target) };
  }, { passive: true });

  sheet.addEventListener("touchmove", (e) => {
    if (!drag) return;
    const y = e.touches[0].clientY;
    const dy = y - drag.y0;
    if (!drag.active) {
      if (Math.abs(dy) < 6) return;
      if (detent === "full" && !drag.onHead && (dy < 0 || panel.scrollTop > 0)) { drag = null; return; }
      drag.active = true;
      sheet.classList.add("is-dragging");
    }
    if (e.cancelable) e.preventDefault();
    drag.v = (y - drag.y) / Math.max(1, e.timeStamp - drag.t);      // px per ms, down is positive
    drag.y = y;
    drag.t = e.timeStamp;
    place(Math.min(visible.full(), Math.max(visible.peek(), drag.from - dy)));
  }, { passive: false });

  function endDrag() {
    if (!drag?.active) { drag = null; return; }
    const at = drag.from - (drag.y - drag.y0) - drag.v * 180;         // where the swipe is heading
    drag = null;
    sheet.classList.remove("is-dragging");
    setDetent(["peek", "half", "full"].reduce((a, b) =>
      Math.abs(visible[b]() - at) < Math.abs(visible[a]() - at) ? b : a));
  }
  sheet.addEventListener("touchend", endDrag);
  sheet.addEventListener("touchcancel", endDrag);

  // Forms and the storage box need the whole sheet
  sheet.addEventListener("focusin", (e) => { if (e.target.matches("input:not([type=range]), select")) raise("full"); });
  sheet.addEventListener("click", (e) => { if (e.target.closest(".report-toggle, .storage-badge")) raise("full"); }, true);

  // ── Sheet head: the result at a glance, even when lowered ────────
  const text = (root, sel) => root.querySelector(sel)?.textContent.replace(/\s+/g, " ").trim() || "";
  function updateHead() {
    let title = "Flächencheck", sub = "Adresse suchen oder Karte antippen";
    if (!parcelCard.classList.contains("hidden")) {
      title = text(parcelCard, "h2") || text(parcelCard, ".panel-loading");
      const range = [...parcelCard.querySelectorAll(".lease-value [data-count]")].map((el) => fmt(el.dataset.count));
      sub = [text(parcelCard, ".parcel-header .suitability-badge:not(.storage-badge)"),
             range.length === 2 ? `${range[0]}–${range[1]} €/ha im Jahr` : ""].filter(Boolean).join(" · ");
    } else if (!resultsCard.classList.contains("hidden")) {
      const n = parcelsLayer?.getLayers().length || 0;
      title = n ? `${fmt(n)} geeignete Flächen` : "Keine geeigneten Flächen";
      sub = n ? "Fläche oder Flurstück antippen" : "Größeren Umkreis versuchen";
    }
    head.children[0].textContent = title;
    head.children[1].textContent = sub;
  }

  const shown = (el) => !el.classList.contains("hidden");
  function watch(el, onShow) {
    let was = shown(el);
    new MutationObserver(() => {
      const now = shown(el);
      if (now && !was) onShow?.();
      was = now;
      updateHead();
    }).observe(el, { attributes: true, attributeFilter: ["class"], childList: true });
  }
  watch(parcelCard, () => raise("half"));
  watch(leadCard, () => raise("full"));
  watch(resultsCard);

  // ── Hooks into land.js ───────────────────────────────────────────
  /** Part of the map not covered by search field and sheet. */
  function freeArea() {
    const size = map.getSize();
    const topY = top.getBoundingClientRect().bottom + 10;
    if (wide.matches) return { left: 424, top: 20, right: size.x - 70, bottom: size.y - 30 };
    return { left: 10, top: topY, right: size.x - 10, bottom: size.y - visible[detent === "full" ? "half" : detent]() - 10 };
  }

  const baseEnsureMap = ensureMap;
  ensureMap = function () {
    if (map) return;
    baseEnsureMap();

    const fitBounds = map.fitBounds.bind(map);
    map.fitBounds = (bounds, options = {}) => {
      const a = freeArea(), size = map.getSize();
      return fitBounds(bounds, {
        ...options, padding: undefined,
        paddingTopLeft: [a.left + 6, a.top + 6],
        paddingBottomRight: [size.x - a.right + 6, size.y - a.bottom + 6],
      });
    };

    // Fingers have no hover: a tooltip opened by a tap closes by itself
    map.on("tooltipopen", ({ tooltip }) => {
      clearTimeout(tooltip._appTimer);
      tooltip._appTimer = setTimeout(() => map.closeTooltip(tooltip), 2500);
    });

    setDetent(detent);
    map.fitBounds([[47.2, 5.8], [55.1, 15.1]], { animate: false });     // Germany, above the sheet

    const legend = document.querySelector(".map-legend");
    legend.setAttribute("role", "button");
    legend.addEventListener("click", (e) => { e.stopPropagation(); legend.classList.toggle("is-open"); });
    const credit = map.attributionControl.getContainer();
    credit.addEventListener("click", (e) => { if (!e.target.closest("a")) credit.classList.toggle("is-open"); });
    L.DomEvent.disableClickPropagation(credit);

    const locate = L.control({ position: "topright" });
    locate.onAdd = () => {
      const div = L.DomUtil.create("div", "leaflet-bar app-locate");
      div.innerHTML = `<a href="#" role="button" aria-label="Mein Standort"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.5 3.5 3.5 10.6l7.2 2.7 2.7 7.2z"/></svg></a>`;
      L.DomEvent.disableClickPropagation(div);
      div.firstChild.addEventListener("click", (e) => { e.preventDefault(); goToLocation(div); });
      return div;
    };
    locate.addTo(map);
  };

  async function goToLocation(button) {
    if (button.classList.contains("is-busy")) return;
    button.classList.add("is-busy");
    hideError();
    try {
      const pos = await native("locate");
      if (pos?.lat != null) {
        pickAddress(pos.lat, pos.lng, `Standort ${fmt(pos.lat, 5)} / ${fmt(pos.lng, 5)}`);
      } else {
        showError(pos?.error === "denied"
          ? "Arvolt darf Ihren Standort nicht verwenden. Sie können das in den iOS-Einstellungen unter „Arvolt“ ändern."
          : "Ihr Standort konnte nicht bestimmt werden.");
      }
    } finally {
      button.classList.remove("is-busy");
    }
  }

  // An address was chosen: show the map
  const basePickAddress = pickAddress;
  pickAddress = function (...args) {
    document.activeElement?.blur();
    enterApp();
    setDetent("peek");
    basePickAddress(...args);
  };
  // land.js handed the original to its two search fields; both end in setCentre
  const baseSetCentre = setCentre;
  setCentre = function (lat, lng, options) {
    if (!areaTools.open) { document.activeElement?.blur(); setDetent("peek"); }
    baseSetCentre(lat, lng, options);
    if (!areaTools.open) map.once("moveend", () => reveal(L.latLngBounds([[lat, lng]])));
  };

  const baseRenderResults = renderResults;
  renderResults = function (data, options = {}) {
    if (!options.background || areaTools.open) setDetent("half");
    baseRenderResults(data, options);
  };

  const baseToggle = toggleFlurstueck;
  toggleFlurstueck = function (fsk, latlng) {
    native("haptic");
    baseToggle(fsk, latlng);
    flstLayer?.resetStyle();                         // no hover outline left behind
  };

  // Keep the assessed plots visible above the sheet
  const baseRenderSelection = renderFlstSelection;
  renderFlstSelection = function (data) {
    baseRenderSelection(data);
    reveal(flstSelected.getBounds());
  };
  const baseSelectParcel = selectParcel;
  selectParcel = function (feature, layer, latlng) {
    native("haptic");
    baseSelectParcel(feature, layer, latlng);
    if (latlng) reveal(L.latLngBounds(latlng, latlng));
  };

  function reveal(bounds) {
    const a = freeArea();
    const p = map.latLngToContainerPoint(bounds.getCenter());
    if (p.x > a.left + 30 && p.x < a.right - 30 && p.y > a.top + 30 && p.y < a.bottom - 30) return;
    map.panBy([p.x - (a.left + a.right) / 2, p.y - (a.top + a.bottom) / 2]);
  }

  // The website's share button calls navigator.share, which web views lack here
  navigator.share = ({ text: message }) => native("share", { text: message, search: location.search });

  // ── Wording: people tap, they don't click ────────────────────────
  const WORDS = [["Klicken Sie", "Tippen Sie"], ["klicken Sie", "tippen Sie"], ["anklicken", "antippen"]];
  function touchWording(root) {
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const next = WORDS.reduce((s, [a, b]) => s.replaceAll(a, b), n.data);
      if (next !== n.data) n.data = next;
    }
  }
  touchWording(document.body);
  new MutationObserver(() => touchWording(app)).observe(app, { childList: true, subtree: true });

  // ── Tell the native side which view shows (status bar, bouncing) ──
  function reportView() {
    const inMap = document.body.classList.contains("mode-app");
    native("view", { lightStatusBar: inMap || !siteHeader.classList.contains("is-scrolled"), bounces: !inMap });
  }
  for (const el of [document.body, siteHeader]) {
    new MutationObserver(reportView).observe(el, { attributes: true, attributeFilter: ["class"] });
  }

  // ── Start in the map; the start page stays one tap (or "back") away ──
  enterApp();
  setDetent("half");
  updateHead();
  reportView();
  requestAnimationFrame(() => native("ready"));
})();
