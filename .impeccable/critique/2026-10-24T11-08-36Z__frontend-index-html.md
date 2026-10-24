---
target: Startseite und Karten-App
total_score: 27
max_score: 40
na_heuristics: 
p0_count: 1
p1_count: 3
target_identity: "file:/Users/me/Documents/Claude/Projects/renewable_energy/frontend/index.html"
target_fingerprint: "sha256:98449a4b617be9568b783ac8ca433735a6ba9f81336ef13acb76682855b2d42b"
target_path: /Users/me/Documents/Claude/Projects/renewable_energy/frontend/index.html
timestamp: 2026-10-24T11-08-36Z
slug: frontend-index-html
---
Method: dual-agent (A: design review agent · B: detector agent)

## Design Health Score
| # | Heuristic | Score | Key Issue |
|---|---|---|---|
| 1 | Visibility of System Status | 3 | #map-hint stale while a Flurstück result is shown |
| 2 | Match System / Real World | 3 | "So haben wir bewertet" shows raw 0–1 scores; 0,72 vs 76 Punkte |
| 3 | User Control and Freedom | 2 | Area scan silently wipes Flurstück selection; lead form has no cancel |
| 4 | Consistency and Standards | 2 | Two score scales; red AUSSCHLUSS badge on rows without exclusions; gold selection = "mittel" colour |
| 5 | Error Prevention | 3 | 25/50 km scans a farmer never needs |
| 6 | Recognition Rather Than Recall | 3 | Area blocks named "Fläche 2" |
| 7 | Flexibility and Efficiency | 2 | No keyboard way to select a parcel; area scan is the default mode |
| 8 | Aesthetic and Minimalist Design | 3 | Flurstück card ~1300 px tall, CTA far down |
| 9 | Error Recovery | 3 | Plain-German errors, neighbour tip |
| 10 | Help and Documentation | 3 | No help inside the app |
| **Total** | | **27/40** | **Acceptable** |

## Design Specificity Verdict
App view authored for the product (Flurstück model, real facts, credits); landing page structure category-interchangeable (eyebrows, triple headline, floating stat cards, 3 steps, 6-card grid, FAQ, dark CTA band), saved by real orthophotos. Detector: 22 warnings / 7 advisories on index.html (14 low-contrast, side-tab, hero-eyebrow, cream-palette, overused-font, dark-glow, radial-halo, bounce-easing ×2, em-dash overuse); browser overlay 11 (landing) + 12 (app). Real: moss #2E8B4A text on light tints 3.6–3.9:1, muted on sand 4.34:1, badges 3.7:1. False positives: calc-result/cta-band contrast (dark base), Leaflet attribution padding, functional dashed step line.

## Priority Issues
- [P0] "geprüfte Projektierer" / "Angebote" claims false (no partners) — step 3, FAQ, consent text, lead mails → clarify
- [P1] Lease numbers inflate expectations: 25-year totals lead, area blocks show 20–31 Mio. €, caveat at bottom → distill + clarify
- [P1] App panel mixes area scan and Flurstück result; stale hint; CTA ~1300 px down; scan wipes selection → layout
- [P1] Inconsistent status signals: 0–1 vs 0–100 scales, AUSSCHLUSS badge, gold selection colour, BA caveat dropped when eeg>0 → clarify (+colorize)
- [P2] Accessibility: no keyboard parcel selection, focus ring 1.7:1, small text contrast 3.6–4.3:1, 31 px chips → harden / audit

## Persona Red Flags
Jordan: radius chips before explanation; zoom requirement hidden; jargon in factor list; no "what happens next".
Sam: no keyboard selection; invisible focus ring; colour-only status; count-up numbers in aria-live region.
Casey: map scrolls away on shared link; CTA 2.3 screens down; 31 px chips.
Bernd (farmer, 52): expects named partners; family anchors on lifetime totals in PDF; wind turbines visible on "99 % geeignet" field; grid distance read as capacity promise.

## Minor Observations
Calculator "€" wraps; calculator EEG question ignores benachteiligte Gebiete; hero chip lacks "Beispiel"; unused Fraunces/Source Sans fonts; "ganzes Gebiet anfragen" CTA; "Umspannwerk ohne Namen 0,0 km"; success message without timeline; no "Wer ist Arvolt?"; sources line 154 chars.

## Questions to Consider
Turn "no partners" into the independence story? Does the area scan belong in a farmer's product? Why is the biggest number the undiscounted 25-year total?
