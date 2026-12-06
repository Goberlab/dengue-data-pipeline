---
status: accepted
---

# Use INEI versioned Población Total as the district population denominator

We use INEI's public, versioned `Población Total` (including estimated census omission) as the panel's sole district population denominator, storing each INEI release separately with its verified publication `available_at` and pairing it with reported cases keyed by NotiWeb's `surveillance district`. We do not reproduce CDC Perú's official `TIA` denominators, splice across census bases, or interpolate missing years in the pipeline.

## Considered Options

- **CDC Perú's implied `TIA` denominators (likely MINSA OGTI/REUNIS):** diverge sharply from INEI in the pilot (Tumbes +22.6%, Casitas +141%, Bellavista +26.2%), sit behind Cloudflare with no confirmed 2000–2026 public archive, and cannot be verified without an institutional reply (#21).
- **INEI `Población Censada`:** excludes uneven census undercount across departments (1.24% in Piura to 4.25% nationally), systematically inflating rates in higher-omission areas relative to INEI's total-population projections.
- **Spliced or pipeline-interpolated INEI series:** silently stitching Boletín 18 (Census 2007 base, 2000–2015) onto Census 2017 projections (2018–2026) hides the 2018 rebasing jump, and interpolating 2016–2017 requires splitting parent populations for seven districts created in 2016—modeling work that does not belong in the panel.

## Consequences

- Rates derived from the panel are reproducible rates per INEI resident population—not CDC Perú's official `TIA` and not proven residents' infection risk, since `surveillance district` (place of infection vs. residence) is unverified (#11, #12).
- `Censo 2025` `Población Total` is stored as a distinct census observation (census-night reference date, not overwriting 30 June 2025 projections or carried forward onto 2026), stamped at `2026-07-10` for the 1,892-district release and at our archive date for the undated 1,893-district re-cut.
- Case counts are always retained when population is unavailable; 2016–2017 and other unpublished district-years stay null.
- Strict `available_at` gating leaves pre-2010 and 2023–2025 issue weeks without contemporaneous denominators until Boletín 16 and the 2023–2025 FONCOMUN editions are archived; any carry-forward or lookahead denominator in the meantime is an explicit, flagged modeler choice.
