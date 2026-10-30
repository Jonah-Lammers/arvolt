# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary: **active farmers in Germany** (Betriebsleiter, roughly 30–60) who
farm their own and leased arable land or grassland and are looking for an
additional, plannable income from a ground-mounted solar park
(Freiflächen-PV). They check a field or a few neighbouring Flurstücke,
mostly **at a desk computer**, thoroughly — with the map, the lease
estimate and the PDF report — and often discuss the result with family,
co-owners or their tax adviser before acting.

Secondary: other landowners (heirs, private owners) and tenants; the lead
form already distinguishes Eigentümer/in, Pächter/in bzw. Bewirtschafter/in
and Sonstiges.

Internal: the operator, who reviews incoming requests on the admin page.

## Product Purpose

Arvolt is a free land check for ground-mounted PV: a farmer finds a field
by address or on the aerial map, selects one or several Flurstücke and
sees whether the land suits a solar park, why, and roughly what lease
developers pay. They can share a link, get a PDF report by e-mail, and
request non-binding offers.

Success: the farmer understands their land's potential honestly and
requests offers (a qualified lead with Flurstückskennzeichen, figures and
consent), and the operator can follow up.

## Positioning

An independent check at the level of the individual **Flurstück**, built
on official open data rather than a developer's sales pitch: cadastral
parcels and actual land use (ALKIS), state orthophotos, protected areas,
grid connection (≥ 110 kV substations), EEG eligibility (500 m corridors
and benachteiligte Gebiete), terrain (Copernicus DEM) and solar yield
(PVGIS), with a transparent lease rule of thumb. Neighbouring plots can
be assessed together, the way an owner thinks about their land.

## Operating Context

- Search an address or click the map; zoom in until Flurstück outlines
  show; select plots; read card, lease box and facts.
- Results are discussed offline: PDF report ("Flächenbericht") by e-mail,
  shareable link to the selection.
- Lease negotiations with developers run over 20–30 years; owners compare
  offers and should have contracts checked before signing.
- Requests arrive by e-mail to the operator and on the admin page
  (`/admin`).

## Capabilities and Constraints

- German-language UI, formal address ("Sie"). Plain wording; technical
  and legal terms (EEG, BauGB, Flurstück, benachteiligte Gebiete) are
  explained where they appear.
- Static HTML/CSS/vanilla JS frontend served by a FastAPI backend; no
  build step. Map: Leaflet (+ MapLibre for labels), all self-hosted.
- DSGVO by design: self-hosted fonts and libraries, no cookies, no
  tracking; imagery proxied through the server; explicit consent before a
  request is passed on; report requests deleted after 180 days.
- Data coverage gaps that the UI must state honestly, never paper over:
  Flurstücke for 12 of 16 states (not BY, HE, RP, HB); field-exact ALKIS
  land use for NW, NI, BB, MV, TH, SN (≤ 10 km radius), CORINE elsewhere;
  benachteiligte Gebiete for BY, HE, NW, BB, TH, SL, SN, NI, HB, RP, BW
  (not MV, ST, SH; BE/HH have hardly any farmland).
- The lease estimate is a transparent rule of thumb, not a valuation;
  every surface that shows it says so.
- **No developer partners exist yet.** Requests are handled by the
  operator. Copy must not claim "geprüfte Projektierer", partner networks
  or guaranteed offers until that is true.
- Open data licences require attribution (credits on map, footer,
  Impressum).
- Not yet decided: hosting/domain (arvolt.de planned), production mail
  provider, address search provider for production traffic, business
  model with developers.

## Brand Commitments

- Name: **Arvolt** — Latin *arvum* (arable land) + volt: "Aus Ihrem Acker
  wird Strom." Logo: sun over a field with furrows.
- Front page: the user chose the category standard on purpose (2026-10-25),
  executed at the craft level of **Tesla Energy and Apple**: large real
  imagery, little text, one statement per section, generous white space.
  It must read as serious ("Das ist seriös"), never as a generic AI
  landing page of chips, stat tiles, step rows and card grids.
- Voice: down-to-earth and trustworthy ("bodenständig & vertrauensvoll");
  the user asked for a feel that is noticeable but serious, like a
  premium clean-tech product farmers can trust. Honest about limits.

## Evidence on Hand

- Real aerial imagery: official NRW orthophotos of solar parks at
  Erftstadt (A1) and Wüschheim, 2021 vs. 2025 (`frontend/img/fotos/`,
  dl-de/zero-2-0).
- Licensed photos of agri-PV, vertical modules, sheep grazing and parks in
  the landscape (Wikimedia Commons, CC BY-SA; sources in
  `frontend/img/fotos/credits.json`).
- Live assessments and PDF reports generated from official data.
- **Absent — do not fabricate:** testimonials, customer counts, partner
  logos, completed deals, press mentions, ratings.

## Product Principles

1. Honest before persuasive: show limits, data gaps and the rough nature
   of the lease estimate plainly.
2. Think in Flurstücke: the owner's unit is the plot and its neighbours,
   not an abstract area.
3. Official data, explained in plain German: every factor says where it
   comes from and what it means for the owner.
4. Privacy as a feature: nothing is shared without explicit consent.
5. Make the next step easy: report, share link and offer request are
   always one click away from the result.
