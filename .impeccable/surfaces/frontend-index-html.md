---
version: 1
slug: "frontend-index-html"
primary_target: "frontend/index.html"
related_targets: []
---

# Startseite (Landing)

Scope: the landing part of `frontend/index.html` (`#landing`), visitor mode Persuade. The map app in the same file keeps its own structure.

Audience and job: active farmers 30–60, mostly at a desk computer, deciding whether a solar park lease is worth a closer look. Action: enter an address and check the land. Proof: real state orthophotos (Bromskirchen, Wüschheim before/after), licensed photos, official data sources, the transparent lease rule of thumb. Constraints: honest numbers (€/ha first, totals nominal), no partners, DSGVO (no external fonts or trackers), FAQ JSON-LD identical to the visible FAQ.

## Direction contract

THESIS: The category standard played straight at Tesla Energy / Apple craft: one statement per full-width section, carried by real imagery and large type. Refuses the AI-landing arrangement of eyebrow chips, stat tiles, three numbered steps and icon-card grids.

OWN-WORLD: White (#FFFFFF) and Apple grey (#F5F5F7) grounds, near-black ink (#1D1D1F), secondary grey (#6E6E73), one Arvolt forest green (#16402A) for primary actions only; system UI type (SF Pro / Segoe UI) in two weights, display sizes up to ~96px with tight tracking; pill controls, no borders on content, no icons as decoration, photos edge to edge.

STORY: The visitor sees a real solar park between fields, understands Arvolt checks their own land for free with official data, sees the typical lease per hectare, watches a field become a solar park and back, learns what is checked and from which source, and enters an address.

FIRST VIEWPORT: Full-bleed aerial photo of Solarpark Bromskirchen (100svh). Transparent nav over it: logo left, three links and "Fläche prüfen" right. Bottom-left on a dark gradient: H1 "Ihr Acker als Solarpark." at ~96px, one-line subline, a large white pill search field with the green "Prüfen" button inside (the working action), a quiet text link "oder direkt auf der Karte wählen". Photo credit small bottom-right.

FORM: The category standard (canon), chosen by the user over the roll; candidate position: canon, not on the ranked list. seed:3864a86edd75d3ae. Signature interaction: the lease figure, set as the page's largest number, recalculates live while the hectare slider moves.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
