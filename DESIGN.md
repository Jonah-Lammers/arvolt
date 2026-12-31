---
name: Arvolt
description: Free Flurstück check for ground-mounted solar parks, built on official open data.
colors:
  night: "#0E2117"
  night-raised: "#1E3127"
  night-ink-secondary: "#B4BFB8"
  glow: "#6FD39A"
  glow-dim: "#3B7A55"
  chart-context: "#8E8E93"
  forest-range: "#6F9A80"
  map-high: "#4ADE80"
  map-medium: "#FACC15"
  map-low: "#F87171"
  map-eeg: "#93C5FD"
  map-ba: "#BFDBFE"
  shadow-black: "#000000"
  forest-action: "#16402A"
  forest-action-hover: "#1E5636"
  ink: "#1D1D1F"
  ink-secondary: "#6E6E73"
  white: "#FFFFFF"
  apple-grey: "#F5F5F7"
  hairline: "#D2D2D7"
  grey-pressed: "#E8E8ED"
  moss: "#22743B"
  ink-body: "#424245"
  border-soft: "#E5E5EA"
  status-high: "#22743B"
  status-medium: "#8A5B10"
  status-low: "#B83A2E"
  status-high-bg: "#E2F3E3"
  status-medium-bg: "#FCF1D6"
  status-low-bg: "#F9E4E1"
  status-info: "#2F5D8A"
  status-info-bg: "#E4EDF6"
  marker-gold: "#F7BE16"
  marker-gold-ring: "#E5A800"
typography:
  display:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Display\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "clamp(2.75rem, 7.2vw, 6.25rem)"
    fontWeight: 700
    lineHeight: 1
    letterSpacing: "-0.04em"
  figure:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Display\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "clamp(2.6rem, 8vw, 6rem)"
    fontWeight: 700
    lineHeight: 1
    letterSpacing: "-0.04em"
    fontFeature: "\"tnum\""
  headline:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Display\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "clamp(2rem, 4.2vw, 3.25rem)"
    fontWeight: 700
    lineHeight: 1.05
    letterSpacing: "-0.035em"
  figure-secondary:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Display\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "clamp(2rem, 5vw, 3.25rem)"
    fontWeight: 700
    lineHeight: 1.05
    letterSpacing: "-0.03em"
    fontFeature: "\"tnum\""
  heading:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Display\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "2.25rem"
    fontWeight: 700
    lineHeight: 1.05
  title-lg:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Display\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 700
    lineHeight: 1.2
  title:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  body-lead:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 400
    lineHeight: 1.5
  body:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.6
  body-sm:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "0.9rem"
    fontWeight: 400
    lineHeight: 1.6
  caption:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.5
  credit:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 400
rounded:
  detail: "4px"
  pill: "999px"
  media: "22px"
  small: "10px"
  field: "12px"
  card: "18px"
spacing:
  gutter: "1.25rem"
  section-x: "clamp(1.25rem, 5vw, 3rem)"
  section-y: "clamp(4rem, 8vw, 6.5rem)"
  section-y-tight: "clamp(3rem, 6vw, 4.5rem)"
  block: "clamp(2.5rem, 5vw, 4rem)"
  measure-wide: "72rem"
  measure-text: "40rem"
  measure-control: "36rem"
components:
  button-primary:
    backgroundColor: "{colors.forest-action}"
    textColor: "{colors.white}"
    typography: "{typography.body}"
    rounded: "{rounded.pill}"
    padding: "0 1.6rem"
    height: "48px"
  button-primary-hover:
    backgroundColor: "{colors.forest-action-hover}"
  button-primary-sm:
    backgroundColor: "{colors.forest-action}"
    textColor: "{colors.white}"
    rounded: "{rounded.pill}"
    padding: "0 1.1rem"
    height: "36px"
  search-pill:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "0.4rem 0.4rem 0.4rem 1.5rem"
    height: "48px"
  segmented-track:
    backgroundColor: "{colors.apple-grey}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "3px"
  segmented-selected:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "0.55rem 1rem"
    height: "40px"
  paddle:
    backgroundColor: "{colors.apple-grey}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    size: "44px"
  paddle-hover:
    backgroundColor: "{colors.grey-pressed}"
  photo-card:
    rounded: "{rounded.media}"
  button-outline:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "0.8rem 1.5rem"
  button-outline-hover:
    backgroundColor: "{colors.apple-grey}"
  button-parcel-cta:
    backgroundColor: "{colors.forest-action}"
    textColor: "{colors.white}"
    rounded: "{rounded.pill}"
    padding: "0.8rem 1.2rem"
    height: "48px"
  field-input:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.field}"
    padding: "0 0.9rem"
    height: "48px"
  panel-card:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "1.3rem"
  lease-box:
    backgroundColor: "{colors.apple-grey}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "1.2rem 1.3rem"
  suitability-badge-high:
    backgroundColor: "{colors.status-high-bg}"
    textColor: "{colors.status-high}"
    rounded: "{rounded.pill}"
    padding: "0.25rem 0.7rem"
  footer:
    backgroundColor: "{colors.apple-grey}"
    textColor: "{colors.ink-secondary}"
    padding: "2.5rem clamp(1.25rem, 5vw, 3rem) 3rem"
---

# Design System: Arvolt

This file records the system as built (frontend/index.html, frontend/css/style.css, frontend/js/land.js, finish review of 2026-10-26, app migration after it). Three surfaces share one stylesheet and one visual world:

- **Front page** (`#landing`, plus the shared footer): the Persuade surface. One statement per section, display type, real photographs.
- **Map app** (`#app`): the Operate surface. It borrows the front page's type, palette, density discipline and lease-figure signature, and uses standard controls (fields, outline buttons, cards, badges, sliders) at working size around a full-screen aerial map. The app's CSS variables keep their historical names (`--forest`, `--mint`, `--sand`, …) but now resolve to the same Apple neutrals and forest green as the front page.
- **Legal pages** (Impressum, Datenschutz): plain reading pages on the Apple grey ground (#F5F5F7) through the same tokens, with the green primary button in the header.

## Overview

**Creative North Star: "The Showroom Field"**

The front page is the category standard played straight, at the craft level of Tesla Energy and Apple: one statement per full-width section, carried by a real photograph or one large number, with generous white space around it. White and Apple grey grounds hold near-black type; the photographs (real state orthophotos and licensed photos of real parks) bring all of the colour. A single deep forest green is reserved for the action and for the one number that matters. Nothing is boxed, badged or iconified for decoration; the page should read as serious ("Das ist seriös"), a premium clean-tech product a farmer can trust.

Density is deliberately low. Each section has one headline set at display size, at most one sentence of secondary grey copy beneath it, and one object: the hero photo with the search, the lease figure with its slider, the before/after comparison, the factor list with its sources, the photo scroller, the FAQ, the closing photo. Motion is quiet and earned: the hero photo settles from a slight zoom (scale 1.06 to 1 over 2.4s), sections rise 24px into place once as they enter the viewport, and figures pulse only when their value changes. All of it collapses to the final state under reduced motion.

**Signature interaction.** The lease section compares, it does not just state: two bars on one €/ha scale (average rent for agricultural land, Destatis 2023, against the usual solar lease range), growing once into view with their values at the bar ends. One hectare slider then turns both into yearly sums for the visitor's own area, side by side ("Heute verpachtet" on grey, "Als Solarpark" on forest green); figures pulse only when their value changes. The 25-year total stays in small secondary text, labelled nominal.

**Key Characteristics:**
- White (#FFFFFF) and Apple grey (#F5F5F7) grounds alternate by section; no tinted or cream grounds on the front page.
- One green for actions and the lease figure; photographs carry every other colour.
- Display type up to ~100px, bold (700), tight tracking (-0.035 to -0.04em), centred section headlines at 18ch.
- Pill controls, 22px-radius photographs, hairline rules instead of boxes.
- Real imagery only, credited on the page next to the image.
- The map app runs the same palette and type at Operate density: white cards on Apple grey, standard controls, the €/ha figure in forest green.
- Gold survives only as a map-marker colour.

## Colors

A near-monochrome Apple palette with one forest green for action; colour comes from the photographs.

### Primary
- **Forest Action Green** (forest-action): the primary button ("Fläche prüfen", "Prüfen" inside the search pill), the lease €/ha figure, the filled part of the hectare slider, the source line under each checked factor, text selection, the input caret and the search pill's focus ring. In the map app it carries the same roles (see below).
- **Forest Action Green, pressed** (forest-action-hover): hover of the primary button only.

### Neutral
- **Ink** (ink): headlines, the yearly total, factor names, FAQ questions, control labels, selected segment text.
- **Secondary Grey** (ink-secondary): sublines, unit lines under figures, factor descriptions, FAQ answers, captions, legends, footer text, search placeholder.
- **White** (white): the default section ground, the search pill, the selected segment, the before/after handle, type on photographs.
- **Apple Grey** (apple-grey): the alternate section ground (what is checked), the footer, the segmented-control track, paddle buttons, the FAQ toggle disc, the strip under the closing photo's credit.
- **Hairline** (hairline): 1px rules between factors, between FAQ items, above the footer source line; the empty part of the slider track.
- **Grey, pressed** (grey-pressed): paddle hover.

On photographs, type is white; secondary lines use white at 0.9 opacity, links 0.92, credits 0.85. Legibility comes from a dark scrim over the photo, never from a coloured panel (see Elevation & Depth).

### In the map app (same world, Operate density)
The app uses the neutrals above with two additions for working text and frames:
- **Body Ink** (ink-body): secondary running text in the panel (lease labels, energy line, fact descriptions), one step darker than Secondary Grey because panel text is small and read closely.
- **Soft Border** (border-soft): 1px frames on panel cards, fields and the panel's edge; the pressed grey (grey-pressed) serves as the score-ring and neutral-fact track.
- **Panel ground:** Apple grey (apple-grey); cards and fields sit on it in white.
- **Forest Action Green** keeps its single role here too: primary buttons, the parcel CTA, slider fill, focus ring on light grounds, field focus, the selected Flurstück and the €/ha figure in the lease box.
- **Moss** (moss): link colour only (≥ 4.5:1 on grey).

### Status (map app only)
- **High / Medium / Low** (status-high, status-medium, status-low with their -bg tints): suitability badges, score-ring strokes and fact-icon discs. They state an assessment result and are never used as decoration or on the front page.
- **Info** (status-info, status-info-bg): the informational badge.

### Map markers (map app only)
- **Marker Gold** (marker-gold): fill of the search centre pin, ringed in forest green.
- **Marker Gold Ring** (marker-gold-ring): border of the substation marker.
Gold exists only as a marker colour on the aerial map, where it must stand out against fields and roofs. It never appears on a control, button, range thumb, focus ring or figure.

### Named Rules
**The One Green Rule.** On every surface, forest green marks only what you can act on or have selected (buttons, slider fill, focus, selection, caret, the selected Flurstück), the €/ha figure, and on the front page the source line under each factor. If anything else turns green, it is wrong.

**The One Dark Moment Rule.** The lease section is the front page's single dark ground (night, #0E2117), so the money moment reads as a stage between photo and white sections. On night, forest green would vanish, so glow (#6FD39A) takes its jobs there: slider fill, the solar bar and value, the "Als Solarpark" tile (night text on glow). Glow-dim marks the low-to-high span of the solar range. White and night-ink-secondary carry text; the button turns white with night text. Glow never appears on a light ground, and no other section goes dark. The dark section never ends on a bare edge: the before/after photo sits on the seam, its upper half over night and its lower half on white (`--ba-half` = half the photo's height), with the section heading below the photo.

**The Marker-Only Gold Rule.** Gold is a map-marker colour (centre pin, substation ring) and nothing else.

**The Photo Carries Colour Rule.** No tinted grounds, gradients or accent fills on the front page; a section gets colour by showing a real photograph.

## Typography

**Type scale.** Every size in the code is one of these steps: credit 0.75rem, caption 0.8125rem, label 0.9rem, body-sm 1rem (panel text in the app), body 1.0625rem, title / body-lead 1.25rem, title-lg 1.5rem (card headings), heading 2.25rem (the app's lease figure, legal-page titles), then the fluid front-page steps figure-secondary, headline, figure and display. Fluid sizes clamp between two steps. Do not introduce in-between sizes.

**Display Font:** the system UI stack: -apple-system / BlinkMacSystemFont / "SF Pro Display", then "Segoe UI", Roboto, "Helvetica Neue", Arial
**Body Font:** the same stack with "SF Pro Text"
**Label/Mono Font:** none distinct

**Character:** One family in two weights (700 for display and figures, 600 for titles, labels and buttons; 400 for running text). On Apple hardware this renders as SF Pro, the reference world's own face. No font file is loaded from any host.

**Open risk (unverified):** every review capture was taken on macOS (SF Pro). Rendering on Windows, where the stack falls to Segoe UI at display sizes with negative tracking (-0.035 to -0.04em), has not been checked; Segoe UI is wider-set and may crowd or touch at those settings. Verify the hero headline, section headlines and the lease figure on Windows before treating the tracking values as settled.

### Hierarchy
- **Display** (700, clamp 2.75–6.25rem, line-height 1, -0.04em): the hero headline only, white on the photograph, max 48rem copy column.
- **Figure** (700, clamp 2.6–6rem, line-height 1, -0.04em, tabular numerals): the €/ha lease range in forest green; never wraps.
- **Headline** (700, clamp 2.25–4rem, line-height 1.05, -0.035em): one per section, centred, 18ch max; also the closing question.
- **Figure, secondary** (700, clamp 2–3.25rem, line-height 1.05, -0.03em, tabular numerals): the yearly total in ink, directly under the slider.
- **Title** (600, 1.25rem, -0.01em): factor names; FAQ questions use 600 at 1.1875rem.
- **Body lead** (400, 1.25rem, line-height 1.5, ~38rem): the single subline under a headline and the unit lines under figures.
- **Body** (400, 1.0625rem, line-height 1.6, ~40rem): FAQ answers, search input, slider labels, buttons (600).
- **Label** (400, 0.85–0.9rem, line-height 1.5–1.6): captions, legends, the rule-of-thumb note, the coverage note, factor source lines (600).
- **Credit** (400, 0.75rem): photo credits on or under images; footer runs at 0.8rem.

In the map app the same family runs at working sizes: body 16.5px/1.6 (the page base), card titles in the headline style scaled down (700/800, -0.02 to -0.03em), the lease box's €/ha figure at 700 2.25rem/1.05, -0.03em, tabular, in forest green, small labels at 0.8–0.85rem 600. Suitability badges and the score-ring label are sentence case with no added tracking; the app has no uppercase labels.

### Named Rules
**The Largest Number Rule.** €/ha always leads: on the front page the comparison bar values (2.25rem) are larger than the yearly sums below them (≤ 1.5rem), and in the app €/ha is the biggest number in the lease box. Totals follow at a smaller size; the 25-year sum appears only in label-size text and says "nominal".

**The Tabular Figures Rule.** Every number that changes under the user's hand (lease range, yearly total, hectare output) uses tabular numerals, so values do not jitter while the slider moves.

## Layout

Full-width sections stacked vertically, each centred on its own measure. Section padding is section-y vertically and section-x horizontally; sections that pair with a neighbour (lease into before/after, FAQ into the close) use section-y-tight on the shared edge. Inside a section the gap from headline to object is the block step.

Measures: 72rem for the factor grid, gallery alignment and footer; 64rem for the lease calculator; 48rem for the hero copy and FAQ; 40rem for notes and captions; 36rem for the search pill and slider; 18ch for headlines.

- **First viewport:** the photograph fills 100svh; copy sits bottom-left on the scrim, with the transparent header above. The photo credit sits bottom-right (full width, right-aligned, on phones).
- **Factor grid:** three columns with 3rem gutters, two below 860px, one below 600px.
- **Gallery:** a horizontally drifting row, items min(80vw, 46rem) wide (86vw on phones), its first photo aligned to the 68rem column, running edge to edge; pause, previous and next bottom-right.
- **Before/after:** up to 1440px wide, inset from the edges with a 22px radius (accepted deviation from the contract's edge-to-edge; see Shapes).
- **Closing photo:** truly edge to edge, min(70vh, 44rem) tall.
- **Phones:** 16–20px gutters (1.25rem), slider stacks label/value over the track, segments tighten to 0.75rem padding. No horizontal page scroll.

**Map app.** The aerial map fills the window. Two rounded glass panes float over it, 14px from the edges: a 56px bar with logo and back button (radius 20px) and below it the 420px side panel (radius 24px; 360px wide up to 1000px viewports). Both use Apple grey at 0.86 with `saturate(1.8) blur(24px)`; map controls and legend are rounded in the same material. Results are centred in the part of the map the panel leaves free. On phones the panel is a sheet with round top corners that overlaps the map. No full-width bars and no hard edges against the map. Cards stack in the panel with 1rem between them; each card's action row sticks to the bottom of the panel. Density is higher than the front page but keeps its discipline: one primary action per card, figures before facts, facts as a single list.

**Legal pages.** A single 46rem reading column on Apple grey.

## Elevation & Depth

The front page is flat. Depth comes from photographs and from tonal alternation between white and Apple grey sections, not from cards. Shadows exist only where a control sits on a photograph or needs to read as physical. The map app adds one quiet layer: white cards lift off the grey panel with a soft neutral shadow, and floating map UI (suggestions, loader, before/after base) uses the larger one. All shadows are neutral black at low opacity.

### Shadow Vocabulary
- **Floating search** (`box-shadow: 0 12px 40px rgba(0,0,0,0.28)`): the search pill over the hero photo.
- **Search focus** (`0 0 0 3px forest-action, 0 0 0 6px #FFFFFF` plus the floating shadow): a double ring so focus reads on any part of the photo.
- **Selected segment** (`0 1px 4px rgba(0,0,0,0.14)`): lifts the chosen option out of its grey track.
- **Slider thumb** (`0 1px 4px rgba(0,0,0,0.3), 0 0 0 1px rgba(0,0,0,0.06)`): white thumb on the track.
- **Hero scrim** (`linear-gradient(to top, rgba(8,14,10,0.82) 0%, rgba(8,14,10,0.45) 40%, transparent 68%)` plus a top fade from 0.4): legibility for type and nav on the photo.
- **Card** (`0 1px 2px rgba(0,0,0,0.04), 0 6px 20px rgba(0,0,0,0.05)`): panel cards in the map app.
- **Floating** (`0 2px 6px rgba(0,0,0,0.05), 0 22px 50px rgba(0,0,0,0.12)`): address suggestions, the map loader, the base before/after frame.
- **Scrolled header**: white at 0.86 with `saturate(1.8) blur(20px)` and a rgba(0,0,0,0.08) bottom hairline once the page scrolls past 40px; transparent before.

### Named Rules
**The Objects-Cast-Shadows Rule.** On the front page, shadows sit only under objects that lie on the page: photos, the check map, the lease tiles (lift: `0 1px 3px rgba(0,0,0,.06), 0 16px 40px -12px rgba(0,0,0,.18)`) and the before/after photo on the seam (float: `0 2px 6px rgba(0,0,0,.08), 0 36px 80px -24px rgba(0,0,0,.35)`). Text, sections and controls never carry a shadow. In the app, cards are the working unit and carry only the soft Card shadow.

**The Panel Rule.** A ground that differs from white (the night lease section, the grey check section) is a panel with round ends (radius clamp(24px, 3vw, 40px), inset clamp(0.5rem, 1.5vw, 1.25rem) from the viewport edge), never an edge-to-edge band, so changes of ground read as shapes instead of hard lines. Panels are at most 76rem wide and centred; photos, the check stage and the gallery sit in a 68rem column; only the hero stays full-bleed. The closing photo is a panel too.

## Shapes

Two radii carry the front page: fully round pills (999px) for every control (buttons, the search field, segmented controls, paddles, the FAQ toggle disc, the before/after handle) and a gently curved 22px corner for photographs set inside the measure (gallery photos at a fixed 16:10, the before/after figure). Photographs that fill the viewport (hero, closing photo) have no radius. Content has no borders; the only lines are 1px hairlines (#D2D2D7 family) above each factor, between FAQ items and above the footer source line. These hairlines are an accepted part of the system, not a fallback.

The map app keeps pills for buttons, badges, chips and the parcel CTA, and adds three working radii: small (10px) for compact controls, field (12px) for text inputs and selects, card (18px) for panel cards and the lease box. Cards have a 1px soft border.

Icons are inline SVG with round caps and joins in `currentColor`; only functional icons appear. On the front page they are 20–22px at stroke 2 (gallery paddles, before/after handle arrows, FAQ plus/minus); in the app they are 14px at stroke 2.5 inside 24px status discs (fact icons: check, dot, exclamation, dash) and on the remove (×) and add (+) buttons for Flurstücke. No glyph or emoji icons.

## Components

### Check stage (front page, "Geprüft mit amtlichen Daten")
A real example place drawn the way the check sees it: the states' orthophoto (16:10, 22px radius) with one SVG layer per factor on top, and the factor list beside it as toggle buttons (`aria-pressed`). Only the active factor opens its text and source; the others show their title. Layers use the map data colours (map-high/medium/low for suitability, map-eeg for the 500 m corridor, map-ba for benachteiligte Gebiete, status-low red for protected areas, white dashed outline for the example Flurstück). Labels are SVG text in viewBox units (30, on phones 60) with a dark halo. While the section is in view the stage steps through the factors every 5 s with a thin ink progress line under the active one; the first click stops the tour for good, and reduced motion never starts it. Layers and photo are generated from live data by `backend/scripts/build_check_layers.py`; the caption names the Flurstück and the data licences.

### Buttons
- **Shape:** full pill (999px), no border.
- **Primary:** forest-action with white 600 text at 1.0625rem, 48px tall, 1.6rem side padding. Used for "Fläche prüfen" (header, close) and "Prüfen" inside the search pill.
- **Small:** 36px tall, 1.1rem padding, 0.9rem text; the header CTA.
- **Hover / Focus:** background shifts to forest-action-hover over 0.2s; no lift, no shadow. Focus is a 3px forest ring offset 2px (white on the hero and over the transparent header).
- **Text link:** the quiet alternative ("oder direkt auf der Karte wählen") is an underlined link with 3px offset, never a second button.

### Search (signature entry)
White pill on the hero photo, floating shadow, 48px input with ink text and secondary-grey placeholder, the primary button inside at the right. Suggestions open upward because the field sits low on the photo.

### Lease comparison (signature component)
Two rows, label column (600 ink, a secondary-grey source line beneath) and a bar track: chart-context grey for agricultural land, forest-action for the solar range with forest-range for the span from the low to the high end. One scale for both (3.000 €/ha = 55 % of the track, 45 % on phones) and the value at each bar's end (2.25rem, tabular, ink / forest). Bars grow once (1.1s settle), values fade in after them. A caption names Destatis as the source. Below: one hectare slider, then two equal tiles, "Heute verpachtet" (Apple grey) and "Als Solarpark" (forest green, white text), each with the yearly sum (≤ 1.5rem, tabular), then the rule-of-thumb note with the nominal 25-year total and a primary button to the check. Grid distance and EEG are not asked on the front page; the note says the Flurstück check finds them.

### Slider
Track filled with forest-action up to the value and hairline grey after it; white thumb with a soft shadow.

### Before/after comparison
Two orthophotos of the same field (2021, 2025) clipped by a draggable divider: 3px white line, 46px white round handle with a stroked double-arrow, year tags in the top corners. Drag anywhere on the image (pointer events); the hidden range input serves keyboard and screen readers. The handle nudges twice on first view unless reduced motion is set. Caption with the Geobasis NRW licence underneath.

### Factor list
A definition list in a 3/2/1-column grid on the grey ground: hairline on top, factor name in Title, one-sentence explanation in secondary grey, and the data source in forest green 600 at 0.85rem. Followed by the honest coverage note.

### Photo scroller
Row of 16:10 photos at 22px radius (with the lift shadow), each with a caption: a bold ink lead sentence, then place and credit in secondary grey. While in view it drifts right to left at 30 px/s in an endless loop (a second, inert copy of the photos follows the first; no scrollbar). It holds while the pointer is over it or it has focus, stops for good when someone swipes or uses a paddle, and a round pause/play button sits beside the two paddles (44px, step one photo). Under reduced motion it stays still as a scroll-snap row whose paddles disable at the ends. The strip runs edge to edge on an opaque white ground, so the route passes behind it.

### FAQ
Native details/summary, hairline above and below each item, no boxes; question in ink 600, answer in secondary grey body. Plus/minus toggle in a grey disc at the right.

### Navigation
Brand (logo plus "Arvolt") left; three anchor links and the small primary button right. White type over the hero; after 40px of scroll the header turns translucent white with blur and type switches to ink.

### Map app: fields
White, 48px tall, 12px radius, 1px soft border, ink text at 1rem. Focus shifts the border to forest hover and adds a 3px forest ring at 15% opacity.

### Map app: buttons
Primary is the same forest pill with white text (lead form submit, legal-page header button). The parcel CTA is a full-width forest pill, 48px tall, 600 1rem white text, hover to forest hover, no animation. Outline buttons are white with ink text and a #D2D2D7 border, hover to Apple grey.

### Map app: lease box
Apple grey block (18px radius) inside the parcel card: a 600 0.85rem label in Body Ink, the €/ha range in the lease-box figure style in forest green, a 0.9rem muted unit line, then the yearly and total lines in ink. It is the app's copy of the signature: €/ha first and largest.

### Map app: cards, badges, facts
Panel cards are white on the grey panel with the Card shadow, 1px soft border and 18px radius. Suitability badges are status-coloured pills (0.8rem 600, sentence case). The score ring is a 64px stroke ring on a pressed-grey track in the status colour. Facts are a list of rows, each with a 24px status disc holding a stroked SVG icon, a bold title and a Body Ink line.

### Map app: slider and focus
Range inputs share the front page treatment (forest fill, #D2D2D7 track, white shadowed thumb). Focus is a 3px forest ring on light grounds and white over the aerial map; keyboard map selection shows a white crosshair ring. The loading sun is forest green.

### Map app: markers
The search centre pin is marker gold ringed in forest; substations are white discs with a marker-gold ring.

### Footer
Apple grey ground, secondary grey 0.8rem text in the 72rem column: brand, the name's meaning, the disclaimer, Impressum/Datenschutz links in ink 600, and the data-source line under a hairline.

## Do's and Don'ts

### Do:
- **Do** give each section one headline, at most one secondary sentence, and one object (photo, figure, list or control).
- **Do** let the €/ha comparison lead, cite the agricultural-rent source, and label the 25-year total as nominal in small secondary text.
- **Do** use tabular numerals for every value that changes under the user's hand, and pulse a figure only when its value changes.
- **Do** use real photographs only (state orthophotos under dl-de/zero-2-0, Wikimedia Commons CC BY-SA) and credit each one on the page next to the image and in frontend/img/fotos/credits.json.
- **Do** alternate white and Apple grey grounds to separate sections; use #D2D2D7 hairlines to separate items within one.
- **Do** keep every control a pill and every inset photograph at the 22px radius.
- **Do** draw icons as inline SVG with round caps in currentColor: stroke 2 at 20–22px on the front page, stroke 2.5 at 14px in the app.
- **Do** keep the app's working controls standard (fields, outline buttons, cards, badges) and let the €/ha figure in the lease box carry the signature.
- **Do** honour reduced motion: hero settle, reveals, pulses and the before/after nudge show their final state.

### Don't:
- **Don't** use forest green for anything other than actions, the €/ha figure and the factor source lines.
- **Don't** reintroduce tinted grounds (mint, sand, cream), dark anthracite panels or gold on controls, buttons, thumbs, focus rings or figures; gold is for map markers only.
- **Don't** use status colours outside an assessment result (badges, score ring, fact discs), and never on the front page.
- **Don't** use uppercase or letter-spaced labels in the app; badges and labels are sentence case.
- **Don't** add eyebrow labels, stat tiles, numbered step rows or icon-card grids.
- **Don't** put content in bordered or shadowed cards.
- **Don't** ship generated or stock rasters, or any image without a recorded licence.
- **Don't** load fonts, scripts or images from third-party hosts (DSGVO).
- **Don't** use glyph or emoji icons.
