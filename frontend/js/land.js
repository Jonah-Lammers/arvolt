/**
 * SolarCheck — Freiflächen-PV Suitability Logic
 *
 * Sends lat, lng, radius_km to the FastAPI backend and renders results.
 * No frameworks, no build step.
 */

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------
const API_BASE = "";

// ---------------------------------------------------------------------------
// DOM refs
// ---------------------------------------------------------------------------
const form        = document.getElementById("land-form");
const btnAnalyze  = document.getElementById("analyze-btn");
const resultsCard = document.getElementById("results");
const errorBanner = document.getElementById("error");

// ---------------------------------------------------------------------------
// Map state (Leaflet)
// ---------------------------------------------------------------------------
let map          = null;
let searchCircle = null;
let parcelsLayer = null;

const rHeading  = document.getElementById("r-heading");
const rArea     = document.getElementById("r-area");
const rAreaHa   = document.getElementById("r-area-ha");
const rPct      = document.getElementById("r-pct");
const rParcels  = document.getElementById("r-parcels");
const rScore    = document.getElementById("r-score");
const rRating   = document.getElementById("r-rating");
const factorsList = document.getElementById("factors-list");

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

function resetUI() {
  resultsCard.classList.add("hidden");
  errorBanner.classList.add("hidden");
}

/** Return CSS class for a factor score. Exclusions (score -1) get their own class. */
function scoreClass(score) {
  if (score < 0) return "exclusion";
  if (score >= 0.75) return "high";
  if (score >= 0.50) return "medium";
  return "low";
}

// ---------------------------------------------------------------------------
// Form submit
// ---------------------------------------------------------------------------
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  resetUI();

  const latRaw    = document.getElementById("lat").value.trim();
  const lngRaw    = document.getElementById("lng").value.trim();
  const radiusRaw = document.getElementById("radius").value.trim();

  const lat = parseFloat(latRaw);
  const lng = parseFloat(lngRaw);

  if (isNaN(lat) || lat < -90 || lat > 90) {
    showError("Please enter a valid latitude (-90 to 90).");
    return;
  }
  if (isNaN(lng) || lng < -180 || lng > 180) {
    showError("Please enter a valid longitude (-180 to 180).");
    return;
  }

  const payload = { lat, lng };
  if (radiusRaw !== "") {
    const r = parseFloat(radiusRaw);
    if (isNaN(r) || r <= 0 || r > 50) {
      showError("Radius must be between 1 and 50 km.");
      return;
    }
    payload.radius_km = r;
  }

  btnAnalyze.disabled    = true;
  btnAnalyze.textContent = "Analysing\u2026";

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
    showError(
      "Could not reach the server. Make sure the backend is running on " + API_BASE
    );
  } finally {
    btnAnalyze.disabled    = false;
    btnAnalyze.textContent = "Analyse Fl\u00e4che";
  }
});

// ---------------------------------------------------------------------------
// Render results
// ---------------------------------------------------------------------------
function renderResults(data) {
  // Heading with coordinates
  rHeading.textContent =
    `Suitability Report \u2014 ${fmt(data.lat, 4)}\u00b0 N, ${fmt(data.lng, 4)}\u00b0 E` +
    ` (${fmt(data.radius_km, 1)} km radius)`;

  // Summary tiles
  rArea.textContent    = fmt(data.suitable_area_km2, 2);
  rAreaHa.textContent  = fmt(data.suitable_area_ha, 1);
  rPct.textContent     = fmt(data.usable_land_pct, 1) + " %";
  rParcels.textContent = data.n_parcels;
  rScore.textContent   = fmt(data.overall_score, 2);

  // Rating badge
  rRating.textContent = data.rating;
  rRating.className   = "suitability-badge " + data.rating;

  // Factor breakdown — exclusions (score -1) rendered differently from scoring factors
  factorsList.innerHTML = "";
  for (const f of data.factors) {
    const li = document.createElement("li");
    li.className = "factor-row";

    const isExclusion = f.score < 0;
    const cls = scoreClass(f.score);

    if (isExclusion) {
      // Exclusion factor: no bar, show "Exclusion" badge
      li.innerHTML =
        `<div class="factor-header">` +
          `<span class="factor-name">${esc(f.name)}</span>` +
          `<span class="suitability-badge exclusion">Exclusion</span>` +
        `</div>` +
        `<p class="factor-comment">${esc(f.comment)}</p>`;
    } else {
      // Scoring factor: show score badge + bar
      li.innerHTML =
        `<div class="factor-header">` +
          `<span class="factor-name">${esc(f.name)}</span>` +
          `<span class="suitability-badge ${cls}">${fmt(f.score, 2)}</span>` +
        `</div>` +
        `<div class="factor-bar-track">` +
          `<div class="factor-bar factor-bar--${cls}" style="width:${f.score * 100}%"></div>` +
        `</div>` +
        `<p class="factor-comment">${esc(f.comment)}</p>`;
    }

    factorsList.appendChild(li);
  }

  resultsCard.classList.remove("hidden");

  // Render the Leaflet map *after* the container is visible
  // (Leaflet needs a non-zero container size to initialise correctly).
  renderMap(data);
}

/** Minimal HTML escape. */
function esc(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}

// ---------------------------------------------------------------------------
// Leaflet map
// ---------------------------------------------------------------------------

/** Pick a fill colour from the parcel's score. */
function parcelColor(score) {
  if (score >= 0.70) return "#16a34a";   // high  — green
  if (score >= 0.40) return "#ca8a04";   // medium — amber
  return "#dc2626";                       // low   — red
}

/**
 * (Re-)initialise the Leaflet map, draw the search-radius circle,
 * and render candidate parcels if GeoJSON is present.
 */
function renderMap(data) {
  // Tear down previous instance so the container is clean.
  if (map) {
    map.remove();
    map = null;
  }

  map = L.map("map");

  // ── Base tiles (OSM — no API key needed) ────────────────────
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution:
      '&copy; <a href="https://openstreetmap.org/copyright">OpenStreetMap</a>',
    maxZoom: 18,
  }).addTo(map);

  // ── Search-radius circle ────────────────────────────────────
  searchCircle = L.circle([data.lat, data.lng], {
    radius:      data.radius_km * 1000,
    color:       "#0d9488",
    fillColor:   "#0d9488",
    fillOpacity: 0.04,
    weight:      2,
    dashArray:   "6 4",
  }).addTo(map);

  // ── Candidate parcels ───────────────────────────────────────
  if (data.parcels_geojson) {
    parcelsLayer = L.geoJSON(data.parcels_geojson, {
      style: function (feature) {
        var score = feature.properties.parcel_score || 0;
        var c     = parcelColor(score);
        return {
          color:       c,
          fillColor:   c,
          fillOpacity: 0.35,
          weight:      2,
          opacity:     0.8,
        };
      },
      onEachFeature: function (feature, layer) {
        var p     = feature.properties;
        var score = p.parcel_score != null ? fmt(p.parcel_score, 2) : "\u2014";
        var area  = p.area_ha     != null ? fmt(p.area_ha, 1) + " ha" : "\u2014";
        layer.bindPopup(
          "<strong>Candidate Parcel</strong><br>" +
          "Area: "  + area  + "<br>" +
          "Score: " + score
        );
        layer.on("mouseover", function () { layer.setStyle({ fillOpacity: 0.55 }); });
        layer.on("mouseout",  function () { parcelsLayer.resetStyle(layer); });
      },
    }).addTo(map);
  }

  // ── Centre pin ──────────────────────────────────────────────
  L.circleMarker([data.lat, data.lng], {
    radius:      5,
    color:       "#0d9488",
    fillColor:   "#0d9488",
    fillOpacity: 1,
    weight:      2,
  })
    .bindTooltip("Search centre", { direction: "top", offset: [0, -6] })
    .addTo(map);

  // ── Fit view to search circle ──────────────────────────────
  map.fitBounds(searchCircle.getBounds(), { padding: [30, 30] });

  // ── Legend ──────────────────────────────────────────────────
  var legend = L.control({ position: "bottomright" });
  legend.onAdd = function () {
    var div = L.DomUtil.create("div", "map-legend");
    div.innerHTML =
      "<strong>Suitability</strong><br>" +
      '<i style="background:#16a34a"></i> High (&ge; 0.70)<br>' +
      '<i style="background:#ca8a04"></i> Medium (&ge; 0.40)<br>' +
      '<i style="background:#dc2626"></i> Low (&lt; 0.40)<br>' +
      '<i style="background:#0d9488;border-style:dashed"></i> Search area';
    return div;
  };
  legend.addTo(map);
}
