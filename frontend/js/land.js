/**
 * SolarCheck — Flächencheck für Freiflächen-PV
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
const mapHint     = $("map-hint");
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
for (const id of ["nav-cta", "bottom-cta"]) {
  $(id).addEventListener("click", () => setTimeout(() => $("hero-address").focus(), 400));
}

// ---------------------------------------------------------------------------
// Map (created on first entry into the app view)
// ---------------------------------------------------------------------------
let map = null;
let centreMarker = null;
let searchCircle = null;
let parcelsLayer = null;
let corridorLayer = null;
let substationsLayer = null;

function ensureMap() {
  if (map) return;

  // Double-click zoom is disabled: its first click would move the search
  // centre and wipe the results.  Zoom with the wheel or +/− instead.
  map = L.map("map", { doubleClickZoom: false, zoomControl: false }).setView(GERMANY_CENTER, 6);
  L.control.zoom({ position: "topright" }).addTo(map);

  // Satellite image + labels/roads for orientation (Esri; check licence
  // terms before commercial launch)
  const esri = "https://server.arcgisonline.com/ArcGIS/rest/services";
  L.tileLayer(`${esri}/World_Imagery/MapServer/tile/{z}/{y}/{x}`, {
    maxZoom: 19,
    maxNativeZoom: 18,
    attribution: "Luftbild &copy; Esri, Maxar, Earthstar Geographics",
  }).addTo(map);
  L.tileLayer(`${esri}/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}`, {
    maxZoom: 19, maxNativeZoom: 18, opacity: 0.55,
  }).addTo(map);
  L.tileLayer(`${esri}/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}`, {
    maxZoom: 19, maxNativeZoom: 18,
  }).addTo(map);

  map.on("click", (e) => {
    clearResults();
    inputAddr.value = "";   // the searched address no longer matches the centre
    setCentre(e.latlng.lat, e.latlng.lng, { fit: false });
    mapHint.textContent = "Mittelpunkt gesetzt — klicken Sie auf „Flächen prüfen“.";
  });

  addLegend();
}

/** Set the analysis centre: updates inputs, marker and radius preview. */
function setCentre(lat, lng, { fit = true } = {}) {
  inputLat.value = lat.toFixed(5);
  inputLng.value = lng.toFixed(5);
  drawSearchArea(lat, lng);
  if (fit) map.fitBounds(searchCircle.getBounds(), { padding: [30, 30] });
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
    }).addTo(map);
    centreMarker = L.circleMarker([lat, lng], {
      radius:      7,
      color:       "#1F3D2B",
      fillColor:   "#E9B949",
      fillOpacity: 1,
      weight:      3,
    })
      .bindTooltip("Mittelpunkt", { direction: "top", offset: [0, -8] })
      .addTo(map);
  } else {
    searchCircle.setLatLng([lat, lng]).setRadius(radiusM);
    centreMarker.setLatLng([lat, lng]);
  }
}

/** Remove results of a previous analysis (they no longer match the centre). */
function clearResults() {
  if (map) {
    for (const layer of [parcelsLayer, corridorLayer, substationsLayer]) {
      if (layer) map.removeLayer(layer);
    }
  }
  parcelsLayer = corridorLayer = substationsLayer = null;
  selectedLayer = null;
  parcelCard.classList.add("hidden");
  leadCard.classList.add("hidden");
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
for (const chip of radiusChips) {
  chip.addEventListener("click", () => {
    radiusKm = Number(chip.dataset.km);
    for (const c of radiusChips) c.setAttribute("aria-checked", String(c === chip));
    onManualCoords();
    if (searchCircle) map.fitBounds(searchCircle.getBounds(), { padding: [30, 30] });
  });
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

/** An address was chosen anywhere: go to the map and analyse right away. */
function pickAddress(lat, lng, label) {
  enterApp();
  inputAddr.value = label;
  hideError();
  clearResults();
  setCentre(lat, lng);
  runAnalysis();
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

async function runAnalysis() {
  hideError();

  const lat = parseFloat(inputLat.value);
  const lng = parseFloat(inputLng.value);
  if (isNaN(lat) || isNaN(lng) || lat < -90 || lat > 90 || lng < -180 || lng > 180) {
    showError("Bitte suchen Sie eine Adresse oder klicken Sie auf die Karte.");
    return;
  }

  btnAnalyze.disabled    = true;
  btnAnalyze.textContent = radiusKm > 20
    ? "Großes Gebiet — dauert bis zu 30 Sekunden …"
    : "Flächen werden geprüft …";
  mapWrap.classList.add("is-loading");

  try {
    const res = await fetch(`${API_BASE}/api/analysis/suitability`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lat, lng, radius_km: radiusKm }),
    });

    if (!res.ok) {
      const errBody = await res.json().catch(() => null);
      showError(typeof errBody?.detail === "string" ? errBody.detail : `Serverfehler (${res.status})`);
      return;
    }

    renderResults(await res.json());

  } catch (err) {
    showError("Der Server ist nicht erreichbar. Läuft das Backend?");
  } finally {
    btnAnalyze.disabled    = false;
    btnAnalyze.textContent = "Flächen prüfen";
    mapWrap.classList.remove("is-loading");
  }
}

// ---------------------------------------------------------------------------
// Area summary
// ---------------------------------------------------------------------------
function renderResults(data) {
  clearResults();

  rHeading.textContent = `Gebiet · ${fmt(data.radius_km)} km Umkreis`;
  rAreaHa.textContent  = fmt(data.suitable_area_ha);
  rPct.textContent     = fmt(data.usable_land_pct) + " %";
  rParcels.textContent = fmt(data.n_parcels);
  rScore.textContent   = fmt(data.overall_score, 2);
  rRating.textContent  = `Eignung ${RATING_LABEL[data.rating] || data.rating}`;
  rRating.className    = "suitability-badge " + data.rating;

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
          `<span class="suitability-badge exclusion">Ausschluss</span>` +
        `</div>` +
        `<p class="factor-comment">${esc(f.comment)}</p>`;
    } else {
      li.innerHTML =
        `<div class="factor-header">` +
          `<span class="factor-name">${esc(f.name)}</span>` +
          `<span class="suitability-badge ${cls}">` +
            (kind === "info" ? `Info · ${fmt(f.score * 100)} %` : fmt(f.score, 2)) +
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
  renderLayers(data);

  mapHint.textContent = data.n_parcels > 0
    ? `${fmt(data.n_parcels)} geeignete Flächen gefunden. Klicken Sie auf eine Fläche, um die geschätzte Pacht zu sehen.`
    : "In diesem Umkreis wurden keine geeigneten Flächen gefunden — versuchen Sie einen größeren Umkreis.";
}

// ---------------------------------------------------------------------------
// Map layers
// ---------------------------------------------------------------------------
function parcelStyle(feature) {
  const c = COLOR[ratingOf(feature.properties.parcel_score || 0)];
  return { color: c, fillColor: c, fillOpacity: 0.32, weight: 2, opacity: 0.95 };
}

const SELECTED_STYLE = { color: "#FFFFFF", weight: 4, opacity: 1, fillOpacity: 0.5 };

function renderLayers(data) {
  drawSearchArea(data.lat, data.lng);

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
    parcelsLayer = L.geoJSON(data.parcels_geojson, {
      style: parcelStyle,
      onEachFeature: (feature, layer) => {
        const p = feature.properties;
        layer.bindTooltip(
          `Fläche ${p.parcel_id + 1} · ${fmt(p.area_ha, 1)} ha · ` +
          `${fmt(p.lease_low_eur_ha)}–${fmt(p.lease_high_eur_ha)} €/ha`,
          { sticky: true }
        );
        layer.on("click", (e) => {
          L.DomEvent.stopPropagation(e);   // don't move the search centre
          selectParcel(feature, layer);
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
        icon: L.divIcon({ className: "", html: '<div class="substation-icon">⚡</div>', iconSize: [24, 24] }),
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

  map.fitBounds(searchCircle.getBounds(), { padding: [30, 30] });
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
      '<i style="background:#FFFDF8;border:2px solid #C9A227;border-radius:50%"></i> Umspannwerk';
    return div;
  };
  legend.addTo(map);
}

// ---------------------------------------------------------------------------
// Parcel detail card
// ---------------------------------------------------------------------------
function selectParcel(feature, layer) {
  if (selectedLayer && parcelsLayer) parcelsLayer.resetStyle(selectedLayer);
  selectedLayer = layer;
  layer.setStyle(SELECTED_STYLE);
  layer.bringToFront();

  leadCard.classList.add("hidden");
  parcelCard.innerHTML = parcelCardHtml(feature.properties);
  parcelCard.classList.remove("hidden");
  parcelCard.querySelector(".parcel-cta").addEventListener("click", () => openLeadForm(feature, layer));
  parcelCard.scrollIntoView({ behavior: "smooth", block: "start" });
}

/** One row of the fact list: status is "good" | "ok" | "warn" | "neutral". */
function fact(status, title, text) {
  const icon = { good: "✓", ok: "●", warn: "!", neutral: "–" }[status];
  return `<li class="fact fact--${status}"><span class="fact-icon">${icon}</span>` +
         `<div><strong>${title}</strong><br><span>${text}</span></div></li>`;
}

function parcelCardHtml(p) {
  const rating = ratingOf(p.parcel_score);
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

  // EEG corridor
  if (p.eeg_pct >= 50) {
    facts.push(fact("good", "EEG-Förderung", `${fmt(p.eeg_pct)} % liegen im 500-m-Korridor an Autobahn oder Bahn — Teilnahme an EEG-Ausschreibungen möglich.`));
  } else if (p.eeg_pct > 0) {
    facts.push(fact("ok", "EEG-Förderung", `${fmt(p.eeg_pct)} % liegen im 500-m-Korridor an Autobahn oder Bahn.`));
  } else {
    facts.push(fact("neutral", "EEG-Förderung", "Außerhalb des EEG-Korridors — Vermarktung über Direktliefervertrag (PPA) oder als benachteiligtes Gebiet, je nach Bundesland."));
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

  // Land use + size
  facts.push(fact("neutral", "Nutzung", esc(p.landuse_label || "Landwirtschaft")));
  if (!p.standalone) {
    facts.push(fact("warn", "Größe", `${fmt(p.area_ha, 1)} ha — unter 5 ha meist nur zusammen mit Nachbarflächen vermarktbar.`));
  }

  // Energy estimate
  let energy = "";
  if (lastAnalysis?.yieldKwhPerKwp && p.capacity_mwp) {
    const mwh = p.capacity_mwp * lastAnalysis.yieldKwhPerKwp;   // MWp × kWh/kWp = MWh
    const households = (mwh * 1000) / HOUSEHOLD_KWH;
    energy =
      `<p class="parcel-energy">Ein Solarpark hier könnte ca. <strong>${fmt(p.capacity_mwp, 1)} MWp</strong> leisten ` +
      `und rund <strong>${fmt(mwh / 1000, 1)} GWh Strom pro Jahr</strong> erzeugen — ` +
      `genug für etwa ${fmt(Math.round(households / 100) * 100)} Haushalte.</p>`;
  }

  return `
    <div class="parcel-header">
      <div>
        <h2>Fläche ${p.parcel_id + 1}</h2>
        <p class="parcel-sub">${fmt(p.area_ha, 1)} ha · ${esc(p.landuse_label || "")}</p>
      </div>
      <span class="suitability-badge ${rating}">Eignung ${RATING_LABEL[rating]}</span>
    </div>

    <div class="lease-box">
      <span class="lease-label">Geschätzte Pacht</span>
      <span class="lease-value">${fmt(p.lease_low_eur_ha)} – ${fmt(p.lease_high_eur_ha)} € <small>pro Hektar und Jahr</small></span>
      <span class="lease-total">≈ ${euro(p.lease_low_total)} – ${euro(p.lease_high_total)} pro Jahr für die gesamte Fläche</span>
    </div>

    ${energy}

    <ul class="fact-list">${facts.join("")}</ul>

    <button type="button" class="cta-btn parcel-cta">Kostenlose Angebote für diese Fläche anfragen</button>
    <p class="parcel-disclaimer">Grobe Schätzung auf Basis öffentlicher Daten — kein Gutachten. Übliche Pachtverträge laufen 20–30 Jahre; das tatsächliche Angebot hängt u. a. von freier Netzkapazität, Gemeinde und Projektgröße ab.</p>
  `;
}

// ---------------------------------------------------------------------------
// Lead form — landowner requests offers from PV developers
// ---------------------------------------------------------------------------
function openLeadForm(feature = null, layer = null) {
  leadParcel = feature;
  leadCentre = layer ? layer.getBounds().getCenter() : null;

  if (feature) {
    const p = feature.properties;
    leadContext.textContent =
      `Anfrage für Fläche ${p.parcel_id + 1} (${fmt(p.area_ha, 1)} ha, Eignung ${RATING_LABEL[ratingOf(p.parcel_score)]}). ` +
      `Wir leiten Ihre Anfrage mit den Flächendaten an passende Projektierer weiter.`;
  } else {
    leadContext.textContent =
      `Anfrage für das Gebiet im Umkreis von ${fmt(radiusKm)} km` +
      (lastAnalysis?.address ? ` um ${lastAnalysis.address}` : "") + ".";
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
    showError("Bitte bestätigen Sie die Einwilligung zur Weitergabe Ihrer Anfrage.");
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
    parcel: leadParcel ? parcelPayload(leadParcel) : null,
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
    leadSubmit.textContent = "Anfrage absenden";
  }
});

// ---------------------------------------------------------------------------
// Start: deep link to the map view (#karte) opens the app directly
// ---------------------------------------------------------------------------
if (location.hash === APP_HASH) enterApp();
