/**
 * SolarCheck — Freiflächen-PV Suitability Logic
 *
 * Location is picked by address search or by clicking the map, then
 * lat, lng, radius_km go to the FastAPI backend and the scored parcels
 * are drawn on the same map.  Landowners can then request offers from
 * PV developers (lead form).  No frameworks, no build step.
 */

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------
const API_BASE = "";
const DEFAULT_RADIUS_KM = 5;
const GERMANY_CENTER = [51.16, 10.45];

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
const resultsCard = document.getElementById("results");
const errorBanner = document.getElementById("error");

const rHeading  = document.getElementById("r-heading");
const rArea     = document.getElementById("r-area");
const rAreaHa   = document.getElementById("r-area-ha");
const rPct      = document.getElementById("r-pct");
const rParcels  = document.getElementById("r-parcels");
const rScore    = document.getElementById("r-score");
const rRating   = document.getElementById("r-rating");
const factorsList = document.getElementById("factors-list");

// Lead-generation DOM refs
const ctaWrapper     = document.getElementById("cta-wrapper");
const ctaBtn         = document.getElementById("cta-btn");
const leadSection    = document.getElementById("lead-section");
const leadForm       = document.getElementById("lead-form");
const leadSubmit     = document.getElementById("lead-submit-btn");
const leadSuccess    = document.getElementById("lead-success");
const leadSuccessMsg = document.getElementById("lead-success-msg");

// Location of the last completed analysis — attached to the lead
let lastAnalysis = null;   // { lat, lng, address }

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function fmt(n, decimals = 0) {
  return Number(n).toLocaleString("de-DE", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function showError(msg) {
  errorBanner.textContent = msg;
  errorBanner.classList.remove("hidden");
}

function hideError() {
  errorBanner.classList.add("hidden");
}

/** Return CSS class for a factor score. Exclusions (score -1) get their own class. */
function scoreClass(score) {
  if (score < 0) return "exclusion";
  if (score >= 0.75) return "high";
  if (score >= 0.50) return "medium";
  return "low";
}

/** Minimal HTML escape. */
function esc(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}

function currentRadiusKm() {
  const r = parseFloat(inputRadius.value);
  return isNaN(r) || r <= 0 ? DEFAULT_RADIUS_KM : Math.min(r, 50);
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
      .bindTooltip("Search centre", { direction: "top", offset: [0, -6] })
      .addTo(map);
  } else {
    searchCircle.setLatLng([lat, lng]).setRadius(radiusM);
    centreMarker.setLatLng([lat, lng]);
  }
}

/** Remove parcels of a previous analysis (they no longer match the centre). */
function clearParcels() {
  for (const layer of [parcelsLayer, corridorLayer, substationsLayer]) {
    if (layer) map.removeLayer(layer);
  }
  parcelsLayer = corridorLayer = substationsLayer = null;
}

map.on("click", (e) => {
  clearParcels();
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
inputRadius.addEventListener("input", onManualCoords);

// ---------------------------------------------------------------------------
// Address search
// ---------------------------------------------------------------------------
searchForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideError();

  const q = inputAddr.value.trim();
  if (q.length < 3) {
    showError("Please enter at least 3 characters to search.");
    return;
  }

  btnSearch.disabled = true;
  try {
    const res = await fetch(`${API_BASE}/api/geocode?q=${encodeURIComponent(q)}`);
    if (res.status === 404) {
      showError(`No location found for "${q}".`);
      return;
    }
    if (!res.ok) {
      showError(`Search failed (${res.status}).`);
      return;
    }
    const hit = await res.json();
    clearParcels();
    setCentre(hit.lat, hit.lng);
    inputAddr.value = hit.display_name;
  } catch (err) {
    showError("Could not reach the server.");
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

  if (isNaN(lat) || lat < -90 || lat > 90) {
    showError("Please search an address, click the map, or enter a valid latitude.");
    return;
  }
  if (isNaN(lng) || lng < -180 || lng > 180) {
    showError("Please enter a valid longitude (-180 to 180).");
    return;
  }

  const payload = { lat, lng };
  const radiusRaw = inputRadius.value.trim();
  if (radiusRaw !== "") {
    const r = parseFloat(radiusRaw);
    if (isNaN(r) || r <= 0 || r > 50) {
      showError("Radius must be between 1 and 50 km.");
      return;
    }
    payload.radius_km = r;
  }

  btnAnalyze.disabled    = true;
  btnAnalyze.textContent = currentRadiusKm() > 20
    ? "Analysing large area — this can take up to 20 s…"
    : "Analysing…";

  try {
    const res = await fetch(`${API_BASE}/api/analysis/suitability`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      const errBody = await res.json().catch(() => null);
      showError(errBody?.detail || `Server error (${res.status})`);
      return;
    }

    const data = await res.json();
    renderResults(data);

  } catch (err) {
    showError("Could not reach the server. Make sure the backend is running.");
  } finally {
    btnAnalyze.disabled    = false;
    btnAnalyze.textContent = "Analyse Fläche";
  }
});

// ---------------------------------------------------------------------------
// Render results
// ---------------------------------------------------------------------------
function renderResults(data) {
  rHeading.textContent =
    `Suitability Report — ${fmt(data.lat, 4)}° N, ${fmt(data.lng, 4)}° E` +
    ` (${fmt(data.radius_km, 1)} km radius)`;

  rArea.textContent    = fmt(data.suitable_area_km2, 2);
  rAreaHa.textContent  = fmt(data.suitable_area_ha, 1);
  rPct.textContent     = fmt(data.usable_land_pct, 1) + " %";
  rParcels.textContent = data.n_parcels;
  rScore.textContent   = fmt(data.overall_score, 2);

  rRating.textContent = data.rating;
  rRating.className   = "suitability-badge " + data.rating;

  // Factor breakdown — exclusions (score -1) rendered differently from scoring factors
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
          `<span class="suitability-badge exclusion">Exclusion</span>` +
        `</div>` +
        `<p class="factor-comment">${esc(f.comment)}</p>`;
    } else {
      li.innerHTML =
        `<div class="factor-header">` +
          `<span class="factor-name">${esc(f.name)}</span>` +
          `<span class="suitability-badge ${cls}">` +
            (kind === "info" ? `Info \u00b7 ${fmt(f.score * 100)} %` : fmt(f.score, 2)) +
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
  };
  resetLeadForm();

  resultsCard.classList.remove("hidden");
  renderParcels(data);
}

// ---------------------------------------------------------------------------
// Lead form — landowner requests offers from PV developers
// ---------------------------------------------------------------------------
function resetLeadForm() {
  ctaWrapper.classList.remove("hidden");
  leadSection.classList.add("hidden");
  leadSuccess.classList.add("hidden");
  leadForm.reset();
}

ctaBtn.addEventListener("click", () => {
  ctaWrapper.classList.add("hidden");
  leadSection.classList.remove("hidden");
});

leadForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideError();

  const name  = document.getElementById("lead-name").value.trim();
  const email = document.getElementById("lead-email").value.trim();
  const phone = document.getElementById("lead-phone").value.trim();

  if (!name || !email) {
    showError("Please fill in your name and email.");
    return;
  }

  const payload = {
    name,
    email,
    phone: phone || null,
    address: lastAnalysis?.address ?? null,
    lat: lastAnalysis?.lat ?? null,
    lng: lastAnalysis?.lng ?? null,
    interest_type: "solar_farm",
  };

  leadSubmit.disabled    = true;
  leadSubmit.textContent = "Sending\u2026";

  try {
    const res = await fetch(`${API_BASE}/api/leads/submit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      const errBody = await res.json().catch(() => null);
      showError(
        res.status === 422
          ? "Please check your input \u2014 is the email address valid?"
          : errBody?.detail || `Server error (${res.status})`
      );
      return;
    }

    const data = await res.json();
    leadSection.classList.add("hidden");
    leadSuccessMsg.textContent = data.message;
    leadSuccess.classList.remove("hidden");

  } catch (err) {
    showError("Could not reach the server. Please try again.");
  } finally {
    leadSubmit.disabled    = false;
    leadSubmit.textContent = "Send My Request";
  }
});

// ---------------------------------------------------------------------------
// Parcels on the map
// ---------------------------------------------------------------------------

/** Pick a fill colour from the parcel's score. */
function parcelColor(score) {
  if (score >= 0.70) return "#16a34a";   // high  — green
  if (score >= 0.40) return "#ca8a04";   // medium — amber
  return "#dc2626";                       // low   — red
}

function renderParcels(data) {
  clearParcels();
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
      style: (feature) => {
        const c = parcelColor(feature.properties.parcel_score || 0);
        return { color: c, fillColor: c, fillOpacity: 0.35, weight: 2, opacity: 0.8 };
      },
      onEachFeature: (feature, layer) => {
        layer.bindPopup(parcelPopup(feature.properties));
        layer.on("mouseover", () => layer.setStyle({ fillOpacity: 0.55 }));
        layer.on("mouseout",  () => parcelsLayer.resetStyle(layer));
      },
    }).addTo(map);
  }

  // Substations on top
  if (data.substations_geojson) {
    substationsLayer = L.geoJSON(data.substations_geojson, {
      pointToLayer: (feature, latlng) => L.marker(latlng, {
        icon: L.divIcon({ className: "", html: '<div class="substation-icon">\u26a1</div>', iconSize: [22, 22] }),
      }),
      onEachFeature: (feature, layer) => {
        const p = feature.properties;
        layer.bindTooltip(
          `${esc(p.name || "Umspannwerk")} \u00b7 ${fmt(p.voltage_kv)} kV`,
          { direction: "top", offset: [0, -10] }
        );
      },
    }).addTo(map);
  }

  map.fitBounds(searchCircle.getBounds(), { padding: [30, 30] });
}

/** Popup HTML for one scored parcel. */
function parcelPopup(p) {
  const rows = [
    `Score: <strong>${fmt(p.parcel_score, 2)}</strong>`,
    `Area: ${fmt(p.area_ha, 1)} ha (~${fmt(p.capacity_mwp, 1)} MWp)`,
    `Land use: ${esc(p.landuse_label || p.landuse_code || "\u2014")}`,
  ];
  if (p.grid_km != null) {
    const name = p.substation_name ? esc(p.substation_name) : "Umspannwerk";
    const kv = p.substation_kv ? `, ${fmt(p.substation_kv)} kV` : "";
    rows.push(`Grid: ${fmt(p.grid_km, 1)} km to ${name}${kv}`);
  }
  if (p.eeg_pct > 0)        rows.push(`EEG corridor: ${fmt(p.eeg_pct)} %`);
  if (p.baugb_pct > 0)      rows.push(`BauGB-privileged: ${fmt(p.baugb_pct)} %`);
  if (p.restricted_pct > 0) rows.push(`Landschaftsschutz: ${fmt(p.restricted_pct)} %`);
  return "<strong>Candidate Parcel</strong><br>" + rows.join("<br>");
}

// ---------------------------------------------------------------------------
// Legend
// ---------------------------------------------------------------------------
const legend = L.control({ position: "bottomright" });
legend.onAdd = function () {
  const div = L.DomUtil.create("div", "map-legend");
  div.innerHTML =
    "<strong>Suitability</strong><br>" +
    '<i style="background:#16a34a"></i> High (&ge; 0.70)<br>' +
    '<i style="background:#ca8a04"></i> Medium (&ge; 0.40)<br>' +
    '<i style="background:#dc2626"></i> Low (&lt; 0.40)<br>' +
    '<i style="background:rgba(37,99,235,0.25);border:1px dashed #2563eb"></i> EEG corridor (500 m)<br>' +
    '<i style="background:#fff;border:2px solid #7c3aed;border-radius:50%"></i> Substation \u2265 110 kV<br>' +
    '<i style="background:#0d9488;border-style:dashed"></i> Search area';
  return div;
};
legend.addTo(map);
