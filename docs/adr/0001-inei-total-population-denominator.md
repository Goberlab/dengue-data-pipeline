---
status: accepted
---

# Use INEI versioned Población Total as the district population denominator

We use INEI's public, versioned `Población Total` (including estimated census omission) as the panel's sole district population denominator, storing each INEI release separately with its verified publication `available_at` and pairing it with reported cases keyed by NotiWeb's `surveillance district`. We do not reproduce CDC Perú's official `TIA` denominators, splice across census bases, or interpolate missing years in the pipeline.

## Considered Options

- **CDC Perú's implied `TIA` denominators (likely MINSA OGTI/REUNIS):** diverge sharply from INEI in the pilot (Tumbes +22.6%, Casitas +141%, Bellavista +26.2%), sit behind Cloudflare with no confirmed 2000–2026 public archive, and could only be verified through an institutional reply, which the pipeline does not need and does not plan to request (gap register POP-13).
- **INEI `Población Censada`:** excludes uneven census undercount across departments (1.24% in Piura to 4.25% nationally), systematically inflating rates in higher-omission areas relative to INEI's total-population projections.
- **Spliced or pipeline-interpolated INEI series:** silently stitching Boletín 18 (Census 2007 base, 2000–2015) onto Census 2017 projections (2018–2026) hides the 2018 rebasing jump, and interpolating across the 2016–2017 gap in the selected national projection bulletins requires splitting parent populations for seven districts created in 2016—modeling work that does not belong in the panel.

## Consequences

- Rates derived from the panel are reproducible rates per INEI resident population—not CDC Perú's official `TIA` and not proven residents' infection risk, since `surveillance district` (place of infection vs. residence) is unverified (#11, #12).
- `Censo 2025` `Población Total` is stored as a distinct census observation (for the documented census reference period, not overwriting 30 June 2025 projections or carried forward onto 2026). Each Censo 2025 publication is stamped with its own verified publication date, or our archive date when undated, as with the 1,893-district workbook (2026-11-23T01:59:08Z), never earlier.
- Case counts are always retained when population is unavailable. A district-year lacking an eligible, verified, dated INEI figure stays null. The 2016 and 2017 Directorios supply national values for those years; a value INEI printed only for Mazamari and Pangoa combined populates neither district.
- Strict `available_at` gating per release and reference year leaves some issue weeks without a contemporaneous denominator. The build derives the actual gaps from `population_release`; on #30's evidence they include 2001, early 2002, 2006 to 2009, 2018, 2019 and early 2020 before Boletín 26, 2021 and 2022 before 2023-12-08, and the opening weeks of 2016, 2017 and 2023 to 2026. This list is not exhaustive. Any carry-forward or lookahead denominator is an explicit, flagged retrospective sensitivity choice by the modeler.

## Amendment (#19)

The rules for dating a release and for choosing between national releases and compendia are in ADR-0003's amendment. On #30's evidence they give these `available_at` values:

| Release | `available_at` |
| --- | --- |
| June 1999 population release | 1999-07-01 05:00Z |
| Boletín 16 | 2002-02-01 05:00Z |
| Boletín 18 | 2010-01-01 05:00Z |
| Directorio 2016 | 2016-07-23 05:00Z |
| Directorio 2017 | 2017-04-01 05:00Z |
| Boletín 26 | 2020-02-15 05:00Z |
| Boletín 27 | 2023-12-08T05:01:32Z (digest-matched Wayback capture) |
| 2018 to 2025 workbook | 2025-09-27T00:54:21Z |
| Censo 2025 | 2026-11-23T01:59:08Z |

The 2023 to 2025 Directorios and the 2018 to 2026 workbook keep their observed dates from #30. Compendio Piura 2017 and the Compendio Estadístico Perú 2017 tables have no valid evidence yet and stay ineligible. Nobody has verified that the June 1999 release and Boletín 16 include estimated census omission, so they are included but flagged `omission_basis_verified = false`; the modeler decides whether to exclude them. A digest-matched capture found later that is earlier than these dates replaces them.
