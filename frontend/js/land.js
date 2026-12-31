/**
 * Arvolt — Flächencheck für Freiflächen-PV
 *
 * Two views on one page:
 *   Landing  — hero with address search, marketing sections
 *   App      — full-screen satellite map + side panel (body.mode-app)
 *
 * Flow: pick an address (suggestions) → app view, analysis runs
 * automatically → click a parcel → lease estimate + facts → request offers.
 *
 * No frameworks, no build step.
 */

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------
const API_BASE = "";
const GERMANY_CENTER = [51.16, 10.45];
const HOUSEHOLD_KWH = 3_500;            // average German household consumption
const APP_HASH = "#karte";
const FLST_MIN_ZOOM = 15;               // Flurstück outlines appear from this zoom on
const MAP_MIN_ZOOM = 5;
const AERIAL_MIN_ZOOM = 12;
const LABELS_VERSION = 4;               // bump when the label style changes (browsers cache it a day)             // states' orthophotos from here; zoomed out: Sentinel-2 mosaic

const RATING_LABEL = { high: "hoch", medium: "mittel", low: "gering" };

// Parcel colours — bright enough to stand out on the satellite image
const COLOR = { high: "#4ADE80", medium: "#FACC15", low: "#F87171" };

// ---------------------------------------------------------------------------
// DOM refs
// ---------------------------------------------------------------------------
const $ = (id) => document.getElementById(id);

const landing     = $("landing");
const app         = $("app");
const mapWrap     = document.querySelector(".map-wrap");

const form        = $("land-form");
const btnAnalyze  = $("analyze-btn");
const inputAddr   = $("address");
const inputLat    = $("lat");
const inputLng    = $("lng");
const radiusChips = [...document.querySelectorAll(".chip[data-km]")];
const areaTools   = $("area-tools");
const areaHint    = $("area-hint");
const resultsCard = $("results");
const errorBanner = $("error");
const parcelCard  = $("parcel-card");

const rHeading    = $("r-heading");
const rAreaHa     = $("r-area-ha");
const rPct        = $("r-pct");
const rParcels    = $("r-parcels");
const rScore      = $("r-score");
const rRating     = $("r-rating");
const factorsList = $("factors-list");
const areaCtaBtn  = $("area-cta-btn");

const leadCard       = $("lead-card");
const leadSection    = $("lead-section");
const leadContext    = $("lead-context");
const leadForm       = $("lead-form");
const leadSubmit     = $("lead-submit-btn");
const leadSuccess    = $("lead-success");
const leadSuccessMsg = $("lead-success-msg");

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
let radiusKm      = 5;
let lastAnalysis  = null;   // { lat, lng, address, yieldKwhPerKwp } of the last analysis
let selectedLayer = null;   // Leaflet layer of the selected parcel
let leadParcel    = null;   // feature the lead form refers to (null = whole area)
let leadCentre    = null;   // centre of the selected parcel, if any
let leadFlst      = null;   // assessed Flurstück the lead form refers to

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function fmt(n, decimals = 0) {
  return Number(n).toLocaleString("de-DE", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

/** 44000 → "44.000 €" ; 1250000 → "1,25 Mio. €" */
function euro(n) {
  if (n >= 1_000_000) return `${fmt(n / 1_000_000, 2)} Mio. €`;
  return `${fmt(n)} €`;
}

const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Text for a number element: data-format="euro" | data-dec, data-suffix. */
function formatCount(el, value) {
  const text = el.dataset.format === "euro" ? euro(value) : fmt(value, Number(el.dataset.dec || 0));
  return text + (el.dataset.suffix || "");
}

/** Tween an element's number from `from` to `to` (formatted via formatCount). */
function tweenNumber(el, from, to, duration = 900) {
  cancelAnimationFrame(el._tween);
  if (REDUCED_MOTION || from === to) {
    el.textContent = formatCount(el, to);
    return;
  }
  const t0 = performance.now();
  const step = (now) => {
    const t = Math.min(1, (now - t0) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    el.textContent = formatCount(el, from + (to - from) * eased);
    if (t < 1) el._tween = requestAnimationFrame(step);
  };
  el._tween = requestAnimationFrame(step);
}

/** Count every [data-count] element inside `root` up from zero. */
function animateCounts(root) {
  for (const el of root.querySelectorAll("[data-count]")) {
    const to = Number(el.dataset.count);
    const delay = Number(el.dataset.delay || 0);
    if (REDUCED_MOTION) continue;            // the markup already shows the final value
    el.textContent = formatCount(el, 0);
    setTimeout(() => tweenNumber(el, 0, to), delay);
  }
}

/** Range inputs paint their filled part via --fill (WebKit has no progress pseudo). */
function updateRangeFill(input) {
  const pct = ((input.value - input.min) / (input.max - input.min)) * 100;
  input.style.setProperty("--fill", `${pct}%`);
}

document.addEventListener("input", (e) => {
  if (e.target.matches?.('input[type="range"]')) updateRangeFill(e.target);
});
document.querySelectorAll('input[type="range"]').forEach(updateRangeFill);

function showError(msg) {
  errorBanner.textContent = msg;
  errorBanner.classList.remove("hidden");
}

function hideError() {
  errorBanner.classList.add("hidden");
}

function ratingOf(score) {
  if (score >= 0.70) return "high";
  if (score >= 0.40) return "medium";
  return "low";
}

/** CSS class for a factor score. */
function scoreClass(score) {
  if (score < 0) return "exclusion";
  if (score >= 0.75) return "high";
  if (score >= 0.50) return "medium";
  return "low";
}

/** Minimal HTML escape. */
function esc(s) {
  const d = document.createElement("div");
  d.textContent = s ?? "";
  return d.innerHTML;
}

/** 200 → "Süden" (8 compass directions). */
function compass(deg) {
  const names = ["Norden", "Nordosten", "Osten", "Südosten", "Süden", "Südwesten", "Westen", "Nordwesten"];
  return names[Math.round(((deg % 360) + 360) % 360 / 45) % 8];
}

// ---------------------------------------------------------------------------
// Views: landing ↔ app
// ---------------------------------------------------------------------------
function enterApp() {
  if (document.body.classList.contains("mode-app")) return;
  document.body.classList.replace("mode-landing", "mode-app");
  landing.hidden = true;
  app.hidden = false;
  if (location.hash !== APP_HASH) history.pushState(null, "", APP_HASH);
  window.scrollTo(0, 0);
  ensureMap();
  map.invalidateSize();       // the container was hidden until now
}

function enterLanding() {
  document.body.classList.replace("mode-app", "mode-landing");
  app.hidden = true;
  landing.hidden = false;
}

$("back-btn").addEventListener("click", () => {
  if (location.hash === APP_HASH) history.back();
  else enterLanding();
});

window.addEventListener("popstate", () => {
  if (location.hash === APP_HASH) enterApp();
  else enterLanding();
});

$("hero-map-link").addEventListener("click", (e) => {
  e.preventDefault();
  enterApp();
  inputAddr.focus();
});

// "Fläche prüfen" buttons in the nav and at the bottom → focus the hero search
for (const id of ["nav-cta", "bottom-cta", "calc-cta"]) {
  $(id).addEventListener("click", () => setTimeout(() => $("hero-address").focus(), 400));
}

// ---------------------------------------------------------------------------
// Map (created on first entry into the app view)
// ---------------------------------------------------------------------------
let map = null;
let centreMarker = null;
let searchCircle = null;
const radiusLine = L.layerGroup();
let parcelsLayer = null;
let corridorLayer = null;
let substationsLayer = null;

function ensureMap() {
  if (map) return;

  // Double-click zoom is disabled: its first click would move the search
  // centre and wipe the results.  Zoom with the wheel or +/− instead.
  map = L.map("map", { doubleClickZoom: false, zoomControl: false, minZoom: MAP_MIN_ZOOM })
    .setView(GERMANY_CENTER, 6);
  showAt(GERMANY_CENTER, 6, { animate: false });
  L.control.zoom({ position: "topright" }).addTo(map);
  L.control.scale({ position: "bottomright", imperial: false, maxWidth: 120 }).addTo(map);

  // Satellite mosaic (Sentinel-2 cloudless 2016, via our server): the
  // overview when zoomed out, and the background wherever the states'
  // orthophotos have no image (outside Germany, a state service down).
  L.tileLayer(`${API_BASE}/api/tiles/sentinel/{z}/{x}/{y}.jpg`, {
    maxZoom: 19,
    maxNativeZoom: 14,
    attribution: "Satellitenbild: Sentinel-2 cloudless 2016 by EOX IT Services GmbH " +
                 "(Contains modified Copernicus Sentinel data 2016), CC BY 4.0",
  }).addTo(map);

  // Aerial image when zoomed in: the states' open orthophotos (mostly
  // 20 cm), composited by our server
  L.tileLayer(`${API_BASE}/api/tiles/luftbild/{z}/{x}/{y}.webp`, {
    minZoom: AERIAL_MIN_ZOOM,
    maxZoom: 19,
    attribution: "Luftbild &copy; Vermessungsverwaltungen der Länder",
  }).addTo(map);

  addLabels();

  // A click on the map never clears the Flurstück selection.  With the
  // area analysis open it moves its centre; otherwise it zooms in towards
  // the Flurstück outlines.
  map.on("click", (e) => {
    if (areaTools.open) {
      cancelAnalysis();
      clearArea();
      inputAddr.value = "";   // the searched address no longer matches the centre
      setCentre(e.latlng.lat, e.latlng.lng, { fit: false });
      areaHint.textContent = "Mittelpunkt versetzt — klicken Sie auf „Flächen prüfen“.";
    } else if (map.getZoom() < FLST_MIN_ZOOM) {
      showAt(e.latlng, FLST_MIN_ZOOM + 1);
    }
  });

  addLegend();

  flstStatus = L.control({ position: "topleft" });
  flstStatus.onAdd = () => L.DomUtil.create("div", "map-status hidden");
  flstStatus.addTo(map);
  map.on("moveend", scheduleFlurstuecke);
  wireMapKeyboard();
}

/** Width of the map hidden under the floating side panel (0 on phones, where it sits below). */
function mapCover() {
  const panel = $("panel");
  if (getComputedStyle(panel).position !== "absolute") return 0;
  return 2 * panel.offsetLeft + panel.offsetWidth;   // same gap on both sides; ignores the entrance animation
}

/** setView, with `latlng` in the middle of the visible part of the map. */
function showAt(latlng, zoom, options) {
  const shifted = map.project(latlng, zoom).subtract([mapCover() / 2, 0]);
  map.setView(map.unproject(shifted, zoom), zoom, options);
}

/** fitBounds into the visible part of the map. */
function showBounds(bounds) {
  map.fitBounds(bounds, { paddingTopLeft: [mapCover() + 30, 30], paddingBottomRight: [30, 30] });
}

/** Middle of the visible part of the map. */
function visibleCentre() {
  const size = map.getSize();
  return map.containerPointToLatLng([(size.x + mapCover()) / 2, size.y / 2]);
}

/** Load a script/stylesheet once (MapLibre is large — only needed in the map view). */
function loadAsset(url) {
  return new Promise((resolve, reject) => {
    const el = url.endsWith(".css")
      ? Object.assign(document.createElement("link"), { rel: "stylesheet", href: url })
      : Object.assign(document.createElement("script"), { src: url });
    el.onload = resolve;
    el.onerror = reject;
    document.head.appendChild(el);
  });
}

/**
 * Street and place names over the aerial image, from the basemap.de vector
 * map (labels only, see backend/services/map_labels.py).  Drawn above the
 * parcels but never catches clicks.  Without WebGL the map simply has no labels.
 */
async function addLabels() {
  try {
    await loadAsset("vendor/maplibre/maplibre-gl.css");
    await loadAsset("vendor/maplibre/maplibre-gl.js");
    await loadAsset("vendor/maplibre/leaflet-maplibre-gl.js");
    const pane = map.createPane("labels");
    pane.style.zIndex = 450;
    pane.style.pointerEvents = "none";
    L.maplibreGL({
      style: `${API_BASE}/api/tiles/beschriftung.json?v=${LABELS_VERSION}`,
      pane: "labels",
      interactive: false,
      attribution: "Beschriftung &copy; basemap.de / BKG",
    }).addTo(map);
  } catch (err) {
    console.warn("Map labels unavailable", err);
  }
}

/** Set the analysis centre: updates inputs, marker and radius preview. */
function setCentre(lat, lng, { fit = true } = {}) {
  inputLat.value = lat.toFixed(5);
  inputLng.value = lng.toFixed(5);
  drawSearchArea(lat, lng);
  if (fit) showBounds(searchCircle.getBounds());
}

function drawSearchArea(lat, lng) {
  const radiusM = radiusKm * 1000;

  if (!searchCircle) {
    searchCircle = L.circle([lat, lng], {
      radius:      radiusM,
      color:       "#F4EEDF",
      fillColor:   "#F4EEDF",
      fillOpacity: 0.04,
      weight:      2,
      dashArray:   "6 6",
      interactive: false,
      className:   "search-circle",
    });
    syncAreaPreview();
    centreMarker = L.marker([lat, lng], {
      icon: L.divIcon({ className: "", html: '<div class="centre-pin"></div>', iconSize: [22, 22] }),
      keyboard: false,
    })
      .bindTooltip("Mittelpunkt", { direction: "top", offset: [0, -12] })
      .addTo(map);
  } else {
    searchCircle.setLatLng([lat, lng]).setRadius(radiusM);
    centreMarker.setLatLng([lat, lng]);
  }
  drawRadiusLine(lat, lng);
}

/** Line from the centre to the edge with the distance on it: the map zooms along, so size alone says little. */
function drawRadiusLine(lat, lng) {
  const edge = L.latLng(lat, lng).toBounds(radiusKm * 2000).getEast();
  radiusLine.clearLayers();
  L.polyline([[lat, lng], [lat, edge]], { color: "#FFFFFF", weight: 2, opacity: 0.9, interactive: false }).addTo(radiusLine);
  L.marker([lat, (lng + edge) / 2], {
    icon: L.divIcon({ className: "radius-label-icon", html: `<span>${fmt(radiusKm)} km</span>`, iconSize: [0, 0] }),
    keyboard: false,
    interactive: false,
  }).addTo(radiusLine);
}

/** The radius circle only shows while the area analysis is open. */
function syncAreaPreview() {
  if (!searchCircle) return;
  for (const layer of [searchCircle, radiusLine]) {
    if (areaTools.open) layer.addTo(map);
    else layer.remove();
  }
}

areaTools.addEventListener("toggle", () => {
  if (areaTools.open && map && isNaN(parseFloat(inputLat.value))) {
    const c = map.getCenter();               // no address yet: start from the map view
    setCentre(c.lat, c.lng, { fit: false });
  }
  syncAreaPreview();
});

/** Open the area analysis and run it (where no Flurstücke are available). */
let flstMissing = "";          // states around the search without Flurstück data

function openAreaTools() {
  areaTools.open = true;
  syncAreaPreview();
  if (parcelsLayer) showBounds(searchCircle.getBounds());
}

/** Remove everything from a previous search: area results and Flurstück selection. */
function clearResults() {
  clearArea();
  clearFlstSelection();
  parcelCard.classList.add("hidden");
  leadCard.classList.add("hidden");
}

/** Remove the area analysis (it no longer matches the centre). */
function clearArea() {
  if (map) {
    for (const layer of [parcelsLayer, corridorLayer, substationsLayer]) {
      if (layer) map.removeLayer(layer);
    }
  }
  parcelsLayer = corridorLayer = substationsLayer = null;
  if (selectedLayer) {                         // a block card belongs to the old analysis
    setSelectedLayer(null);
    parcelCard.classList.add("hidden");
    leadCard.classList.add("hidden");
  }
  resultsCard.classList.add("hidden");
}

function onManualCoords() {
  const lat = parseFloat(inputLat.value);
  const lng = parseFloat(inputLng.value);
  if (!isNaN(lat) && !isNaN(lng)) drawSearchArea(lat, lng);
}

inputLat.addEventListener("change", onManualCoords);
inputLng.addEventListener("change", onManualCoords);

// ── Radius chips ────────────────────────────────────────────────
function setRadius(km) {
  radiusKm = km;
  for (const c of radiusChips) c.setAttribute("aria-checked", String(Number(c.dataset.km) === km));
}

for (const chip of radiusChips) {
  chip.addEventListener("click", () => {
    const km = Number(chip.dataset.km);
    const changed = km !== radiusKm;
    setRadius(km);
    onManualCoords();
    if (!searchCircle) return;
    syncAreaPreview();
    showBounds(searchCircle.getBounds());
    if (changed || !parcelsLayer) radiusChanged();
  });
}

/** Areas of another radius would mislead: remove them, and check again — by itself up to 10 km. */
const AUTO_RADIUS_MAX_KM = 10;         // 25 and 50 km take up to a minute, so they wait for the button
let radiusTimer = null;

function radiusChanged() {
  cancelAnalysis();
  clearArea();
  areaFound = "";
  if (radiusKm <= AUTO_RADIUS_MAX_KM) {
    areaHint.textContent = `Flächen im Umkreis von ${fmt(radiusKm)} km werden geprüft …`;
    radiusTimer = setTimeout(() => runAnalysis(), 350);        // clicking through the choices starts only one
  } else {
    areaHint.textContent = `Klicken Sie auf „Flächen prüfen“ — bei ${fmt(radiusKm)} km dauert das bis zu einer Minute.`;
  }
}

// ---------------------------------------------------------------------------
// Address suggestions — one component, used by the hero and the panel
// ---------------------------------------------------------------------------
/**
 * Search-as-you-type for one input.  `onPick(lat, lng, label)` runs when
 * an address is chosen (from the list or via the Nominatim fallback).
 *
 * Ambiguous addresses are never guessed: "Lindenstraße 27" exists in
 * many towns, so Enter with several unhighlighted matches asks the user
 * to pick; Enter before the list arrived waits for it.
 */
function createAddressSearch({ input, list, formEl, button, onPick }) {
  let items = [];
  let itemsFor = null;      // query the current items belong to
  let active = -1;
  let timer = null;
  let controller = null;
  const idPrefix = `${list.id}-item`;

  function close() {
    list.classList.add("hidden");
    delete list.dataset.hint;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  }

  function render() {
    list.innerHTML = "";
    items.forEach((item, i) => {
      const li = document.createElement("li");
      li.id = `${idPrefix}-${i}`;
      li.className = "suggestion";
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", i === active ? "true" : "false");
      li.innerHTML =
        `<span class="suggestion-label">${esc(item.label)}</span>` +
        (item.detail ? `<span class="suggestion-detail">${esc(item.detail)}</span>` : "");
      // mousedown fires before the input loses focus (click would be too late)
      li.addEventListener("mousedown", (e) => {
        e.preventDefault();
        choose(i);
      });
      list.appendChild(li);
    });

    const open = items.length > 0;
    list.classList.toggle("hidden", !open);
    input.setAttribute("aria-expanded", String(open));
    if (active >= 0) input.setAttribute("aria-activedescendant", `${idPrefix}-${active}`);
    else input.removeAttribute("aria-activedescendant");
  }

  function choose(i) {
    const item = items[i];
    if (!item) return;
    const label = item.detail ? `${item.label}, ${item.detail}` : item.label;
    input.value = label;
    items = [];
    close();
    onPick(item.lat, item.lng, label);
  }

  async function fetchItems(q) {
    controller?.abort();
    controller = new AbortController();
    try {
      const res = await fetch(
        `${API_BASE}/api/geocode/suggest?q=${encodeURIComponent(q)}`,
        { signal: controller.signal },
      );
      if (!res.ok) return;
      const data = await res.json();
      if (input.value.trim() !== q) return;     // user kept typing
      items = data.suggestions;
      itemsFor = q;
      active = -1;
      render();
    } catch (err) {
      // Aborted or offline — Enter still works via the Nominatim fallback
    }
  }

  input.addEventListener("input", () => {
    clearTimeout(timer);
    delete list.dataset.hint;
    const q = input.value.trim();
    if (q.length < 3) {
      items = [];
      close();
      return;
    }
    timer = setTimeout(() => fetchItems(q), 250);
  });

  input.addEventListener("keydown", (e) => {
    if (list.classList.contains("hidden")) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      active = (active + step + items.length) % items.length;
      render();
      $(`${idPrefix}-${active}`)?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Escape") {
      close();
    }
  });

  input.addEventListener("blur", close);
  input.addEventListener("focus", () => {
    if (items.length) render();
  });

  formEl.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideError();

    const q = input.value.trim();
    if (q.length < 3) {
      input.focus();
      return;
    }

    if (itemsFor !== q) {
      clearTimeout(timer);
      button.disabled = true;
      await fetchItems(q);
      button.disabled = false;
    }

    if (!list.classList.contains("hidden") && items.length) {
      if (active >= 0 || items.length === 1) {
        choose(Math.max(active, 0));
      } else {
        list.dataset.hint = "Mehrere Treffer — bitte wählen Sie Ihre Adresse:";
        input.focus();
      }
      return;
    }

    // No suggestions (service down or no match): fall back to Nominatim
    button.disabled = true;
    try {
      const res = await fetch(`${API_BASE}/api/geocode?q=${encodeURIComponent(q)}`);
      if (res.ok) {
        const hit = await res.json();
        input.value = hit.display_name;
        onPick(hit.lat, hit.lng, hit.display_name);
      } else {
        list.dataset.hint = `Kein Ort gefunden für „${q}“ — bitte prüfen Sie die Schreibweise.`;
        list.innerHTML = "";
        list.classList.remove("hidden");
      }
    } catch (err) {
      showError("Der Server ist nicht erreichbar.");
    } finally {
      button.disabled = false;
    }
  });
}

/**
 * An address was chosen anywhere: zoom in until the Flurstück outlines show,
 * and colour the suitable areas around it in the background (2 km unless
 * the user opened the area analysis and chose a radius).  Where a state
 * publishes no Flurstücke, the area analysis opens instead.
 */
const BACKGROUND_RADIUS_KM = 2;
let areaFallbackPending = false;

function pickAddress(lat, lng, label) {
  enterApp();
  inputAddr.value = label;
  hideError();
  clearResults();
  setCentre(lat, lng, { fit: false });
  showAt([lat, lng], FLST_MIN_ZOOM + 1);
  areaFallbackPending = true;
  scheduleFlurstuecke();
  if (!areaTools.open) setRadius(BACKGROUND_RADIUS_KM);
  runAnalysis({ background: !areaTools.open });
}

createAddressSearch({
  input: $("hero-address"),
  list: $("hero-suggestions"),
  formEl: $("hero-search"),
  button: $("hero-search").querySelector("button"),
  onPick: pickAddress,
});

createAddressSearch({
  input: inputAddr,
  list: $("suggestions"),
  formEl: $("search-form"),
  button: $("search-btn"),
  onPick: pickAddress,
});

// ---------------------------------------------------------------------------
// Analysis
// ---------------------------------------------------------------------------
form.addEventListener("submit", (e) => {
  e.preventDefault();
  runAnalysis();
});

let analysisController = null;

/** Drop a pending or running analysis whose centre or radius no longer applies. */
function cancelAnalysis() {
  clearTimeout(radiusTimer);
  if (!analysisController) return;
  analysisController.abort();
  analysisController = null;
  analysisIdle();
}

function analysisIdle() {
  btnAnalyze.disabled    = false;
  btnAnalyze.textContent = "Flächen prüfen";
  stopLoader();
}

/** `background`: colour the map around the address without moving the view or the panel. */
async function runAnalysis({ background = false } = {}) {
  hideError();

  const lat = parseFloat(inputLat.value);
  const lng = parseFloat(inputLng.value);
  if (isNaN(lat) || isNaN(lng) || lat < -90 || lat > 90 || lng < -180 || lng > 180) {
    showError("Bitte suchen Sie eine Adresse oder klicken Sie auf die Karte.");
    return;
  }

  cancelAnalysis();
  const controller = analysisController = new AbortController();
  btnAnalyze.disabled    = true;
  btnAnalyze.textContent = radiusKm > 20
    ? "Großes Gebiet — dauert bis zu einer Minute …"
    : "Flächen werden geprüft …";
  startLoader();

  try {
    const res = await fetch(`${API_BASE}/api/analysis/suitability`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lat, lng, radius_km: radiusKm }),
      signal: controller.signal,
    });

    if (!res.ok) {
      const errBody = await res.json().catch(() => null);
      showError(typeof errBody?.detail === "string" ? errBody.detail : `Serverfehler (${res.status})`);
      return;
    }

    const data = await res.json();
    if (controller !== analysisController) return;
    renderResults(data, { background });

  } catch (err) {
    if (controller !== analysisController) return;       // replaced by a newer one
    showError("Der Server ist nicht erreichbar. Läuft das Backend?");
  } finally {
    if (controller === analysisController) {
      analysisController = null;
      analysisIdle();
    }
  }
}

// What the analysis does, step by step — shown while the user waits
const LOADER_STEPS = [
  "Flächen werden gesucht …",
  "Nutzung aus dem Liegenschaftskataster …",
  "Schutzgebiete werden ausgeschlossen …",
  "Abstand zum Stromnetz wird gemessen …",
  "EEG-Korridore werden geprüft …",
  "Hangneigung wird berechnet …",
  "Pacht wird geschätzt …",
];
const loader = $("map-loader");
const loaderText = $("loader-text");
let loaderTimer = null;

function startLoader() {
  let i = 0;
  loaderText.textContent = LOADER_STEPS[0];
  loader.hidden = false;
  mapWrap.classList.add("is-loading");
  clearInterval(loaderTimer);
  loaderTimer = setInterval(() => {
    if (i >= LOADER_STEPS.length - 1) return;      // hold the last step
    loaderText.textContent = LOADER_STEPS[++i];
    loaderText.classList.remove("swap");
    void loaderText.offsetWidth;                   // restart the swap animation
    loaderText.classList.add("swap");
  }, 1400);
}

function stopLoader() {
  clearInterval(loaderTimer);
  loader.hidden = true;
  mapWrap.classList.remove("is-loading");
}

// ---------------------------------------------------------------------------
// Area summary
// ---------------------------------------------------------------------------
function renderResults(data, { background = false } = {}) {
  clearArea();

  rHeading.textContent = `Gebiet · ${fmt(data.radius_km)} km Umkreis`;
  rPct.dataset.suffix  = " %";
  tweenNumber(rAreaHa, 0, data.suitable_area_ha);
  tweenNumber(rPct, 0, data.usable_land_pct);
  tweenNumber(rParcels, 0, data.n_parcels);
  tweenNumber(rScore, 0, Math.round(data.overall_score * 100));
  rRating.textContent  = `Eignung ${RATING_LABEL[data.rating] || data.rating}`;
  rRating.className    = "suitability-badge " + data.rating;
  renderLayers(data);

  factorsList.innerHTML = "";
  for (const f of data.factors) {
    const li = document.createElement("li");
    li.className = "factor-row";
    const kind = f.kind || (f.score < 0 ? "exclusion" : "score");
    const cls = kind === "info" ? "info" : scoreClass(f.score);

    if (kind === "exclusion") {
      li.innerHTML =
        `<div class="factor-header">` +
          `<span class="factor-name">${esc(f.name)}</span>` +
          `<span class="suitability-badge exclusion">Filter</span>` +
        `</div>` +
        `<p class="factor-comment">${esc(f.comment)}</p>`;
    } else {
      li.innerHTML =
        `<div class="factor-header">` +
          `<span class="factor-name">${esc(f.name)}</span>` +
          `<span class="suitability-badge ${cls}">` +
            (kind === "info" ? `Info · ${fmt(f.score * 100)} %` : `${fmt(f.score * 100)} Punkte`) +
          `</span>` +
        `</div>` +
        `<div class="factor-bar-track">` +
          `<div class="factor-bar factor-bar--${cls}" style="width:${f.score * 100}%"></div>` +
        `</div>` +
        `<p class="factor-comment">${esc(f.comment)}</p>`;
    }
    factorsList.appendChild(li);
  }

  lastAnalysis = {
    lat: data.lat,
    lng: data.lng,
    address: inputAddr.value.trim() || null,
    yieldKwhPerKwp: data.specific_yield_kwh_per_kwp,
  };

  resultsCard.classList.remove("hidden");
  if (!background || areaTools.open) {
    resultsCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
    showBounds(searchCircle.getBounds());
  }

  areaFound = data.n_parcels > 0
    ? `${fmt(data.n_parcels)} geeignete Flächen gefunden. Klicken Sie auf eine Fläche, um die geschätzte Pacht zu sehen.`
    : "In diesem Umkreis wurden keine geeigneten Flächen gefunden — versuchen Sie einen größeren Umkreis.";
  updateAreaHint();
}

/** The analysis and the Flurstück lookup finish in either order. */
let areaFound = "";

function updateAreaHint() {
  if (!areaFound) return;
  const missing = flstMissing
    ? `Für ${flstMissing} sind Flurstücke nicht frei verfügbar — deshalb zeigen wir geeignete Flächen im Umkreis. `
    : "";
  areaHint.textContent = missing + areaFound;
}

// ---------------------------------------------------------------------------
// Map layers
// ---------------------------------------------------------------------------
function parcelStyle(feature) {
  const c = COLOR[ratingOf(feature.properties.parcel_score || 0)];
  return { color: c, fillColor: c, fillOpacity: 0.32, weight: 2, opacity: 0.95 };
}

const SELECTED_STYLE = { color: "#FFFFFF", weight: 4, opacity: 1, fillOpacity: 0.5 };

// Data-source credits on the map: analysis (ALKIS land use) + Flurstück
// layer, combined and de-duplicated into one attribution entry.
const credits = { analysis: [], flst: [] };
let creditText = "";

function updateCredits() {
  if (creditText) map.attributionControl.removeAttribution(creditText);
  creditText = [...new Set([...credits.analysis, ...credits.flst])].join(" · ");
  if (creditText) map.attributionControl.addAttribution(creditText);
}

function setAnalysisAttribution(sources) {
  credits.analysis = sources || [];
  updateCredits();
}

const DIRECTIONS = ["nördlich", "nordöstlich", "östlich", "südöstlich",
                    "südlich", "südwestlich", "westlich", "nordwestlich"];

/** "Ackerland, 1,2 km nordöstlich" — a name the owner can place on the map. */
function blockName(p, centre, data) {
  const kind = p.landuse_label || "Fläche";
  const km = map.distance([data.lat, data.lng], centre) / 1000;
  if (km < 0.3) return `${kind} am Mittelpunkt`;
  const dy = centre.lat - data.lat;
  const dx = (centre.lng - data.lng) * Math.cos(data.lat * Math.PI / 180);
  const bearing = (Math.atan2(dx, dy) * 180 / Math.PI + 360) % 360;
  return `${kind}, ${fmt(km, 1)} km ${DIRECTIONS[Math.round(bearing / 45) % 8]}`;
}

function renderLayers(data) {
  drawSearchArea(data.lat, data.lng);
  setAnalysisAttribution(data.attribution);

  // EEG corridor underneath the parcels
  if (data.eeg_corridor_geojson) {
    corridorLayer = L.geoJSON(data.eeg_corridor_geojson, {
      style: {
        color: "#93C5FD", weight: 1.5, opacity: 0.8,
        fillColor: "#93C5FD", fillOpacity: 0.12, dashArray: "4 4",
      },
      interactive: false,
    }).addTo(map);
  }

  if (data.parcels_geojson) {
    // Parcels fade in one after another, the whole set within ~1 s
    const n = data.parcels_geojson.features.length;
    const stepMs = Math.min(25, 1000 / Math.max(n, 1));
    let index = 0;
    parcelsLayer = L.geoJSON(data.parcels_geojson, {
      style: parcelStyle,
      className: "parcel-shape",
      onEachFeature: (feature, layer) => {
        const p = feature.properties;
        p.name = blockName(p, layer.getBounds().getCenter(), data);
        const delay = index++ * stepMs;
        layer.on("add", () => {
          const el = layer.getElement();
          if (el) el.style.animationDelay = `${delay}ms`;
        });
        layer.bindTooltip(
          `${esc(p.name)} · ${fmt(p.area_ha, 1)} ha · ` +
          `${fmt(p.lease_low_eur_ha)}–${fmt(p.lease_high_eur_ha)} €/ha`,
          { sticky: true }
        );
        layer.on("click", (e) => {
          L.DomEvent.stopPropagation(e);   // don't move the search centre
          selectParcel(feature, layer, e.latlng);
        });
        layer.on("mouseover", () => { if (layer !== selectedLayer) layer.setStyle({ fillOpacity: 0.5 }); });
        layer.on("mouseout",  () => { if (layer !== selectedLayer) parcelsLayer.resetStyle(layer); });
      },
    }).addTo(map);
  }

  // Substations on top
  if (data.substations_geojson) {
    substationsLayer = L.geoJSON(data.substations_geojson, {
      pointToLayer: (feature, latlng) => L.marker(latlng, {
        icon: L.divIcon({ className: "", html: '<div class="substation-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13 3 5 13.5h6L10 21l8-10.5h-6z"/></svg></div>', iconSize: [24, 24] }),
      }),
      onEachFeature: (feature, layer) => {
        const p = feature.properties;
        layer.bindTooltip(
          `${esc(p.name || "Umspannwerk")} · ${fmt(p.voltage_kv)} kV`,
          { direction: "top", offset: [0, -12] }
        );
      },
    }).addTo(map);
  }

  // Flurstück outlines stay on top: when zoomed in, a click picks the plot
  flstLayer?.bringToFront();
  flstSelected?.bringToFront();
}

function addLegend() {
  const legend = L.control({ position: "bottomright" });
  legend.onAdd = function () {
    const div = L.DomUtil.create("div", "map-legend");
    div.innerHTML =
      "<strong>Eignung</strong><br>" +
      `<i style="background:${COLOR.high}"></i> hoch<br>` +
      `<i style="background:${COLOR.medium}"></i> mittel<br>` +
      `<i style="background:${COLOR.low}"></i> gering<br>` +
      '<i style="background:rgba(147,197,253,0.35);border:1px dashed #93C5FD"></i> EEG-Korridor<br>' +
      '<i style="background:#FFFDF8;border:2px solid #C9A227;border-radius:50%"></i> Umspannwerk<br>' +
      '<i class="legend-selection"></i> Ihre Auswahl';
    return div;
  };
  legend.addTo(map);
}

// ---------------------------------------------------------------------------
// Flurstücke — cadastral parcels for the visible map, when zoomed in
// ---------------------------------------------------------------------------
let flstLayer = null;
let flstSelected = null;       // highlight of the assessed Flurstück(e)
const flstSelection = new Map();  // fsk → clicked point; neighbouring plots are assessed together
let flstLastData = null;       // last successful assessment (restored if an addition fails)
let flstRequest = 0;           // ignore answers to outdated requests
let fitAfterLoad = false;      // zoom to the selection once (opened from a shared link)
const FLST_MAX = 20;
let flstTimer = null;
let flstController = null;
let flstStatus = null;         // Leaflet control with hints ("Klicken Sie …")

const FLST_STYLE = { color: "#FFFFFF", weight: 1, opacity: 0.8, fill: true, fillOpacity: 0 };

function setFlstStatus(text) {
  const el = flstStatus.getContainer();
  el.textContent = text;
  el.classList.toggle("hidden", !text);
}

function setFlstAttribution(sources) {
  credits.flst = sources || [];
  updateCredits();
}

function flstLabel(p) {
  return `Flurstück ${p.number || "?"}` + (p.flur != null ? ` · Flur ${p.flur}` : "") +
         ` · ${fmt(p.area_ha, 2)} ha`;
}

function scheduleFlurstuecke() {
  clearTimeout(flstTimer);
  flstTimer = setTimeout(loadFlurstuecke, 300);
}

async function loadFlurstuecke() {
  const fallback = areaFallbackPending;
  areaFallbackPending = false;
  if (map.getZoom() < FLST_MIN_ZOOM) {
    if (flstLayer) map.removeLayer(flstLayer);
    flstLayer = null;
    setFlstAttribution([]);
    setFlstStatus(parcelsLayer && !flstMissing ? "Tipp: Hineinzoomen, um Ihr Flurstück zu wählen" : "");
    return;
  }

  const b = map.getBounds();
  const west = map.containerPointToLatLng([mapCover(), 0]).lng;   // nothing to load under the panel
  flstController?.abort();
  flstController = new AbortController();
  setFlstStatus("Flurstücke werden geladen …");

  try {
    const res = await fetch(
      `${API_BASE}/api/cadastre/parcels?west=${west}&south=${b.getSouth()}` +
      `&east=${b.getEast()}&north=${b.getNorth()}`,
      { signal: flstController.signal },
    );
    if (!res.ok) {
      setFlstStatus("");
      return;
    }
    const data = await res.json();
    flstMissing = data.features.length ? "" : data.unavailable_states.join(", ");
    updateAreaHint();
    if (fallback && flstMissing) openAreaTools();

    if (flstLayer) map.removeLayer(flstLayer);
    flstLayer = L.geoJSON(data, {
      style: FLST_STYLE,
      onEachFeature: (feature, layer) => {
        layer.bindTooltip(flstLabel(feature.properties), { sticky: true });
        layer.on("click", (e) => {
          L.DomEvent.stopPropagation(e);   // don't move the search centre
          toggleFlurstueck(feature.properties.fsk, e.latlng);
        });
        layer.on("mouseover", () => layer.setStyle({ weight: 3, fillOpacity: 0.12, fillColor: "#FFFFFF" }));
        layer.on("mouseout", () => flstLayer.resetStyle(layer));
      },
    }).addTo(map);
    flstSelected?.bringToFront();

    setFlstAttribution(data.attribution);
    const missing = data.unavailable_states.length
      ? `Für ${data.unavailable_states.join(", ")} sind Flurstücke noch nicht frei verfügbar.`
      : "";
    setFlstStatus(missing || (!data.features.length ? "" : flstSelection.size
      ? "Weitere Flurstücke anklicken, um sie hinzuzufügen"
      : "Klicken Sie auf Ihr Flurstück"));
  } catch (err) {
    if (err.name !== "AbortError") setFlstStatus("");
  }
}

/**
 * Keyboard: with the map focused, a crosshair marks its centre (CSS).
 * Arrow keys pan and +/− zoom (Leaflet); Enter or Space selects the
 * Flurstück under the crosshair, or zooms in until outlines show.
 */
function wireMapKeyboard() {
  const el = map.getContainer();
  el.setAttribute("aria-label", "Karte. Pfeiltasten verschieben, Plus und Minus zoomen, Enter wählt das Flurstück in der Mitte.");
  el.addEventListener("focus", () => {
    if (el.matches(":focus-visible")) setFlstStatus("Pfeiltasten verschieben · Enter wählt das Flurstück in der Mitte");
  });
  el.addEventListener("keydown", (e) => {
    if ((e.key !== "Enter" && e.key !== " ") || e.target !== el) return;
    e.preventDefault();
    const centre = visibleCentre();
    if (map.getZoom() < FLST_MIN_ZOOM) {
      showAt(centre, FLST_MIN_ZOOM + 1);
      return;
    }
    const hit = flstAt(centre);
    if (hit) toggleFlurstueck(hit.fsk, centre);
    else setFlstStatus("Hier liegt kein Flurstück — verschieben Sie die Karte mit den Pfeiltasten.");
  });
}

/** Properties of the loaded Flurstück containing `latlng`, or null. */
function flstAt(latlng) {
  let hit = null;
  flstLayer?.eachLayer((layer) => {
    if (!hit && layer.getBounds().contains(latlng) && geometryContains(layer.feature.geometry, latlng)) {
      hit = layer.feature.properties;
    }
  });
  return hit;
}

function geometryContains(geometry, { lat, lng }) {
  const inRing = (ring) => {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i];
      const [xj, yj] = ring[j];
      if ((yi > lat) !== (yj > lat) && lng < (xj - xi) * (lat - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  };
  const inPolygon = (rings) => inRing(rings[0]) && !rings.slice(1).some(inRing);
  if (geometry.type === "Polygon") return inPolygon(geometry.coordinates);
  if (geometry.type === "MultiPolygon") return geometry.coordinates.some(inPolygon);
  return false;
}

/** Click on a Flurstück: add it to the selection, or remove it if already selected. */
function toggleFlurstueck(fsk, latlng) {
  hideError();
  if (flstSelection.has(fsk)) {
    flstSelection.delete(fsk);
  } else {
    if (flstSelection.size >= FLST_MAX) {
      showError(`Maximal ${FLST_MAX} Flurstücke auf einmal — für größere Flächen nutzen Sie bitte die farbigen Flächen.`);
      return;
    }
    flstSelection.set(fsk, latlng);
  }
  if (flstSelection.size === 0) {
    clearFlstSelection();
    parcelCard.classList.add("hidden");
    leadCard.classList.add("hidden");
    return;
  }
  assessSelection(flstSelection.has(fsk) ? fsk : null);
}

function clearFlstSelection() {
  flstSelection.clear();
  flstLastData = null;
  updateShareUrl();
  flstRequest++;
  if (flstSelected && map) map.removeLayer(flstSelected);
  flstSelected = null;
}

/** Assess all selected Flurstücke together; `added` = fsk of the one just added. */
async function assessSelection(added = null) {
  leadCard.classList.add("hidden");
  setSelectedLayer(null);
  const request = ++flstRequest;
  const n = flstSelection.size;

  parcelCard.innerHTML =
    `<div class="skeleton" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>` +
    `<p class="panel-loading">${n === 1 ? "Flurstück wird" : `${n} Flurstücke werden`} geprüft …</p>`;
  parcelCard.classList.remove("hidden");
  parcelCard.scrollIntoView({ behavior: "smooth", block: "start" });

  try {
    const res = await fetch(`${API_BASE}/api/cadastre/assess`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ points: [...flstSelection.values()].map((p) => ({ lat: p.lat, lng: p.lng })) }),
    });
    const data = await res.json();
    if (request !== flstRequest) return;        // the selection changed meanwhile

    if (data.status === "too_far" && added) {
      flstSelection.delete(added);
      showError(`Dieses Flurstück liegt zu weit von Ihrer Auswahl entfernt (max. ${fmt(data.max_km)} km). ` +
                "Prüfen Sie entfernte Flächen bitte einzeln.");
      if (flstLastData) renderFlstSelection(flstLastData);
      else parcelCard.classList.add("hidden");
      return;
    }
    if (data.status !== "ok") {
      if (added) flstSelection.delete(added);
      if (flstLastData) {
        renderFlstSelection(flstLastData);
        showError("An dieser Stelle wurde kein Flurstück gefunden.");
      } else {
        parcelCard.innerHTML = flstUnavailableHtml(data);
      }
      return;
    }

    // Rebuild the selection from what the server found: Flurstückskennzeichen
    // as keys and a stable point inside each plot (used in shareable links)
    flstSelection.clear();
    for (const p of data.parcels) flstSelection.set(p.fsk, { lat: p.point[0], lng: p.point[1] });
    flstLastData = data;
    renderFlstSelection(data);
    updateShareUrl();
    if (fitAfterLoad) {
      fitAfterLoad = false;
      const bounds = flstSelected.getBounds();
      const zoom = Math.max(FLST_MIN_ZOOM, Math.min(17, map.getBoundsZoom(bounds.pad(0.15), false, L.point(mapCover(), 0))));
      showAt(bounds.getCenter(), zoom, { animate: false });   // ≥ 15 so the Flurstück outlines show
    }
    setFlstStatus("Weitere Flurstücke anklicken, um sie hinzuzufügen");
  } catch (err) {
    if (request !== flstRequest) return;
    parcelCard.innerHTML = `<p class="panel-loading">Die Flurstücke konnten nicht geprüft werden. Bitte versuchen Sie es erneut.</p>`;
  }
}

// ---------------------------------------------------------------------------
// Shareable link: ?f=lat,lng_lat,lng — one point inside each selected Flurstück
// ---------------------------------------------------------------------------
const SHARE_PARAM = "f";

function updateShareUrl() {
  // Written by hand: URLSearchParams would encode the commas (%2C) — links stay readable
  const value = [...flstSelection.values()]
    .map((p) => `${p.lat.toFixed(5)},${p.lng.toFixed(5)}`).join("_");
  const query = flstSelection.size ? `?${SHARE_PARAM}=${value}` : "";
  history.replaceState(history.state, "", `${location.pathname}${query}${location.hash}`);
}

/** Points from a shared link, or [] (malformed entries are ignored). */
function sharedPoints() {
  const raw = new URL(location.href).searchParams.get(SHARE_PARAM);
  if (!raw) return [];
  return raw.split(/[_|]/).map((pair) => pair.split(",").map(Number))
    .filter(([lat, lng]) => Number.isFinite(lat) && Number.isFinite(lng) &&
                            Math.abs(lat) <= 90 && Math.abs(lng) <= 180)
    .slice(0, FLST_MAX)
    .map(([lat, lng]) => ({ lat, lng }));
}

function openSharedSelection() {
  const points = sharedPoints();
  if (!points.length) return false;
  enterApp();
  points.forEach((p, i) => flstSelection.set(`link-${i}`, p));
  fitAfterLoad = true;
  showAt([points[0].lat, points[0].lng], 16);
  assessSelection();
  return true;
}

function wireShareButton(root, data) {
  const button = root.querySelector(".share-btn");
  if (!button) return;
  button.addEventListener("click", async () => {
    const url = location.href;
    const title = `${data.title} — Arvolt Flächencheck`;
    if (navigator.share) {                      // phones: native share sheet (WhatsApp, Mail …)
      try { await navigator.share({ title, text: `${data.title}: Eignung und geschätzte Pacht`, url }); } catch (e) {}
      return;
    }
    try {
      await navigator.clipboard.writeText(url);
      const label = button.querySelector("span");
      const text = label.textContent;
      label.textContent = "Link kopiert";
      setTimeout(() => { label.textContent = text; }, 2500);
    } catch (err) {
      window.prompt("Link zum Kopieren:", url);
    }
  });
}

function renderFlstSelection(data) {
  if (flstSelected) map.removeLayer(flstSelected);
  flstSelected = L.geoJSON(
    { type: "FeatureCollection", features: data.parcels.map((p) => ({ type: "Feature", geometry: p.geometry, properties: {} })) },
    {
      style: { color: "#FFFFFF", weight: 4, opacity: 1, fillColor: "#FFFFFF", fillOpacity: 0.18 },
      className: "flst-selected",
      interactive: false,
    },
  ).addTo(map);

  parcelCard.innerHTML = flstCardHtml(data);
  if (data.suitable) wireLeaseBox(parcelCard, data);
  wireReportBox(parcelCard);
  wireShareButton(parcelCard, data);
  parcelCard.querySelector(".parcel-cta")?.addEventListener("click", () => openFlstLeadForm(data));
  parcelCard.querySelector(".storage-badge")?.addEventListener("click", () =>
    parcelCard.querySelector(".storage-box")?.scrollIntoView({ behavior: "smooth", block: "center" }));
  parcelCard.querySelectorAll("[data-remove-fsk]").forEach((btn) =>
    btn.addEventListener("click", () => toggleFlurstueck(btn.dataset.removeFsk)));
  parcelCard.querySelector(".flst-clear")?.addEventListener("click", () => {
    clearFlstSelection();
    parcelCard.classList.add("hidden");
    leadCard.classList.add("hidden");
    setFlstStatus("Klicken Sie auf Ihr Flurstück");
  });
}

/** Selected Flurstücke with their suitable share and a remove button. */
function flstListHtml(d) {
  const rows = d.parcels.map((p) => `
      <li>
        <div>
          <strong>Flurstück ${esc(p.number)}</strong>
          <span>${p.flur != null ? `Flur ${p.flur} · ` : ""}${fmt(p.area_ha, 2)} ha</span>
        </div>
        <span class="flst-pct ${p.suitable_pct >= 50 ? "ok" : "no"}">${fmt(p.suitable_pct)} % geeignet</span>
        <button type="button" class="flst-remove" data-remove-fsk="${esc(p.fsk)}"
                aria-label="Flurstück ${esc(p.number)} aus der Auswahl entfernen"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7 7 17"/></svg></button>
      </li>`).join("");
  return `
    <ul class="flst-list">${rows}</ul>
    <p class="flst-add">
      <span class="flst-add-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 6v12M6 12h12"/></svg></span>
      Gehören Ihnen Nachbarflurstücke? Einfach auf der Karte anklicken &mdash; sie werden gemeinsam bewertet.
    </p>
    ${d.count > 1 ? `<button type="button" class="flst-clear">Auswahl leeren</button>` : ""}`;
}

function flstUnavailableHtml(d) {
  if (d.status === "unavailable") {
    return `<h2>Flurstücke in ${esc(d.state_name)}</h2>
      <p class="parcel-energy">Für ${esc(d.state_name)} sind Flurstücksdaten noch nicht frei abrufbar.
      Nutzen Sie die farbigen Flächen auf der Karte — auch dort erhalten Sie Eignung und Pachtschätzung.</p>`;
  }
  return `<p class="panel-loading">An dieser Stelle wurde kein Flurstück gefunden.</p>`;
}

function flstCardHtml(d) {
  const many = d.count > 1;
  const gemarkungen = [...new Set(d.parcels.map((p) => p.gemarkung).filter(Boolean))];
  const sub = many
    ? [gemarkungen.length === 1 ? `Gemarkung ${esc(gemarkungen[0])}` : null, `${fmt(d.area_ha, 2)} ha zusammen`].filter(Boolean).join(" · ")
    : [d.gemarkung ? `Gemarkung ${esc(d.gemarkung)}` : null,
       d.flur != null ? `Flur ${d.flur}` : null,
       `${fmt(d.area_ha, 2)} ha`].filter(Boolean).join(" · ");
  const heading = many ? `${d.count} Flurstücke` : `Flurstück ${esc(d.number)}`;
  const these = many ? "dieser Flurstücke" : "dieses Flurstücks";
  const meta = `<p class="flst-meta">Flurstückskennzeichen ${d.fsks.map(esc).join(", ")} · ${esc(d.attribution.join(", "))}</p>`;
  const list = flstListHtml(d);

  if (!d.suitable) {
    const reasons = d.reasons.map((r) => fact("warn", "Nicht geeignet", esc(r))).join("");
    return `
      <div class="parcel-header">
        <div><h2>${heading}</h2><p class="parcel-sub">${sub}</p></div>
        <span class="suitability-badge low">Nicht geeignet</span>
      </div>
      <ul class="fact-list">${reasons}</ul>
      ${list}
      <p class="parcel-energy">Tipp: Die farbigen Flächen auf der Karte sind geeignet — vielleicht gehört Ihnen auch ein Nachbarflurstück.</p>
      <div class="share-row">${SHARE_BUTTON}</div>
      ${meta}`;
  }

  const rating = ratingOf(d.parcel_score);
  const facts = factsHtml(d);
  if (d.block_ha < 5) {
    facts.push(fact("warn", "Größe", `Die zusammenhängende geeignete Fläche ist nur ${fmt(d.block_ha, 1)} ha groß — unter 5 ha schwer vermarktbar.`));
  } else if (d.suitable_ha < 5) {
    facts.push(fact("good", "Größe", `Teil einer zusammenhängenden Fläche von ${fmt(d.block_ha)} ha — gemeinsam mit Nachbarflurstücken gut vermarktbar.`));
  } else if (many) {
    facts.push(fact("good", "Größe", `Zusammen ${fmt(d.suitable_ha, 1)} ha geeignete Fläche — eine gut vermarktbare Größe.`));
  }

  return `
    ${cardHeaderHtml(heading, sub, d.parcel_score, rating, storageBadgeHtml(d))}

    ${list}

    <p class="flst-share"><strong><span data-count="${d.suitable_pct}">${fmt(d.suitable_pct)}</span> %</strong> (${fmt(d.suitable_ha, 2)} ha) ${these}
      sind für einen Solarpark geeignet.</p>

    ${leaseBoxHtml(d, `für die geeignete Fläche (${fmt(d.suitable_ha, 2)} ha)`)}
    ${energyHtml(d.capacity_mwp, d.specific_yield_kwh_per_kwp)}
    ${storageHtml(d)}

    <ul class="fact-list">${facts.join("")}</ul>

    ${DISCLAIMER}
    ${meta}
    ${reportFormHtml()}
    <div class="card-actions">
      <button type="button" class="cta-btn parcel-cta">Persönliche Einschätzung anfragen</button>
      <div class="card-actions-row">${REPORT_BUTTON}${SHARE_BUTTON}</div>
    </div>
  `;
}

const SHARE_BUTTON = `<button type="button" class="btn btn-outline share-btn">
        <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 13.5 6.8 4M15.4 6.5l-6.8 4"/></svg>
        <span>Link teilen</span>
      </button>`;

/** "Bericht als PDF per E-Mail": the button sits in the action bar, the form in the card. */
const REPORT_BUTTON = `<button type="button" class="btn btn-outline report-toggle" aria-expanded="false" aria-controls="report-box">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/></svg>
        <span>PDF-Bericht</span>
      </button>`;

function reportFormHtml() {
  return `
    <div class="report-box" id="report-box">
      <form class="report-form hidden" novalidate>
        <p class="report-intro">Luftbild, Eignung, Pachtschätzung und nächste Schritte — kostenlos als PDF.</p>
        <label class="visually-hidden" for="report-email">E-Mail-Adresse</label>
        <div class="report-row">
          <input type="email" id="report-email" autocomplete="email" placeholder="name@beispiel.de" required />
          <button type="submit" class="btn btn-primary">Senden</button>
        </div>
        <div class="hp" aria-hidden="true">
          <label for="report-website">Website</label>
          <input type="text" id="report-website" tabindex="-1" autocomplete="off" />
        </div>
        <p class="report-note">Wir senden den Bericht nur an diese Adresse — keine Werbung, keine Weitergabe.
          <a href="datenschutz.html#bericht" target="_blank" rel="noopener">Datenschutz</a></p>
      </form>
      <p class="report-done hidden" role="status"></p>
    </div>`;
}

function wireReportBox(root) {
  const box = root.querySelector(".report-box");
  if (!box) return;
  const form = box.querySelector(".report-form");
  const done = box.querySelector(".report-done");
  const input = box.querySelector("#report-email");

  root.querySelector(".report-toggle").addEventListener("click", (e) => {
    e.currentTarget.setAttribute("aria-expanded", "true");
    if (done.classList.contains("hidden")) form.classList.remove("hidden");
    box.scrollIntoView({ behavior: "smooth", block: "nearest" });
    input.focus({ preventScroll: true });
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideError();
    const email = input.value.trim();
    if (!input.checkValidity() || !email) {
      showError("Bitte geben Sie eine gültige E-Mail-Adresse ein.");
      input.focus();
      return;
    }
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = "Wird gesendet …";
    try {
      const res = await fetch(`${API_BASE}/api/report`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          points: [...flstSelection.values()].map((p) => ({ lat: p.lat, lng: p.lng })),
          email,
          website: box.querySelector("#report-website").value || null,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showError(typeof data.detail === "string" ? data.detail
                  : "Bitte prüfen Sie Ihre E-Mail-Adresse.");
        return;
      }
      form.classList.add("hidden");
      done.textContent = data.message;
      done.classList.remove("hidden");
    } catch (err) {
      showError("Der Server ist nicht erreichbar. Bitte versuchen Sie es erneut.");
    } finally {
      button.disabled = false;
      button.textContent = "Senden";
    }
  });
}

function openFlstLeadForm(d) {
  leadFlst = d;
  leadParcel = null;
  leadCentre = [...flstSelection.values()][0] || null;
  leadContext.textContent =
    `Anfrage für ${d.title} (${fmt(d.area_ha, 2)} ha, davon ${fmt(d.suitable_ha, 2)} ha geeignet). ` +
    "Wir schauen uns Ihre Fläche persönlich an und melden uns bei Ihnen. An Projektierer geben wir nichts weiter, ohne Sie vorher zu fragen.";
  leadSection.classList.remove("hidden");
  leadSuccess.classList.add("hidden");
  leadCard.classList.remove("hidden");
  leadCard.scrollIntoView({ behavior: "smooth", block: "start" });
}

function flstPayload(d) {
  return {
    kind: "flurstueck",
    fsk: d.fsk,
    fsks: d.fsks,
    title: d.title,
    area_ha: d.area_ha,
    suitable_ha: d.suitable_ha,
    parcel_score: d.parcel_score,
    capacity_mwp: d.capacity_mwp,
    landuse_label: d.landuse_label,
    grid_km: d.grid_km,
    substation_name: d.substation_name,
    eeg_pct: d.eeg_pct,
    ba_pct: d.ba_pct,
    lease_low_eur_ha: d.lease_low_eur_ha,
    lease_high_eur_ha: d.lease_high_eur_ha,
    storage_rating: d.storage_rating,
    storage_km: d.storage_km,
    geometry: d.geometry,
  };
}

// ---------------------------------------------------------------------------
// Parcel detail card
// ---------------------------------------------------------------------------
/** Highlight one block on the map (null = none). */
function setSelectedLayer(layer) {
  if (selectedLayer) {
    selectedLayer.getElement()?.classList.remove("is-selected");
    if (parcelsLayer?.hasLayer(selectedLayer)) parcelsLayer.resetStyle(selectedLayer);
  }
  selectedLayer = layer;
  if (layer) {
    layer.setStyle(SELECTED_STYLE);
    layer.bringToFront();
    layer.getElement()?.classList.add("is-selected");
  }
}

function selectParcel(feature, layer, clickLatLng = null) {
  clearFlstSelection();
  setSelectedLayer(layer);

  leadCard.classList.add("hidden");
  parcelCard.innerHTML = parcelCardHtml(feature.properties);
  wireLeaseBox(parcelCard, feature.properties);
  parcelCard.classList.remove("hidden");
  parcelCard.querySelector(".parcel-cta").addEventListener("click", () => openLeadForm(feature, layer));
  parcelCard.querySelector(".zoom-flst").addEventListener("click", () => {
    showAt(clickLatLng || layer.getBounds().getCenter(), FLST_MIN_ZOOM + 1);
  });
  parcelCard.scrollIntoView({ behavior: "smooth", block: "start" });
}

const FACT_ICONS = {
  good: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5.5 12.5 4 4 9-9"/></svg>',
  ok: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3.5"/></svg>',
  warn: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 6.5v7M12 17.5v.01"/></svg>',
  neutral: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 12h9"/></svg>',
};

/** One row of the fact list: status is "good" | "ok" | "warn" | "neutral". */
function fact(status, title, text) {
  const icon = FACT_ICONS[status];
  return `<li class="fact fact--${status}"><span class="fact-icon">${icon}</span>` +
         `<div><strong>${title}</strong><br><span>${text}</span></div></li>`;
}

/**
 * Fact rows for a block or a Flurstück.  `p` carries grid_km,
 * substation_*, eeg_pct, baugb_pct, restricted_pct, slope_deg,
 * aspect_deg and landuse_label.
 */
function factsHtml(p) {
  const facts = [];

  // Grid connection
  if (p.grid_km == null) {
    facts.push(fact("warn", "Netzanschluss", "Kein Umspannwerk ≥ 110 kV im Umkreis von 25 km gefunden."));
  } else {
    const name = esc(p.substation_name || "Umspannwerk");
    const kv = p.substation_kv ? ` (${fmt(p.substation_kv)} kV)` : "";
    const status = p.grid_km <= 2 ? "good" : p.grid_km <= 6 ? "ok" : "warn";
    facts.push(fact(status, "Netzanschluss", `${fmt(p.grid_km, 1)} km bis ${name}${kv}`));
  }

  // EEG eligibility: 500 m corridor or "benachteiligtes Gebiet" (nationwide since 2024)
  const corridor = p.corridor_pct ?? p.eeg_pct;
  const ba = p.ba_pct;                                  // null = not in our data for this state
  const why = [];
  if (corridor > 0) why.push(`${fmt(corridor)} % im 500-m-Korridor an Autobahn oder Bahn`);
  if (ba > 0) why.push(`${fmt(ba)} % in einem landwirtschaftlich benachteiligten Gebiet`);
  if (p.eeg_pct >= 50) {
    facts.push(fact("good", "EEG-Förderung", `${fmt(p.eeg_pct)} % können an EEG-Ausschreibungen teilnehmen (${why.join(", ")}).`));
  } else if (p.eeg_pct > 0) {
    const rest = ba == null
      ? " Ob der Rest in einem benachteiligten Gebiet liegt, können wir für dieses Bundesland noch nicht automatisch prüfen."
      : "";
    facts.push(fact("ok", "EEG-Förderung", `${fmt(p.eeg_pct)} % können an EEG-Ausschreibungen teilnehmen (${why.join(", ")}).${rest}`));
  } else if (ba == null) {
    facts.push(fact("neutral", "EEG-Förderung", "Außerhalb des 500-m-Korridors. Ob die Fläche in einem benachteiligten Gebiet liegt (seit 2024 bundesweit EEG-förderfähig), können wir für dieses Bundesland noch nicht automatisch prüfen — das lässt sich im Einzelfall klären."));
  } else {
    facts.push(fact("neutral", "EEG-Förderung", "Weder im 500-m-Korridor noch in einem benachteiligten Gebiet — Vermarktung über einen Direktliefervertrag (PPA)."));
  }

  // BauGB privilege
  if (p.baugb_pct > 0) {
    facts.push(fact("good", "Baurecht", `${fmt(p.baugb_pct)} % sind nach § 35 BauGB privilegiert — dort ist kein Bebauungsplan nötig.`));
  }

  // Protection
  if (p.restricted_pct > 0) {
    facts.push(fact("warn", "Landschaftsschutz", `${fmt(p.restricted_pct)} % liegen in einem Landschaftsschutzgebiet — Genehmigung nur im Einzelfall.`));
  } else {
    facts.push(fact("good", "Schutzgebiete", "Kein Schutzgebiet auf der Fläche."));
  }

  // Terrain
  if (p.slope_deg != null) {
    const slope = `${fmt(p.slope_deg, 1)}°`;
    const dir = compass(p.aspect_deg);
    const northish = p.aspect_deg >= 270 || p.aspect_deg <= 90;
    if (p.slope_deg <= 3) {
      facts.push(fact("good", "Gelände", `Eben (${slope} Neigung) — ideal für einen Solarpark.`));
    } else if (p.slope_deg <= 7) {
      facts.push(fact(northish ? "ok" : "good", "Gelände",
        `Leicht nach ${dir} geneigt (${slope})` + (northish ? " — etwas weniger Ertrag." : ".")));
    } else {
      facts.push(fact(northish ? "warn" : "ok", "Gelände",
        `Hang nach ${dir} (${slope})` + (northish
          ? " — deutlich weniger Ertrag und aufwendigerer Bau."
          : " — baubar, aber aufwendiger als ebene Flächen.")));
    }
  }

  facts.push(fact("neutral", "Nutzung", esc(p.landuse_label || "Landwirtschaft")));
  return facts;
}

/** "Ein Solarpark hier könnte …" — capacity, yearly energy, households. */
function energyHtml(capacityMwp, yieldKwhPerKwp = lastAnalysis?.yieldKwhPerKwp) {
  if (!yieldKwhPerKwp || !capacityMwp) return "";
  const mwh = capacityMwp * yieldKwhPerKwp;   // MWp × kWh/kWp = MWh
  const households = (mwh * 1000) / HOUSEHOLD_KWH;
  return `<p class="parcel-energy">Ein Solarpark hier könnte ca. <strong>${fmt(capacityMwp, 1)} MWp</strong> leisten ` +
    `und rund <strong>${fmt(mwh / 1000, 1)} GWh Strom pro Jahr</strong> erzeugen — ` +
    `genug für etwa ${fmt(Math.max(100, Math.round(households / 100) * 100))} Haushalte.</p>`;
}

/**
 * Second use next to the grid: a battery storage park.  Shown only when
 * the selection is within reach of a substation (backend services/storage.py);
 * no lease figure until it is checked against real offers.
 */
const BATTERY_ICON = `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="7" width="16" height="10" rx="2"/><path d="M21 10.5v3"/><path d="m11.5 9-2 3h3l-2 3"/></svg>`;

function storageShown(d) {
  return d.storage_rating === "good" || d.storage_rating === "ok";
}

/** Header chip that points to the storage box further down the card. */
function storageBadgeHtml(d) {
  if (!storageShown(d)) return "";
  return `<button type="button" class="suitability-badge storage-badge" data-scroll="storage">
    ${BATTERY_ICON}<span>${d.storage_rating === "good" ? "Auch Batteriespeicher" : "Batteriespeicher möglich"}</span></button>`;
}

function storageHtml(d) {
  if (!storageShown(d)) return "";
  const about = [d.storage_substation ? esc(d.storage_substation) : null,
                 d.storage_kv ? `${fmt(d.storage_kv)} kV` : null].filter(Boolean).join(", ");
  const distance = d.storage_km < 0.1 ? "direkt daneben" : `${fmt(d.storage_km, 1)} km`;
  const text = d.storage_rating === "good"
    ? "Betreiber von Großbatterien suchen genau solche Lagen. Sonne und EEG spielen dafür keine Rolle."
    : d.storage_km <= 1
      ? "Die Fläche liegt aber überwiegend in einem Landschaftsschutzgebiet, das erschwert die Genehmigung."
      : "Machbar, gesucht werden aber vor allem Flächen unter 1 km Abstand.";
  return `
    <section class="storage-box ${d.storage_rating}" id="storage" aria-labelledby="storage-title">
      <div class="storage-head">
        <span class="storage-icon">${BATTERY_ICON}</span>
        <div>
          <span class="storage-eyebrow">Zweite Möglichkeit</span>
          <h3 id="storage-title">${d.storage_rating === "good" ? "Auch interessant für einen Batteriespeicher" : "Möglich: Batteriespeicher"}</h3>
        </div>
      </div>
      <dl class="storage-figures">
        <div><dt>Zum Umspannwerk</dt><dd>${distance}</dd></div>
        <div><dt>Platzbedarf</dt><dd>nur 1–5 ha</dd></div>
      </dl>
      <p>${text}${about ? ` Nächstes Umspannwerk: ${about}.` : ""}</p>
      <span class="storage-caveat">Ob dort noch Anschlusskapazität frei ist, weiß nur der Netzbetreiber.
        Speicherflächen werden oft höher verpachtet als Solarparks. Eine Zahl nennen wir erst, wenn wir sie mit echten Angeboten abgeglichen haben.</span>
    </section>`;
}

const LEASE_YEARS_DEFAULT = 25;
const BLOCK_TOTALS_MAX_HA = 50;   // larger blocks span many owners — a money total would mislead

/**
 * Lease estimate.  € per hectare and year leads (the number owners compare
 * offers on), the caveat sits right under it, the yearly total follows and
 * the contract-term sum is tucked away and labelled as nominal.
 * `totalLabel` = null hides the totals (blocks spanning many owners).
 */
function leaseBoxHtml(p, totalLabel) {
  const span = (n, format = "") =>
    `<span data-count="${n}"${format ? ` data-format="${format}"` : ""}>${format ? euro(n) : fmt(n)}</span>`;
  const totals = totalLabel ? `
      <span class="lease-total">≈ ${span(p.lease_low_total, "euro")} – ${span(p.lease_high_total, "euro")} pro Jahr ${totalLabel}</span>
      <details class="lease-years">
        <summary>Über die Laufzeit gerechnet</summary>
        <div class="calc-label">
          <label for="lease-years">Laufzeit</label>
          <output for="lease-years" class="lease-years-out">${LEASE_YEARS_DEFAULT} Jahre</output>
        </div>
        <input type="range" id="lease-years" min="20" max="30" step="1" value="${LEASE_YEARS_DEFAULT}" />
        <p class="lease-years-total"></p>
      </details>` : `
      <span class="lease-total">Eine Pachtsumme ergibt sich erst für Ihre eigene Fläche — wählen Sie dazu Ihr Flurstück.</span>`;
  return `
    <div class="lease-box">
      <span class="lease-label">Geschätzte Pacht</span>
      <span class="lease-value">${span(p.lease_low_eur_ha)} – ${span(p.lease_high_eur_ha)} € <small>pro Hektar und Jahr</small></span>
      <span class="lease-caveat">Grobe Schätzung — das echte Angebot hängt vor allem von freier Netzkapazität ab.</span>
      ${totals}
    </div>`;
}

/** Count-ups and the contract-length slider of a freshly rendered card. */
function wireLeaseBox(root, p) {
  animateCounts(root);
  const range = root.querySelector("#lease-years");
  if (!range) return;
  const out = root.querySelector(".lease-years-out");
  const total = root.querySelector(".lease-years-total");
  const update = () => {
    const years = Number(range.value);
    out.textContent = `${years} Jahre`;
    total.textContent = `≈ ${euro(p.lease_low_total * years)} – ${euro(p.lease_high_total * years)} ` +
                        `in ${years} Jahren (nominal, nicht abgezinst)`;
    updateRangeFill(range);
  };
  range.addEventListener("input", update);
  update();
}

/** Card header: score ring, title, subtitle and rating badge. */
function cardHeaderHtml(title, sub, score, rating, extraBadge = "") {
  const pts = Math.round(score * 100);
  return `
    <div class="parcel-header">
      <div class="parcel-title">
        <div class="score-ring ${rating}" style="--score:${score}" role="img" aria-label="Eignung ${pts} von 100 Punkten">
          <svg viewBox="0 0 64 64" aria-hidden="true"><circle class="track" cx="32" cy="32" r="26" /><circle class="value" cx="32" cy="32" r="26" /></svg>
          <b aria-hidden="true"><span data-count="${pts}">${pts}</span><small>Punkte</small></b>
        </div>
        <div>
          <h2>${title}</h2>
          <p class="parcel-sub">${sub}</p>
          <div class="badge-row">
            <span class="suitability-badge ${rating}">Eignung ${RATING_LABEL[rating]}</span>${extraBadge}
          </div>
        </div>
      </div>
    </div>`;
}

const DISCLAIMER = `<p class="parcel-disclaimer">Grobe Schätzung auf Basis öffentlicher Daten — kein Gutachten. Übliche Pachtverträge laufen 20–30 Jahre; das tatsächliche Angebot hängt u. a. von freier Netzkapazität, Gemeinde und Projektgröße ab.</p>`;

function parcelCardHtml(p) {
  const rating = ratingOf(p.parcel_score);
  const facts = factsHtml(p);
  if (!p.standalone) {
    facts.push(fact("warn", "Größe", `${fmt(p.area_ha, 1)} ha — unter 5 ha meist nur zusammen mit Nachbarflächen vermarktbar.`));
  }

  return `
    ${cardHeaderHtml(esc(p.name), `${fmt(p.area_ha, 1)} ha geeignete Fläche`, p.parcel_score, rating)}

    ${leaseBoxHtml(p, p.area_ha <= BLOCK_TOTALS_MAX_HA ? "für die gesamte Fläche" : null)}
    ${energyHtml(p.capacity_mwp)}

    <ul class="fact-list">${facts.join("")}</ul>

    ${DISCLAIMER}
    <div class="card-actions">
      <button type="button" class="cta-btn parcel-cta">Persönliche Einschätzung anfragen</button>
      <button type="button" class="btn btn-outline btn-block zoom-flst">Mein Flurstück in dieser Fläche wählen</button>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// Lead form — landowner requests offers from PV developers
// ---------------------------------------------------------------------------
function openLeadForm(feature = null, layer = null) {
  leadFlst = null;
  leadParcel = feature;
  leadCentre = layer ? layer.getBounds().getCenter() : null;

  if (feature) {
    const p = feature.properties;
    leadContext.textContent =
      `Anfrage für ${p.name} (${fmt(p.area_ha, 1)} ha, Eignung ${RATING_LABEL[ratingOf(p.parcel_score)]}). ` +
      "Wir schauen uns die Fläche persönlich an und melden uns bei Ihnen. An Projektierer geben wir nichts weiter, ohne Sie vorher zu fragen.";
  } else {
    leadContext.textContent =
      `Anfrage für das Gebiet im Umkreis von ${fmt(radiusKm)} km` +
      (lastAnalysis?.address ? ` um ${lastAnalysis.address}` : "") + ". " +
      "Wir schauen uns das Gebiet persönlich an und melden uns bei Ihnen. An Projektierer geben wir nichts weiter, ohne Sie vorher zu fragen.";
  }

  leadSection.classList.remove("hidden");
  leadSuccess.classList.add("hidden");
  leadCard.classList.remove("hidden");
  leadCard.scrollIntoView({ behavior: "smooth", block: "start" });
}

areaCtaBtn.addEventListener("click", () => openLeadForm(null));

/** Parcel data sent with the lead: the figures the user saw + geometry. */
function parcelPayload(feature) {
  const p = feature.properties;
  return {
    kind: "block",
    parcel_id: p.parcel_id,
    area_ha: p.area_ha,
    parcel_score: p.parcel_score,
    capacity_mwp: p.capacity_mwp,
    landuse_label: p.landuse_label,
    grid_km: p.grid_km,
    substation_name: p.substation_name,
    eeg_pct: p.eeg_pct,
    lease_low_eur_ha: p.lease_low_eur_ha,
    lease_high_eur_ha: p.lease_high_eur_ha,
    geometry: feature.geometry,
  };
}

$("lead-cancel").addEventListener("click", () => {
  leadCard.classList.add("hidden");
  (parcelCard.classList.contains("hidden") ? areaCtaBtn : parcelCard.querySelector(".parcel-cta"))?.focus();
});

leadForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideError();

  const name    = $("lead-name").value.trim();
  const email   = $("lead-email").value.trim();
  const phone   = $("lead-phone").value.trim();
  const role    = $("lead-role").value;
  const consent = $("lead-consent").checked;

  if (!name || !email) {
    showError("Bitte geben Sie Name und E-Mail an.");
    return;
  }
  if (!consent) {
    showError("Bitte bestätigen Sie die Einwilligung, damit wir Ihre Angaben speichern und uns bei Ihnen melden dürfen.");
    return;
  }

  const payload = {
    name,
    email,
    phone: phone || null,
    role,
    consent,
    address: lastAnalysis?.address ?? null,
    lat: leadCentre ? leadCentre.lat : lastAnalysis?.lat ?? null,
    lng: leadCentre ? leadCentre.lng : lastAnalysis?.lng ?? null,
    interest_type: "solar_farm",
    parcel: leadFlst ? flstPayload(leadFlst) : leadParcel ? parcelPayload(leadParcel) : null,
    website: $("lead-website").value || null,
  };

  leadSubmit.disabled    = true;
  leadSubmit.textContent = "Wird gesendet …";

  try {
    const res = await fetch(`${API_BASE}/api/leads/submit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      showError(
        res.status === 422
          ? "Bitte prüfen Sie Ihre Eingaben — ist die E-Mail-Adresse korrekt?"
          : `Serverfehler (${res.status})`
      );
      return;
    }

    const data = await res.json();
    leadSection.classList.add("hidden");
    leadSuccessMsg.textContent = data.message;
    leadSuccess.classList.remove("hidden");
    leadForm.reset();

  } catch (err) {
    showError("Der Server ist nicht erreichbar. Bitte versuchen Sie es erneut.");
  } finally {
    leadSubmit.disabled    = false;
    leadSubmit.textContent = "Einschätzung anfragen";
  }
});

// ---------------------------------------------------------------------------
// Landing page: scroll reveal and count-ups
// ---------------------------------------------------------------------------
const revealTargets = document.querySelectorAll(".reveal, .reveal-stagger");

function reveal(el) {
  el.classList.add("is-visible");
  animateCounts(el);
  setTimeout(() => el.classList.add("is-done"), 1300);   // hover without stagger delay
  if (el.id === "ba" || el.querySelector("#ba")) hintBeforeAfter();
}

if ("IntersectionObserver" in window && !REDUCED_MOTION) {
  const io = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      io.unobserve(entry.target);
      reveal(entry.target);
    }
  }, { threshold: 0.15, rootMargin: "0px 0px -40px 0px" });
  revealTargets.forEach((el) => io.observe(el));
} else {
  revealTargets.forEach((el) => el.classList.add("is-visible", "is-done"));
}

// Header over the hero photo: transparent at the top, solid once scrolled
const siteHeader = document.querySelector(".site-header");
const onScroll = () => siteHeader.classList.toggle("is-scrolled", window.scrollY > 40);
window.addEventListener("scroll", onScroll, { passive: true });
onScroll();

// ---------------------------------------------------------------------------
// Landing page: lease calculator — same rule of thumb as backend/services/lease.py
// ---------------------------------------------------------------------------
const LEASE = { base: 1500, eegBonus: 1500, gridBonus: 1000, spread: 0.2 };
// Average rent for agricultural land, Germany 2023 (Destatis, Agrarstrukturerhebung)
const FARM_RENT_EUR_HA = 357;
const round100 = (v) => Math.round(v / 100) * 100;

const calcForm  = $("calc");
const calcHa    = $("calc-ha");

function updateCalc() {
  const ha    = Number(calcHa.value);
  // The front page shows the typical case (grid nearby, no EEG corridor);
  // the Flurstück check finds the real grid distance and EEG status.
  const grid  = 1;
  const eeg   = 0;

  const mid  = LEASE.base + LEASE.eegBonus * eeg + LEASE.gridBonus * grid;
  const low  = round100(mid * (1 - LEASE.spread));
  const high = round100(mid * (1 + LEASE.spread));
  const lowYear  = round100(low * ha);
  const highYear = round100(high * ha);

  // The one number to compare offers on: € per hectare and year.
  // Totals follow, the 25-year sum last and labelled as nominal.
  $("calc-ha-out").textContent     = `${fmt(ha)} ha`;
  $("calc-farm").textContent       = euro(round100(FARM_RENT_EUR_HA * ha));
  $("calc-year").textContent       = `${fmt(lowYear)}–${euro(highYear)}`;
  $("calc-range").textContent      = `im Jahr für ${fmt(ha)} ha`;
  $("calc-total").textContent      = `${euro(lowYear * LEASE_YEARS_DEFAULT)} – ${euro(highYear * LEASE_YEARS_DEFAULT)}`;
  $("calc-mwp").textContent        = `${fmt(ha)} MWp`;
  // Pulse a figure only when its value actually changed
  for (const id of ["calc-farm", "calc-year"]) {
    const el = $(id);
    if (el.dataset.shown === el.textContent) continue;
    el.dataset.shown = el.textContent;
    el.classList.remove("bump");
    void el.offsetWidth;
    el.classList.add("bump");
  }
}

calcForm.addEventListener("input", updateCalc);
calcForm.addEventListener("change", updateCalc);
updateCalc();

// ---------------------------------------------------------------------------
// Landing page: the check on a real place — each factor shows its layer
// (layers built by backend/scripts/build_check_layers.py)
// ---------------------------------------------------------------------------
const checkMap = $("check-map");
const checkList = $("check-factors");
const checkButtons = [...checkList.querySelectorAll("button[data-layer]")];
const CHECK_STEP_MS = 5000;
let checkTimer = null;

function showLayer(name) {
  checkMap.dataset.active = name;
  checkMap.querySelectorAll("g[data-layer]").forEach((g) => g.classList.toggle("is-active", g.dataset.layer === name));
  for (const b of checkButtons) b.setAttribute("aria-pressed", String(b.dataset.layer === name));
}

function stopTour() {
  clearInterval(checkTimer);
  checkTimer = null;
  checkList.classList.remove("is-playing");
}

/** Step through the factors on its own until someone takes over. */
function startTour() {
  if (REDUCED_MOTION || checkTimer) return;
  checkList.style.setProperty("--step", `${CHECK_STEP_MS}ms`);
  checkList.classList.add("is-playing");
  checkTimer = setInterval(() => {
    const i = checkButtons.findIndex((b) => b.getAttribute("aria-pressed") === "true");
    const next = checkButtons[(i + 1) % checkButtons.length];
    showLayer(next.dataset.layer);
    // restart the progress line on the newly active factor
    checkList.classList.remove("is-playing");
    void checkList.offsetWidth;
    checkList.classList.add("is-playing");
  }, CHECK_STEP_MS);
}

for (const b of checkButtons) {
  b.addEventListener("click", () => { stopTour(); showLayer(b.dataset.layer); });
}

fetch("img/pruefung/ebenen.svg")
  .then((res) => (res.ok ? res.text() : Promise.reject(res.status)))
  .then((svg) => {
    checkMap.insertAdjacentHTML("beforeend", svg);
    checkMap.querySelector("svg").setAttribute("aria-hidden", "true");
    showLayer(checkButtons.find((b) => b.getAttribute("aria-pressed") === "true").dataset.layer);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(([entry]) => {
        if (!entry.isIntersecting) stopTour();
        else if (!checkList.dataset.touched) startTour();
      }, { threshold: 0.4 }).observe(checkMap);
    }
  })
  .catch(() => {});   // without the layers the photo and the list still read

// Once someone picks a factor, the tour stays off
checkList.addEventListener("click", () => { checkList.dataset.touched = "1"; });

// ---------------------------------------------------------------------------
// Landing page: photo scroller — drifts slowly right to left in an endless
// loop while in view; stops while someone looks (hover, focus, touch) and
// on the pause button; paddles step by one photo.  Reduced motion: still.
// ---------------------------------------------------------------------------
const scroller = $("lp-scroller");
const paddlePrev = $("lp-prev");
const paddleNext = $("lp-next");
const playBtn = $("lp-play");
const DRIFT_PX_PER_S = 30;
const looping = !REDUCED_MOTION;
const drift = { playing: looping, hold: false, inView: false, pos: 0, last: 0, frame: 0, ours: false };

// Endless loop: a second, inert copy of the photos follows the first
if (looping) {
  for (const li of [...scroller.children]) {
    const copy = li.cloneNode(true);
    copy.setAttribute("aria-hidden", "true");
    copy.inert = true;
    copy.querySelectorAll("img").forEach((img) => { img.alt = ""; });
    scroller.append(copy);
  }
  scroller.style.scrollSnapType = "none";
  scroller.classList.add("is-looping");
  playBtn.hidden = false;
}
const loopWidth = () => {
  const n = scroller.children.length / 2;
  return scroller.children[n].offsetLeft - scroller.children[0].offsetLeft;
};

function stepScroller(dir) {
  const item = scroller.querySelector("li");
  const gap = parseFloat(getComputedStyle(scroller).columnGap) || 0;
  if (looping && dir < 0 && scroller.scrollLeft < item.offsetWidth) {
    scroller.scrollLeft += loopWidth();                 // jump into the copy, then step back
  }
  scroller.scrollBy({ left: dir * (item.offsetWidth + gap), behavior: REDUCED_MOTION ? "auto" : "smooth" });
}

function updatePaddles() {
  if (looping) return;                                  // an endless strip has no ends
  const max = scroller.scrollWidth - scroller.clientWidth - 2;
  paddlePrev.disabled = scroller.scrollLeft <= 2;
  paddleNext.disabled = scroller.scrollLeft >= max;
}

function setPlaying(on) {
  drift.playing = on;
  playBtn.setAttribute("aria-pressed", String(!on));
  playBtn.setAttribute("aria-label", on ? "Fotos anhalten" : "Fotos abspielen");
  playBtn.classList.toggle("is-paused", !on);
  tickDrift.start();
}

function tickDrift(now) {
  const dt = drift.last ? Math.min(0.05, (now - drift.last) / 1000) : 0;
  drift.last = now;
  if (!(drift.playing && !drift.hold && drift.inView)) { drift.frame = 0; drift.last = 0; return; }
  drift.pos += DRIFT_PX_PER_S * dt;
  const w = loopWidth();
  if (drift.pos >= w) drift.pos -= w;
  drift.ours = true;
  scroller.scrollLeft = drift.pos;
  drift.frame = requestAnimationFrame(tickDrift);
}
tickDrift.start = () => {
  if (!drift.frame && drift.playing && !drift.hold && drift.inView) {
    drift.pos = scroller.scrollLeft;
    drift.frame = requestAnimationFrame(tickDrift);
  }
};

paddlePrev.addEventListener("click", () => { setPlaying(false); stepScroller(-1); });
paddleNext.addEventListener("click", () => { setPlaying(false); stepScroller(1); });
playBtn.addEventListener("click", () => setPlaying(!drift.playing));
scroller.addEventListener("scroll", () => {
  if (drift.ours) { drift.ours = false; } else { drift.pos = scroller.scrollLeft; }   // someone scrolled by hand
  updatePaddles();
}, { passive: true });
window.addEventListener("resize", updatePaddles);
updatePaddles();

if (looping) {
  const hold = (on) => { drift.hold = on; tickDrift.start(); };
  scroller.addEventListener("mouseenter", () => hold(true));
  scroller.addEventListener("mouseleave", () => hold(false));
  scroller.addEventListener("focusin", () => hold(true));
  scroller.addEventListener("focusout", () => hold(false));
  scroller.addEventListener("touchstart", () => setPlaying(false), { passive: true });   // swiping takes over
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(([entry]) => { drift.inView = entry.isIntersecting; tickDrift.start(); },
      { threshold: 0.2 }).observe(scroller);
  }
}

// ---------------------------------------------------------------------------
// Landing page: before / after slider
// ---------------------------------------------------------------------------
const ba = $("ba");
const baRange = $("ba-range");

function setBeforeAfter(pct) {
  pct = Math.min(100, Math.max(0, pct));
  ba.style.setProperty("--pos", `${pct}%`);
  baRange.value = Math.round(pct);
  ba.classList.remove("is-hinting");
}

// Keyboard (arrow keys) and screen readers
baRange.addEventListener("input", () => setBeforeAfter(Number(baRange.value)));

// Grab anywhere in the image and drag — mouse, pen and touch
function pointerToPct(e) {
  const rect = ba.getBoundingClientRect();
  return ((e.clientX - rect.left) / rect.width) * 100;
}

ba.addEventListener("pointerdown", (e) => {
  if (e.button !== 0) return;
  ba.setPointerCapture(e.pointerId);
  ba.classList.add("is-dragging");
  setBeforeAfter(pointerToPct(e));
  e.preventDefault();                // no text/image selection while dragging
});
ba.addEventListener("pointermove", (e) => {
  if (ba.classList.contains("is-dragging")) setBeforeAfter(pointerToPct(e));
});
for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
  ba.addEventListener(type, () => ba.classList.remove("is-dragging"));
}

/** Nudge the handle once so people notice they can drag it. */
function hintBeforeAfter() {
  if (REDUCED_MOTION) return;
  ba.classList.add("is-hinting");
  setTimeout(() => ba.classList.remove("is-hinting"), 3000);
}

// ---------------------------------------------------------------------------
// Landing page: the route from field to grid — a line in the left margin
// that draws itself while scrolling, through one station per section,
// and ends at the closing "Fläche prüfen" button.  Wide screens only.
// ---------------------------------------------------------------------------
const route = {
  svg: null, base: null, live: null, stations: [], samples: [], length: 0,
};
const ROUTE_MIN_WIDTH = 1100;
const SVG_NS = "http://www.w3.org/2000/svg";

function buildRoute() {
  const landingEl = $("landing");
  if (!route.svg) {
    route.svg = document.createElementNS(SVG_NS, "svg");
    route.svg.classList.add("lp-route");
    route.svg.setAttribute("aria-hidden", "true");
    route.base = document.createElementNS(SVG_NS, "path");
    route.base.classList.add("lp-route-base");
    route.live = document.createElementNS(SVG_NS, "path");
    route.live.classList.add("lp-route-live");
    route.svg.append(route.base, route.live);
    landingEl.prepend(route.svg);
  }
  route.svg.querySelectorAll("circle").forEach((c) => c.remove());
  route.stations = [];
  if (window.innerWidth < ROUTE_MIN_WIDTH || landingEl.hidden) { route.svg.style.display = "none"; return; }
  route.svg.style.display = "";

  const top = landingEl.getBoundingClientRect().top + window.scrollY;
  const at = (el, fy = 0) => {
    const r = el.getBoundingClientRect();
    return { x: r.left, y: r.top + window.scrollY - top + r.height * fy, w: r.width, h: r.height };
  };
  // The free margin ends where the leftmost text on the page starts (measured
  // on the text itself, so right-aligned credits don't count); the line and
  // its swings stay left of it.  Photos cover the line instead (z-index).
  let textLeft = window.innerWidth;
  const range = document.createRange();
  for (const el of landingEl.querySelectorAll("h2, h3, p, li, dt, dd, figcaption, label, summary, output, .lp-btn")) {
    if (el.closest(".lp-hero, .lp-scroller") || !el.offsetParent) continue;
    range.selectNodeContents(el);
    const r = range.getBoundingClientRect();
    if (r.width && r.left < textLeft) textLeft = r.left;
  }
  const maxX = Math.max(24, textLeft - 14);
  const gutter = Math.max(12, (12 + maxX) / 2);

  const search = at(document.querySelector(".lp-search"));
  const cta = at($("bottom-cta"), 0.5);
  const sections = ["#pacht", ".lp-ba-figure", "#pruefung", "#galerie", "#faq"]
    .map((sel) => document.querySelector(sel)).filter(Boolean)
    .map((el) => ({ x: gutter, y: at(el).y + 120 }));
  const pts = [
    { x: search.x + 28, y: search.y + search.h + 64 },
    ...sections,
    { x: gutter, y: cta.y - 90 },
    { x: cta.x - 18, y: cta.y },
  ];

  // Meander like a field path: bends spread evenly down the whole page,
  // with slightly varying spacing (380–620 px) and swing (45–100 % of the
  // free margin), alternating sides.  The variation is fixed (seeded), so the
  // path looks the same on every visit.  Stations are placed onto the path
  // afterwards instead of bending it.
  // Room to both sides of the axis; a little held back because the smooth
  // curve overshoots its points slightly
  const amp = Math.max(4, Math.min(56, (maxX - gutter) * 0.8, (gutter - 16) * 0.8));
  const seeded = (i) => { const v = Math.sin(i * 12.9898 + 4.1414) * 43758.5453; return v - Math.floor(v); };
  const start = pts[0], approach = pts[pts.length - 2], end = pts[pts.length - 1];
  const way = [start];
  let y = start.y + 260, side = 1, n = 0;
  while (y < approach.y - 220) {
    way.push({ x: gutter + side * amp * (0.45 + 0.55 * seeded(n)), y });
    y += 380 + 240 * seeded(n + 50);
    side = -side;
    n++;
  }
  way.push(approach, end);
  // One smooth curve through all points (Catmull-Rom as cubic Béziers)
  let d = `M${way[0].x},${way[0].y}`;
  for (let i = 0; i < way.length - 1; i++) {
    const p0 = way[i - 1] || way[i], p1 = way[i], p2 = way[i + 1], p3 = way[i + 2] || p2;
    // Control points never left of the viewport edge (the turn towards the
    // closing button would otherwise swing the curve before it out of view)
    const c1 = { x: Math.max(14, p1.x + (p2.x - p0.x) / 6), y: p1.y + (p2.y - p0.y) / 6 };
    const c2 = { x: Math.max(14, p2.x - (p3.x - p1.x) / 6), y: p2.y - (p3.y - p1.y) / 6 };
    d += ` C${c1.x.toFixed(1)},${c1.y.toFixed(1)} ${c2.x.toFixed(1)},${c2.y.toFixed(1)} ${p2.x.toFixed(1)},${p2.y.toFixed(1)}`;
  }
  route.svg.setAttribute("width", window.innerWidth);
  route.svg.setAttribute("height", landingEl.scrollHeight);
  route.base.setAttribute("d", d);
  route.live.setAttribute("d", d);
  route.length = route.live.getTotalLength();
  route.live.style.strokeDasharray = `${route.length}`;

  // Arc length → height, to map the scroll position onto the path
  route.samples = [];
  for (let l = 0; l <= route.length; l += 12) route.samples.push([l, route.live.getPointAtLength(l).y]);

  // Stations sit on the path at each section's height (the start lies under
  // the hero photo: the line comes out of the field)
  const onPath = (yy) => {
    const hit = route.samples.find(([, sy]) => sy >= yy);
    return route.live.getPointAtLength(hit ? hit[0] : route.length);
  };
  for (const p of pts.slice(1, -1).map((q) => onPath(q.y))) {
    const c = document.createElementNS(SVG_NS, "circle");
    c.setAttribute("cx", p.x); c.setAttribute("cy", p.y); c.setAttribute("r", 6);
    c.classList.add("lp-route-stop");
    route.svg.append(c);
    route.stations.push({ el: c, y: p.y });
  }
  drawRoute();
}

let routeDrawn = 0;      // length drawn now; eases toward the scroll target
let routeFrame = 0;

function routeTarget() {
  const landingTop = $("landing").getBoundingClientRect().top + window.scrollY;
  const y = REDUCED_MOTION ? Infinity : window.scrollY - landingTop + window.innerHeight * 0.62;
  const hit = route.samples.find(([, sy]) => sy > y);
  return { length: hit ? hit[0] : route.length, y };
}

function drawRoute() {
  if (!route.length || route.svg.style.display === "none") return;
  const target = routeTarget();
  // Glide instead of jumping with every scroll event
  routeDrawn += (target.length - routeDrawn) * (REDUCED_MOTION ? 1 : 0.18);
  if (Math.abs(target.length - routeDrawn) < 0.5) routeDrawn = target.length;
  route.live.style.strokeDashoffset = `${route.length - routeDrawn}`;
  const reachedY = route.live.getPointAtLength(routeDrawn).y;
  for (const s of route.stations) s.el.classList.toggle("is-reached", s.y <= reachedY + 1);
  if (routeDrawn !== target.length) routeFrame = requestAnimationFrame(drawRoute);
}

window.addEventListener("scroll", () => {
  cancelAnimationFrame(routeFrame);
  routeFrame = requestAnimationFrame(drawRoute);
}, { passive: true });
let routeResize = 0;
const rebuildRoute = () => { clearTimeout(routeResize); routeResize = setTimeout(buildRoute, 150); };
window.addEventListener("resize", rebuildRoute);
window.addEventListener("load", buildRoute);
if ("ResizeObserver" in window) new ResizeObserver(rebuildRoute).observe($("landing"));

// ---------------------------------------------------------------------------
// Start: deep link to the map view (#karte) opens the app directly
// ---------------------------------------------------------------------------
if (!openSharedSelection() && location.hash === APP_HASH) enterApp();
