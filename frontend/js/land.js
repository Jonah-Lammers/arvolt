/**
 * SolarCheck — Flächencheck für Freiflächen-PV
 *
 * 1. Location by address search or map click, radius from the select
 * 2. POST /api/analysis/suitability → scored parcels on the map
 * 3. Click a parcel → detail card with lease estimate and key facts
 * 4. Request offers for that parcel (or the whole area) → /api/leads/submit
 *
 * No frameworks, no build step.
 */

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------
const API_BASE = "";
const GERMANY_CENTER = [51.16, 10.45];
const HOUSEHOLD_KWH = 3_500;            // average German household consumption

const RATING_LABEL = { high: "hoch", medium: "mittel", low: "gering" };

// ---------------------------------------------------------------------------
// DOM refs
// ---------------------------------------------------------------------------
const form        = document.getElementById("land-form");
const btnAnalyze  = document.getElementById("analyze-btn");
const searchForm  = document.getElementById("search-form");
const btnSearch   = document.getElementById("search-btn");
const inputAddr   = document.getElementById("address");
const inputLat    = document.getElementById("lat");
const inputLng    = document.getElementById("lng");
const inputRadius = document.getElementById("radius");
const mapHint     = document.getElementById("map-hint");
const resultsCard = document.getElementById("results");
const errorBanner = document.getElementById("error");
const parcelCard  = document.getElementById("parcel-card");

const rHeading    = document.getElementById("r-heading");
const rAreaHa     = document.getElementById("r-area-ha");
const rPct        = document.getElementById("r-pct");
const rParcels    = document.getElementById("r-parcels");
const rScore      = document.getElementById("r-score");
const rRating     = document.getElementById("r-rating");
const factorsList = document.getElementById("factors-list");
const areaCtaBtn  = document.getElementById("area-cta-btn");

const leadCard       = document.getElementById("lead-card");
const leadSection    = document.getElementById("lead-section");
const leadContext    = document.getElementById("lead-context");
const leadForm       = document.getElementById("lead-form");
const leadSubmit     = document.getElementById("lead-submit-btn");
const leadSuccess    = document.getElementById("lead-success");
const leadSuccessMsg = document.getElementById("lead-success-msg");

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
let lastAnalysis   = null;   // { lat, lng, address, yield } of the last analysis
let selectedLayer  = null;   // Leaflet layer of the selected parcel
let leadParcel     = null;   // feature the lead form refers to (null = whole area)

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

function currentRadiusKm() {
  return parseFloat(inputRadius.value) || 5;
}

// ---------------------------------------------------------------------------
// Map (created once on page load)
// ---------------------------------------------------------------------------
// Double-click zoom is disabled: its first click would move the search
// centre and wipe the results.  Zoom with the wheel or +/− instead.
const map = L.map("map", { doubleClickZoom: false }).setView(GERMANY_CENTER, 6);

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  attribution:
    '&copy; <a href="https://openstreetmap.org/copyright">OpenStreetMap</a>',
  maxZoom: 18,
}).addTo(map);

let centreMarker = null;
let searchCircle = null;
let parcelsLayer = null;
let corridorLayer = null;
let substationsLayer = null;

/** Set the analysis centre: updates inputs, marker and radius preview. */
function setCentre(lat, lng, { fit = true } = {}) {
  inputLat.value = lat.toFixed(5);
  inputLng.value = lng.toFixed(5);
  drawSearchArea(lat, lng);
  if (fit) map.fitBounds(searchCircle.getBounds(), { padding: [30, 30] });
}

function drawSearchArea(lat, lng) {
  const radiusM = currentRadiusKm() * 1000;

  if (!searchCircle) {
    searchCircle = L.circle([lat, lng], {
      radius:      radiusM,
      color:       "#0d9488",
      fillColor:   "#0d9488",
      fillOpacity: 0.04,
      weight:      2,
      dashArray:   "6 4",
      interactive: false,
    }).addTo(map);
    centreMarker = L.circleMarker([lat, lng], {
      radius:      5,
      color:       "#0d9488",
      fillColor:   "#0d9488",
      fillOpacity: 1,
      weight:      2,
    })
      .bindTooltip("Mittelpunkt", { direction: "top", offset: [0, -6] })
      .addTo(map);
  } else {
    searchCircle.setLatLng([lat, lng]).setRadius(radiusM);
    centreMarker.setLatLng([lat, lng]);
  }
}

/** Remove results of a previous analysis (they no longer match the centre). */
function clearResults() {
  for (const layer of [parcelsLayer, corridorLayer, substationsLayer]) {
    if (layer) map.removeLayer(layer);
  }
  parcelsLayer = corridorLayer = substationsLayer = null;
  selectedLayer = null;
  parcelCard.classList.add("hidden");
  leadCard.classList.add("hidden");
}

map.on("click", (e) => {
  clearResults();
  inputAddr.value = "";   // the searched address no longer matches the centre
  setCentre(e.latlng.lat, e.latlng.lng, { fit: false });
});

function onManualCoords() {
  const lat = parseFloat(inputLat.value);
  const lng = parseFloat(inputLng.value);
  if (!isNaN(lat) && !isNaN(lng)) drawSearchArea(lat, lng);
}

inputLat.addEventListener("change", onManualCoords);
inputLng.addEventListener("change", onManualCoords);
inputRadius.addEventListener("change", onManualCoords);

// ---------------------------------------------------------------------------
// Address suggestions (search-as-you-type via /api/geocode/suggest)
// ---------------------------------------------------------------------------
const suggestList = document.getElementById("suggestions");
let suggestions = [];          // items currently in the list
let suggestionsFor = null;     // query the current items belong to
let activeIndex = -1;          // highlighted item (keyboard / hover)
let suggestTimer = null;
let suggestController = null;

function closeSuggestions() {
  suggestList.classList.add("hidden");
  delete suggestList.dataset.hint;
  inputAddr.setAttribute("aria-expanded", "false");
  inputAddr.removeAttribute("aria-activedescendant");
  activeIndex = -1;
}

function renderSuggestions() {
  suggestList.innerHTML = "";
  suggestions.forEach((item, i) => {
    const li = document.createElement("li");
    li.id = `suggestion-${i}`;
    li.className = "suggestion";
    li.setAttribute("role", "option");
    li.setAttribute("aria-selected", i === activeIndex ? "true" : "false");
    li.innerHTML =
      `<span class="suggestion-label">${esc(item.label)}</span>` +
      (item.detail ? `<span class="suggestion-detail">${esc(item.detail)}</span>` : "");
    // mousedown fires before the input loses focus (click would be too late)
    li.addEventListener("mousedown", (e) => {
      e.preventDefault();
      chooseSuggestion(i);
    });
    suggestList.appendChild(li);
  });

  const open = suggestions.length > 0;
  suggestList.classList.toggle("hidden", !open);
  inputAddr.setAttribute("aria-expanded", String(open));
  if (activeIndex >= 0) inputAddr.setAttribute("aria-activedescendant", `suggestion-${activeIndex}`);
  else inputAddr.removeAttribute("aria-activedescendant");
}

function chooseSuggestion(i) {
  const item = suggestions[i];
  if (!item) return;
  inputAddr.value = item.detail ? `${item.label}, ${item.detail}` : item.label;
  suggestions = [];
  closeSuggestions();
  hideError();
  clearResults();
  setCentre(item.lat, item.lng);
}

async function fetchSuggestions(q) {
  suggestController?.abort();
  suggestController = new AbortController();
  try {
    const res = await fetch(
      `${API_BASE}/api/geocode/suggest?q=${encodeURIComponent(q)}`,
      { signal: suggestController.signal },
    );
    if (!res.ok) return;
    const data = await res.json();
    if (inputAddr.value.trim() !== q) return;     // user kept typing
    suggestions = data.suggestions;
    suggestionsFor = q;
    activeIndex = -1;
    renderSuggestions();
  } catch (err) {
    // Aborted or offline — pressing Enter still works via /api/geocode
  }
}

inputAddr.addEventListener("input", () => {
  clearTimeout(suggestTimer);
  delete suggestList.dataset.hint;
  const q = inputAddr.value.trim();
  if (q.length < 3) {
    suggestions = [];
    closeSuggestions();
    return;
  }
  suggestTimer = setTimeout(() => fetchSuggestions(q), 250);
});

inputAddr.addEventListener("keydown", (e) => {
  if (suggestList.classList.contains("hidden")) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const step = e.key === "ArrowDown" ? 1 : -1;
    activeIndex = (activeIndex + step + suggestions.length) % suggestions.length;
    renderSuggestions();
    document.getElementById(`suggestion-${activeIndex}`)?.scrollIntoView({ block: "nearest" });
  } else if (e.key === "Escape") {
    closeSuggestions();
  }
  // Enter submits the form — handled below
});

inputAddr.addEventListener("blur", closeSuggestions);
inputAddr.addEventListener("focus", () => {
  if (suggestions.length) renderSuggestions();
});

// ---------------------------------------------------------------------------
// Address search (Enter / "Suchen")
// ---------------------------------------------------------------------------
searchForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideError();

  const q = inputAddr.value.trim();
  if (q.length < 3) {
    showError("Bitte geben Sie mindestens 3 Zeichen ein.");
    return;
  }

  // Enter pressed before the suggestions arrived — fetch them first, so a
  // fast typist doesn't silently get the first nationwide match
  if (suggestionsFor !== q) {
    clearTimeout(suggestTimer);
    btnSearch.disabled = true;
    await fetchSuggestions(q);
    btnSearch.disabled = false;
  }

  // Suggestions open: take the highlighted one, or the only one.  With
  // several unhighlighted matches ("Lindenstraße 27" exists in many
  // towns) don't guess — ask the user to pick.
  if (!suggestList.classList.contains("hidden") && suggestions.length) {
    if (activeIndex >= 0 || suggestions.length === 1) {
      chooseSuggestion(Math.max(activeIndex, 0));
    } else {
      // Shown right above the choices, where the user is looking
      suggestList.dataset.hint = "Mehrere Treffer — bitte wählen Sie Ihre Adresse:";
      inputAddr.focus();
    }
    return;
  }

  // No suggestions (still loading or service down): fall back to Nominatim
  btnSearch.disabled = true;
  try {
    const res = await fetch(`${API_BASE}/api/geocode?q=${encodeURIComponent(q)}`);
    if (res.status === 404) {
      showError(`Kein Ort gefunden für „${q}“.`);
      return;
    }
    if (!res.ok) {
      showError(`Suche fehlgeschlagen (${res.status}).`);
      return;
    }
    const hit = await res.json();
    clearResults();
    setCentre(hit.lat, hit.lng);
    inputAddr.value = hit.display_name;
  } catch (err) {
    showError("Der Server ist nicht erreichbar.");
  } finally {
    btnSearch.disabled = false;
  }
});

// ---------------------------------------------------------------------------
// Analysis submit
// ---------------------------------------------------------------------------
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideError();

  const lat = parseFloat(inputLat.value);
  const lng = parseFloat(inputLng.value);
  if (isNaN(lat) || isNaN(lng) || lat < -90 || lat > 90 || lng < -180 || lng > 180) {
    showError("Bitte suchen Sie eine Adresse oder klicken Sie auf die Karte.");
    return;
  }

  const payload = { lat, lng, radius_km: currentRadiusKm() };

  btnAnalyze.disabled    = true;
  btnAnalyze.textContent = currentRadiusKm() > 20
    ? "Großes Gebiet wird geprüft — das kann bis zu 30 Sekunden dauern …"
    : "Flächen werden geprüft …";

  try {
    const res = await fetch(`${API_BASE}/api/analysis/suitability`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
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
  }
});

// ---------------------------------------------------------------------------
// Area summary
// ---------------------------------------------------------------------------
function renderResults(data) {
  clearResults();

  rHeading.textContent = `Gebietsübersicht — ${fmt(data.radius_km)} km Umkreis`;
  rAreaHa.textContent  = fmt(data.suitable_area_ha);
  rPct.textContent     = fmt(data.usable_land_pct, 1) + " %";
  rParcels.textContent = fmt(data.n_parcels);
  rScore.textContent   = fmt(data.overall_score, 2);
  rRating.textContent  = RATING_LABEL[data.rating] || data.rating;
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
    ? "Klicken Sie auf eine farbige Fläche, um Details und die geschätzte Pacht zu sehen."
    : "In diesem Umkreis wurden keine geeigneten Flächen gefunden — versuchen Sie einen größeren Umkreis.";
}

// ---------------------------------------------------------------------------
// Map layers
// ---------------------------------------------------------------------------
function parcelColor(score) {
  if (score >= 0.70) return "#16a34a";   // hoch   — green
  if (score >= 0.40) return "#ca8a04";   // mittel — amber
  return "#dc2626";                       // gering — red
}

function parcelStyle(feature) {
  const c = parcelColor(feature.properties.parcel_score || 0);
  return { color: c, fillColor: c, fillOpacity: 0.35, weight: 2, opacity: 0.8 };
}

const SELECTED_STYLE = { color: "#111827", weight: 4, opacity: 1, fillOpacity: 0.55 };

function renderLayers(data) {
  drawSearchArea(data.lat, data.lng);

  // EEG corridor underneath the parcels
  if (data.eeg_corridor_geojson) {
    corridorLayer = L.geoJSON(data.eeg_corridor_geojson, {
      style: {
        color: "#2563eb", weight: 1, opacity: 0.5,
        fillColor: "#2563eb", fillOpacity: 0.08, dashArray: "3 3",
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
          `Fläche ${p.parcel_id + 1} · ${fmt(p.area_ha, 1)} ha · Eignung ${RATING_LABEL[ratingOf(p.parcel_score)]}`,
          { sticky: true }
        );
        layer.on("click", (e) => {
          L.DomEvent.stopPropagation(e);   // don't move the search centre
          selectParcel(feature, layer);
        });
        layer.on("mouseover", () => { if (layer !== selectedLayer) layer.setStyle({ fillOpacity: 0.55 }); });
        layer.on("mouseout",  () => { if (layer !== selectedLayer) parcelsLayer.resetStyle(layer); });
      },
    }).addTo(map);
  }

  // Substations on top
  if (data.substations_geojson) {
    substationsLayer = L.geoJSON(data.substations_geojson, {
      pointToLayer: (feature, latlng) => L.marker(latlng, {
        icon: L.divIcon({ className: "", html: '<div class="substation-icon">⚡</div>', iconSize: [22, 22] }),
      }),
      onEachFeature: (feature, layer) => {
        const p = feature.properties;
        layer.bindTooltip(
          `${esc(p.name || "Umspannwerk")} · ${fmt(p.voltage_kv)} kV`,
          { direction: "top", offset: [0, -10] }
        );
      },
    }).addTo(map);
  }

  map.fitBounds(searchCircle.getBounds(), { padding: [30, 30] });
}

// ---------------------------------------------------------------------------
// Parcel detail card
// ---------------------------------------------------------------------------
function selectParcel(feature, layer) {
  if (selectedLayer && parcelsLayer) parcelsLayer.resetStyle(selectedLayer);
  selectedLayer = layer;
  layer.setStyle(SELECTED_STYLE);
  layer.bringToFront();

  parcelCard.innerHTML = parcelCardHtml(feature.properties);
  parcelCard.classList.remove("hidden");
  parcelCard.querySelector(".parcel-cta").addEventListener("click", () => openLeadForm(feature, layer));
  parcelCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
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
      <span class="suitability-badge ${rating}">Eignung ${RATING_LABEL[rating]} · ${fmt(p.parcel_score, 2)}</span>
    </div>

    <div class="lease-box">
      <span class="lease-label">Geschätzte Pacht</span>
      <span class="lease-value">${fmt(p.lease_low_eur_ha)} – ${fmt(p.lease_high_eur_ha)} € <small>pro ha und Jahr</small></span>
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
let leadCentre = null;   // [lat, lng] of the selected parcel, if any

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
      `Anfrage für das Gebiet im Umkreis von ${fmt(currentRadiusKm())} km` +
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

  const name    = document.getElementById("lead-name").value.trim();
  const email   = document.getElementById("lead-email").value.trim();
  const phone   = document.getElementById("lead-phone").value.trim();
  const role    = document.getElementById("lead-role").value;
  const consent = document.getElementById("lead-consent").checked;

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
// Legend
// ---------------------------------------------------------------------------
const legend = L.control({ position: "bottomright" });
legend.onAdd = function () {
  const div = L.DomUtil.create("div", "map-legend");
  div.innerHTML =
    "<strong>Eignung</strong><br>" +
    '<i style="background:#16a34a"></i> hoch (&ge; 0,70)<br>' +
    '<i style="background:#ca8a04"></i> mittel (&ge; 0,40)<br>' +
    '<i style="background:#dc2626"></i> gering (&lt; 0,40)<br>' +
    '<i style="background:rgba(37,99,235,0.25);border:1px dashed #2563eb"></i> EEG-Korridor (500 m)<br>' +
    '<i style="background:#fff;border:2px solid #7c3aed;border-radius:50%"></i> Umspannwerk &ge; 110 kV<br>' +
    '<i style="background:#0d9488;border-style:dashed"></i> Umkreis';
  return div;
};
legend.addTo(map);
