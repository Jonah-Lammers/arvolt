---
name: Arvolt
description: Free Flurstück check for ground-mounted solar parks, built on official open data.
colors:
  forest-action: "#16402A"
  forest-action-hover: "#1E5636"
  ink: "#1D1D1F"
  ink-secondary: "#6E6E73"
  white: "#FFFFFF"
  apple-grey: "#F5F5F7"
  hairline: "#D2D2D7"
  grey-pressed: "#E8E8ED"
  app-forest: "#16402A"
  app-forest-hover: "#1E5636"
  app-moss: "#22743B"
  app-mint: "#DDF1DA"
  app-mint-border: "#C5E6C1"
  app-mint-soft: "#EEF7EC"
  app-sand: "#F6F5F0"
  app-sand-2: "#E9ECE4"
  app-paper: "#FFFFFF"
  app-ink: "#142019"
  app-ink-2: "#3D4B43"
  app-muted: "#5F6B64"
  app-border: "#E2E7DD"
  app-panel: "#1B2632"
  app-panel-2: "#24323F"
  app-gold: "#E5A800"
  app-gold-bright: "#F7BE16"
  app-gold-dark: "#8A6300"
  status-high: "#22743B"
  status-medium: "#8A5B10"
  status-low: "#B83A2E"
  status-high-bg: "#E2F3E3"
  status-medium-bg: "#FCF1D6"
  status-low-bg: "#F9E4E1"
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
    fontSize: "clamp(2.25rem, 5vw, 4rem)"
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
  label:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "0.9rem"
    fontWeight: 400
    lineHeight: 1.6
  credit:
    fontFamily: "-apple-system, BlinkMacSystemFont, \"SF Pro Text\", \"Segoe UI\", Roboto, \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 400
rounded:
  pill: "999px"
  media: "22px"
  app-sm: "10px"
  app-md: "18px"
  app-lg: "28px"
spacing:
  gutter: "1.25rem"
  section-x: "clamp(1.25rem, 5vw, 3rem)"
  section-y: "clamp(5rem, 12vw, 9rem)"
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
  footer:
    backgroundColor: "{colors.apple-grey}"
    textColor: "{colors.ink-secondary}"
    padding: "2.5rem clamp(1.25rem, 5vw, 3rem) 3rem"
---

# Design System: Arvolt

This file records the system as built (frontend/index.html, frontend/css/style.css, frontend/js/land.js, finish review of 2026-10-26). Two surfaces share one file and one stylesheet and do not yet share one visual language:

- **Front page** (`#landing`, plus the shared footer): the new system. Everything in this document is normative for it and for any new marketing or explanatory surface.
- **Map app** (`#app`): the older palette (forest, moss, mint, sand, solar gold, status colours). Its tokens are listed under Colors so they are not lost or reinvented, but the app has **not been migrated** to the front page's world. Treat the app tokens as incumbent, not as a model for new surfaces. The legal pages (Impressum, Datenschutz) also still render on the app's sand ground.

## Overview

**Creative North Star: "The Showroom Field"**

The front page is the category standard played straight, at the craft level of Tesla Energy and Apple: one statement per full-width section, carried by a real photograph or one large number, with generous white space around it. White and Apple grey grounds hold near-black type; the photographs (real state orthophotos and licensed photos of real parks) bring all of the colour. A single deep forest green is reserved for the action and for the one number that matters. Nothing is boxed, badged or iconified for decoration; the page should read as serious ("Das ist seriös"), a premium clean-tech product a farmer can trust.

Density is deliberately low. Each section has one headline set at display size, at most one sentence of secondary grey copy beneath it, and one object: the hero photo with the search, the lease figure with its slider, the before/after comparison, the factor list with its sources, the photo scroller, the FAQ, the closing photo. Motion is quiet and earned: the hero photo settles from a slight zoom (scale 1.06 to 1 over 2.4s), sections rise 24px into place once as they enter the viewport, and figures pulse only when their value changes. All of it collapses to the final state under reduced motion.

**Signature interaction.** €/ha stays the page's largest number; the hectare slider drives a display-size yearly total beneath it (tabular numerals), figures pulse only when their value changes. The 25-year total stays in small secondary text, labelled nominal.

**Key Characteristics:**
- White (#FFFFFF) and Apple grey (#F5F5F7) grounds alternate by section; no tinted or cream grounds on the front page.
- One green for actions and the lease figure; photographs carry every other colour.
- Display type up to ~100px, bold (700), tight tracking (-0.035 to -0.04em), centred section headlines at 18ch.
- Pill controls, 22px-radius photographs, hairline rules instead of boxes.
- Real imagery only, credited on the page next to the image.

## Colors

A near-monochrome Apple palette with one forest green for action; colour comes from the photographs.

### Primary
- **Forest Action Green** (forest-action): the primary button ("Fläche prüfen", "Prüfen" inside the search pill), the lease €/ha figure, the filled part of the hectare slider, the source line under each checked factor, text selection, the input caret and the search pill's focus ring. Nothing else on the front page is green.
- **Forest Action Green, pressed** (forest-action-hover): hover of the primary button only.

### Neutral
- **Ink** (ink): headlines, the yearly total, factor names, FAQ questions, control labels, selected segment text.
- **Secondary Grey** (ink-secondary): sublines, unit lines under figures, factor descriptions, FAQ answers, captions, legends, footer text, search placeholder.
- **White** (white): the default section ground, the search pill, the selected segment, the before/after handle, type on photographs.
- **Apple Grey** (apple-grey): the alternate section ground (what is checked), the footer, the segmented-control track, paddle buttons, the FAQ toggle disc, the strip under the closing photo's credit.
- **Hairline** (hairline): 1px rules between factors, between FAQ items, above the footer source line; the empty part of the slider track.
- **Grey, pressed** (grey-pressed): paddle hover.

On photographs, type is white; secondary lines use white at 0.9 opacity, links 0.92, credits 0.85. Legibility comes from a dark scrim over the photo, never from a coloured panel (see Elevation & Depth).

### App palette (incumbent, not migrated)
- **Forest / Forest hover** (app-forest, app-forest-hover): same hexes as the action green; app headings, primary buttons, dark surfaces.
- **Moss** (app-moss): accent words, check marks and links in the app (chosen for ≥ 4.5:1 on mint).
- **Mint family** (app-mint, app-mint-border, app-mint-soft): highlight and section fills in the app.
- **Sand family** (app-sand, app-sand-2): the app's off-white page ground and quiet fills/tracks.
- **Paper, Ink, Ink 2, Muted, Border** (app-paper, app-ink, app-ink-2, app-muted, app-border): app cards, text levels and fine frames.
- **Panel anthracite** (app-panel, app-panel-2): dark solar-module surfaces (lease box).
- **Solar gold** (app-gold, app-gold-bright, app-gold-dark): the app's lease figure accent, gold CTA, range thumbs and the focus ring on dark surfaces.
- **Status** (status-high/medium/low and their -bg tints): suitability levels on parcel cards. Status colours belong to the app's assessment and never decorate the front page.

### Named Rules
**The One Green Rule.** On the front page, forest green marks only what you can act on (buttons, slider fill, focus, selection, caret), the €/ha figure and the source line under each factor. If anything else turns green, it is wrong.

**The Photo Carries Colour Rule.** No tinted grounds, gradients or accent fills on the front page; a section gets colour by showing a real photograph.

## Typography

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

### Named Rules
**The Largest Number Rule.** €/ha is always the biggest number on the page. Totals follow at a smaller size; the 25-year sum appears only in label-size text and says "nominal".

**The Tabular Figures Rule.** Every number that changes under the user's hand (lease range, yearly total, hectare output) uses tabular numerals, so values do not jitter while the slider moves.

## Layout

Full-width sections stacked vertically, each centred on its own measure. Section padding is section-y vertically and section-x horizontally; sections that pair with a neighbour (lease into before/after, FAQ into the close) use section-y-tight on the shared edge. Inside a section the gap from headline to object is the block step.

Measures: 72rem for the factor grid, gallery alignment and footer; 64rem for the lease calculator; 48rem for the hero copy and FAQ; 40rem for notes and captions; 36rem for the search pill and slider; 18ch for headlines.

- **First viewport:** the photograph fills 100svh; copy sits bottom-left on the scrim, with the transparent header above. The photo credit sits bottom-right (full width, right-aligned, on phones).
- **Factor grid:** three columns with 3rem gutters, two below 860px, one below 600px.
- **Gallery:** a horizontal scroll-snap row that bleeds to the viewport edges, items min(80vw, 54rem) wide (86vw on phones), its left edge aligned to the 72rem column; paddles bottom-right for mouse users.
- **Before/after:** up to 1440px wide, inset from the edges with a 22px radius (accepted deviation from the contract's edge-to-edge; see Shapes).
- **Closing photo:** truly edge to edge, min(70vh, 44rem) tall.
- **Phones:** 16–20px gutters (1.25rem), slider stacks label/value over the track, segments tighten to 0.75rem padding. No horizontal page scroll.

## Elevation & Depth

The front page is flat. Depth comes from photographs and from tonal alternation between white and Apple grey sections, not from cards. Shadows exist only where a control sits on a photograph or needs to read as physical.

### Shadow Vocabulary
- **Floating search** (`box-shadow: 0 12px 40px rgba(0,0,0,0.28)`): the search pill over the hero photo.
- **Search focus** (`0 0 0 3px forest-action, 0 0 0 6px #FFFFFF` plus the floating shadow): a double ring so focus reads on any part of the photo.
- **Selected segment** (`0 1px 4px rgba(0,0,0,0.14)`): lifts the chosen option out of its grey track.
- **Slider thumb** (`0 1px 4px rgba(0,0,0,0.3), 0 0 0 1px rgba(0,0,0,0.06)`): white thumb on the track.
- **Hero scrim** (`linear-gradient(to top, rgba(8,14,10,0.82) 0%, rgba(8,14,10,0.45) 40%, transparent 68%)` plus a top fade from 0.4): legibility for type and nav on the photo.
- **Scrolled header**: white at 0.86 with `saturate(1.8) blur(20px)` and a rgba(0,0,0,0.08) bottom hairline once the page scrolls past 40px; transparent before.

### Named Rules
**The Flat Ground Rule.** Content never sits in a shadowed card. If something needs separating, use a hairline or a change of ground.

## Shapes

Two radii carry the front page: fully round pills (999px) for every control (buttons, the search field, segmented controls, paddles, the FAQ toggle disc, the before/after handle) and a gently curved 22px corner for photographs set inside the measure (gallery photos at a fixed 16:10, the before/after figure). Photographs that fill the viewport (hero, closing photo) have no radius. Content has no borders; the only lines are 1px hairlines (#D2D2D7 family) above each factor, between FAQ items and above the footer source line. These hairlines are an accepted part of the system, not a fallback.

Icons are inline SVG, 20–22px, stroke 2 with round caps and joins, `currentColor`; only functional icons appear (gallery paddles, before/after handle arrows, FAQ plus/minus). No glyph or emoji icons.

## Components

### Buttons
- **Shape:** full pill (999px), no border.
- **Primary:** forest-action with white 600 text at 1.0625rem, 48px tall, 1.6rem side padding. Used for "Fläche prüfen" (header, close) and "Prüfen" inside the search pill.
- **Small:** 36px tall, 1.1rem padding, 0.9rem text; the header CTA.
- **Hover / Focus:** background shifts to forest-action-hover over 0.2s; no lift, no shadow. Focus is a 3px forest ring offset 2px (white on the hero and over the transparent header).
- **Text link:** the quiet alternative ("oder direkt auf der Karte wählen") is an underlined link with 3px offset, never a second button.

### Search (signature entry)
White pill on the hero photo, floating shadow, 48px input with ink text and secondary-grey placeholder, the primary button inside at the right. Suggestions open upward because the field sits low on the photo.

### Lease calculator (signature component)
The €/ha range in the Figure style, a unit line in secondary grey, then a three-column slider row (label, track, tabular value), then the yearly total in Figure secondary with its "im Jahr für N ha" line. Two segmented controls (substation distance, EEG corridor) sit below in a centred wrap, then the rule-of-thumb note in label size carrying the nominal 25-year total. On input, land.js recalculates and pulses a figure (0.35s) only when its displayed text actually changed.

### Segmented control
Apple grey pill track with 3px inset; options are transparent text (500, ink, 40px tall); the selected option becomes a white pill with the small lift shadow. Legend above in secondary grey 0.9rem.

### Slider
Track filled with forest-action up to the value and hairline grey after it; white thumb with a soft shadow.

### Before/after comparison
Two orthophotos of the same field (2021, 2025) clipped by a draggable divider: 3px white line, 46px white round handle with a stroked double-arrow, year tags in the top corners. Drag anywhere on the image (pointer events); the hidden range input serves keyboard and screen readers. The handle nudges twice on first view unless reduced motion is set. Caption with the Geobasis NRW licence underneath.

### Factor list
A definition list in a 3/2/1-column grid on the grey ground: hairline on top, factor name in Title, one-sentence explanation in secondary grey, and the data source in forest green 600 at 0.85rem. Followed by the honest coverage note.

### Photo scroller
Scroll-snap row of 16:10 photos at 22px radius, each with a caption: a bold ink lead sentence, then place and credit in secondary grey. Round grey paddles (44px) step one photo; they disable at the ends.

### FAQ
Native details/summary, hairline above and below each item, no boxes; question in ink 600, answer in secondary grey body. Plus/minus toggle in a grey disc at the right.

### Navigation
Brand (logo plus "Arvolt") left; three anchor links and the small primary button right. White type over the hero; after 40px of scroll the header turns translucent white with blur and type switches to ink.

### Footer
Apple grey ground, secondary grey 0.8rem text in the 72rem column: brand, the name's meaning, the disclaimer, Impressum/Datenschutz links in ink 600, and the data-source line under a hairline.

## Do's and Don'ts

### Do:
- **Do** give each section one headline, at most one secondary sentence, and one object (photo, figure, list or control).
- **Do** keep €/ha the largest number and label the 25-year total as nominal in small secondary text.
- **Do** use tabular numerals for every value that changes under the user's hand, and pulse a figure only when its value changes.
- **Do** use real photographs only (state orthophotos under dl-de/zero-2-0, Wikimedia Commons CC BY-SA) and credit each one on the page next to the image and in frontend/img/fotos/credits.json.
- **Do** alternate white and Apple grey grounds to separate sections; use #D2D2D7 hairlines to separate items within one.
- **Do** keep every control a pill and every inset photograph at the 22px radius.
- **Do** draw icons as inline SVG, stroke 2, round caps, currentColor.
- **Do** honour reduced motion: hero settle, reveals, pulses and the before/after nudge show their final state.

### Don't:
- **Don't** use forest green for anything other than actions, the €/ha figure and the factor source lines.
- **Don't** bring the app palette (mint, sand, solar gold, status colours) onto the front page.
- **Don't** add eyebrow labels, stat tiles, numbered step rows or icon-card grids.
- **Don't** put content in bordered or shadowed cards.
- **Don't** ship generated or stock rasters, or any image without a recorded licence.
- **Don't** load fonts, scripts or images from third-party hosts (DSGVO).
- **Don't** use glyph or emoji icons.
