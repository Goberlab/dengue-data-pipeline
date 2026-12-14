# Pipeline gap register

Every known gap in what the panel can hold, the panel's handling of it, and the institutional request that would close it. Compiled in #35 on 2026-12-14 from the map's resolved tickets, the ADRs, the glossary and the data dictionary. Rows record decisions, not build state: checking that a workaround is built belongs to the `/to-spec` tickets.

## How to read a row

| Field | Meaning |
| --- | --- |
| ID | Stable row ID. IDs are never reused. |
| Gap | What is missing or unverified, quantified. Observations that can change carry their date. |
| Affects | The family, table or column in [`data-dictionary.yaml`](data-dictionary.yaml), or the companion table. |
| Scope | `national`, `pilot`, a department, or `global`. |
| Handling | What the panel does about it. |
| Evidence and decision | Where the facts and the decision live. |
| Ask | Addressee, priority and the request, or `none`. |
| Status | See below. |
| Reopens when | What would change the row. |

**Statuses.**

- `worked_around`: an accepted handling exists. The underlying fact may stay unknown for good, and the handling doesn't wait on any reply.
- `excluded_v1`: out of the first version on purpose.
- `open`: no accepted handling yet. The row names the open ticket that will settle it, or, until the map clears, the map's "Not yet specified" item. Those items must become tickets before the map clears, so no `open` row points at a bare map item when `/to-spec` runs.

**Ask priorities.**

- `P1`: national notification and system-entry dates. Nothing else closes as many gaps.
- `P2`: other data-quality asks.
- `secondary`: the optional enhancements of #34.

**Addressees.** CDC Perú and DIGESA go through MINSA's transparency portal (SAIP). DIRESA Piura goes through the Gobierno Regional de Piura. INEI and INS get their own requests.

**This register and #21.** This file says what to ask, of whom, and at what priority. #21 holds the Spanish drafts, submission dates, legal deadlines and replies, one letter per addressee. #21 is optional: the map clears with it open.

**Keeping it current.** A PR that closes a ticket a row names, or records a reply to #21, updates that row in the same PR. Nothing watches the triggers automatically.

## Surveillance

| ID | Gap | Affects | Scope | Handling | Evidence and decision | Ask | Status | Reopens when |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SURV-01 | What NotiWeb's `ubigeo` records is unverified. CDC's dictionary says probable place of infection; DIRESA Piura's says residence. #12 matched 1,661 of 1,662 Piura cases between DIRESA Piura's file and Datos Abiertos on `ubigeo`, so both record the same code; 642 cases were notified from a district other than their `ubigeo`. Of the 382 cases Piura notified with an out-of-region `ubigeo`, 349 appear in Datos Abiertos under that non-Piura code. | `case_facts`, every count column; any rate built on `district_population` | national | The term `surveillance district` names the field without claiming a meaning. Rates are per INEI resident population (ADR-0001). Out-of-region rows in Piura's file stay in the raw snapshot only (ADR-0004). | #11, #12, GLOSSARY, ADR-0001:17 | CDC, P2: what `ubigeo` records. DIRESA Piura, P2: the same question for its file. | worked_around | CDC or DIRESA Piura states the meaning. |
| SURV-02 | National files date cases by onset week only. Notification and system-entry dates exist only in DIRESA Piura's file (2023 to mid-2026: `FECHA_NOT`, `FECHA_ING`). | no panel column; Piura delay table (companion) | national | Onset week only (#13). No nowcasting in the pipeline (ADR-0003). The Piura delay table ships as a companion, `available_at` 2026-07-02. | #12, #13 | CDC, P1: a case list with onset, notification, national system-entry and final-classification dates plus a hashed case ID, and any change log that records national ingestion. | worked_around | CDC sends dated case-level extracts. |
| SURV-03 | Tumbes and Lambayeque have no case-level file, so their delay history before our snapshots is unknown. Delay there is observable only from our live snapshots, starting 2026-11. | no panel column | Tumbes, Lambayeque | Versioned live snapshots from 2026 SE 47 show revisions as they happen. | #5, #12 | none; SURV-02's national ask covers it. | worked_around | SURV-02 is answered. |
| SURV-04 | The lag from regional entry to the national database to the Observatorio is unmeasured. | `case_facts` (live) | national | Live values are safe from it: Observatorio `available_at` is our capture completion. The Piura delay table measures regional `FECHA_ING` and is labelled a retrospective reference, not a bound. | #12, ADR-0002:23 | none; SURV-02's P1 ask names system-entry dates. | worked_around | SURV-02 is answered. |
| SURV-05 | In DIRESA Piura's file, 337 cases have an entry date before their onset date. What `FECHA_ING` records is unknown. | Piura delay table (companion) | Piura | Flagged; the delay summaries are given with and without them. | #12 | DIRESA Piura, P2: what `FECHA_ING` records and why 337 cases precede onset. | worked_around | DIRESA Piura answers. |
| SURV-06 | The case file has no case ID. Rows that are exact copies are counted as separate cases. | `case_facts` (closed) | national | Copies counted as published; their rate is monitored against a shuffled baseline. | #9, #10 | CDC, P1: hashed case ID, inside SURV-02's ask. | worked_around | SURV-02 is answered. |
| SURV-07 | No weekly live snapshot survives from before our archive, so live history is missing for 2000 to 2026 SE 46. | `case_facts` (live) | national | Strict live replay starts at 2026 SE 47. Earlier evaluation uses `closed_retrospective`. Sala PDFs (2020 to 2025) and Mills et al. 2023 SE 19 ship as calibration companions. | #12, #15, ADR-0002:23, ADR-0003:28 | CDC, P2: weekly extracts or the NotiWeb change log for 2023 to 2025. | worked_around | CDC sends extracts or a change log. |
| SURV-08 | When each case was confirmed or discarded is not recorded anywhere public. | `cases_confirmed`, `cases_probable` | national | Class is known only as each versioned snapshot shows it (ADR-0003). | #12 | none; SURV-07's change-log ask covers it. | worked_around | SURV-07 is answered. |
| SURV-09 | Datos Abiertos publishes no 2026 case-level rows until about late 2027. | `case_facts` (closed) | national | The Observatorio supplies 2026 as live. | #4, #15 | CDC, P1: 2026 case-level data, inside SURV-02's ask. | worked_around | CDC sends 2026 rows, or Datos Abiertos publishes them. |
| SURV-10 | Pooled 2018 to 2025, the Observatorio shows 2,553 fewer cases than the 2026-10-22 Datos Abiertos release (−0.345% of 739,950). The gap is one-sided: in 1,323 of 1,324 differing cells the Observatorio is lower. 94% of the missing cases are confirmed. The cause is unknown. Cross-department filing does not explain it: 234 of the 283 cells holding Piura's out-of-region cases show no deficit (SURV-01). | `case_facts` (live); #15 reconciliation summary (companion) | national | Accepted under Gate 2. The Observatorio's closed years are never admitted (ADR-0002). A district-year reconciliation companion ships. No correction is applied. | #15, ADR-0002:12 | CDC, P2: the cause of the national deficit and why 94% of the missing cases are confirmed. This widens #21's existing Piura 2023 and 2024 question. | worked_around | CDC explains the deficit. |
| SURV-11 | The Observatorio has no `999999` (unlocated) row. | `unlocated_cases` (live) | national | Live `unlocated_cases` read null, never 0. | #15, ADR-0002:21 | CDC, P2: why the Observatorio omits `999999`. | worked_around | CDC answers, or the export adds the row. |
| SURV-12 | The Observatorio omits the two newest districts, 120307 (Sangani) and 160405 (Santa Rosa de Loreto). | `case_facts` (live); settled live truth | the two districts | Null, never 0, and unscored in `settled_live` truth. | #15, ADR-0002:21, ADR-0003:25 | CDC, P2: why the two districts are omitted. | worked_around | The export lists them. |
| SURV-13 | The Observatorio export can list LIMA alongside its two parts, and pads weeks after the cut with zeros. | `case_facts` (live) | national | Ingest asserts LIMA equals LIMA METROPOLITANA plus LIMA REGION, and trims post-cut rows, failing if a trimmed row has cases. | ADR-0002:21 | none | worked_around | The export changes shape. |
| SURV-14 | The dashboards don't document their week basis. | `case_facts` (live) | national | Verified as onset week empirically (lag-0 r = 0.99996). | #3 | CDC, P2: confirm the onset-week basis and any fallback to notification week. | worked_around | CDC answers. |
| SURV-15 | The Observatorio's cut day and hour are unpublished. #29's cut log gives the day, not the hour. | `snapshot`, `slice` `available_at`; cut log (companion) | national | `available_at` is capture completion. The default forecast cutoff is Sunday 00:00 Lima. | #29, ADR-0002:23, ADR-0003:21 | CDC, P2: the day and hour of each weekly cut. | worked_around | #29 shows cuts landing on Friday or Saturday, CDC gives the hour, or the production run moves the cutoff. |
| SURV-16 | The Observatorio stalls. As of 2026-12-14 it hadn't updated since 2 December, and it skipped 2026 SE 46. Metaxénicas was returning 502 and 503 errors. | `case_facts` (live); `fallback_intervals` | national | Skipped cuts stay absent. The run alerts on a stale cut. The pilot fallback triggers after more than 2 skipped cuts or 10 days (ADR-0002). The national consequence is SURV-18. | #33, ADR-0002:23 | Only if the stall is still going when #21 is drafted: add it to the CDC letter. | worked_around | #33 closes. |
| SURV-17 | Gate 3's second check (live confirmed and probable against Metaxénicas on the 6 sentinel districts at a shared cut) hasn't passed. At the 7 December cut the two `Actualización` dates differed (2 and 3 December) and Metaxénicas was 36 cases (0.236%) higher. The check is now automated and waits for the first capture pair sharing a `Fecha de corte`. | every live Observatorio slice | pilot, then national | Production live ingest is on hold until the check passes (ADR-0002:22). | #33, `docs/prototypes/observatorio-gate3.md` | Only if the check fails beyond publication lag when #21 is drafted: add it to the CDC letter, listing the differing cells at the shared `Fecha de corte`. | open → #33 | |
| SURV-18 | The live fallback covers only the 116 pilot districts. If the Observatorio fails for good, non-pilot live district counts pause; closed history stays. The fallback couldn't activate today anyway: production ingest isn't live, the crosswalk and shared-cut check that must precede activation haven't been done, and Metaxénicas was returning 503 (2026-12-14). | `case_facts` (live); `fallback_intervals` | national | Non-pilot live counts read null during an outage. National forecasting pauses rather than mixing sources. | #15, ADR-0002:23, ADR-0003:22 | none | worked_around | The Observatorio stops for good, or a national fallback source turns up. |
| SURV-19 | Annual closure inside the Observatorio can't be observed. | `case_facts` (live) | national | Observatorio rows stay `live`. A year rolls over to closed when Datos Abiertos publishes it with the class split. | ADR-0002:19 | none | worked_around | |
| SURV-20 | Closed releases have no versions within a year, and releases before 2023 have no known dates. | `case_facts` (closed) | national | 2000 to 2022 totals take the `Y+1 SE 52` proxy (`imputed_historical_proxy`); class columns date from 2024-12-11. | #9, #16, ADR-0003:21 | none | worked_around | An earlier dated copy of a release is found. |
| SURV-21 | Three of the five archived Datos Abiertos releases lack `tipo_dx`. | `cases_confirmed`, `cases_probable` | national | Class columns read null for classless slices. `class_snapshot_stale` flags reads kept on an older class-bearing release. Queries choose `total_only` or `total_and_class`. | ADR-0003:22 | none | worked_around | |
| SURV-22 | The 2024-12-11 release deleted 444 `999999` rows from 2009 to 2022 (net −443). | `unlocated_cases` | national | Stored as `retracted` rows with null counts. | #13, ADR-0003:20 | none | worked_around | |
| SURV-23 | Year-end live counts run 3.4% to 27% above closed totals nationally. | scoring truth; closure table (companion) | national | The closure table ships as a companion. Scoring truth has two tiers that never mix (ADR-0003). | #10 | none | worked_around | |
| SURV-24 | CDC publishes year-end live and closed totals only in PDFs, so the closure table is copied by hand. | closure table (companion) | national | Transcribed by hand. Who extends it each year is handed off (below). | #10 | none | worked_around | CDC publishes the totals in a machine-readable form. |
| SURV-25 | Why closure practice changed in 2009 and 2015 is unknown. | `regime_event` | national | Dated regime calendar entries. | #9 | CDC, P2: why closure practice changed in 2009 and 2015. | worked_around | CDC answers. |
| SURV-26 | No denominator exists for COVID-19 under-reporting (febrile visits, tests). | `regime_event` | national | Counts are kept. Dated regime events mark the quarantine through June 2020 and the first wave. Whether low counts reflect under-reporting or a low season is the modeler's call. | #9, `docs/prototypes/case-file-regimes.md` | none | worked_around | |
| SURV-27 | 81 rows carry 2009 SE 53, which the MINSA calendar lacks. | `case_facts` (closed) | national | Remapped to 2009 SE 1 and flagged. | #9, #13 | none | worked_around | |
| SURV-28 | Clinical severity: none in live data, and pre-2011 needs a backward A97 mapping. | none | national | Left out of v1. | #13 | none | excluded_v1 | |
| SURV-29 | No public record shows which facilities reported each week, including negative notification. | `status` (`recorded`, `not_covered`) | national | A recorded zero needs snapshot coverage (ADR-0004). It never claims every facility reported. | #4, #14, ADR-0004:81 | CDC, P2: any reporting-completeness or negative-notification record by facility and epi-week. | worked_around | CDC sends it; it would arrive as a separate column (ADR-0004). |
| SURV-30 | A department-year and column with no qualifying integrity baseline, after the other-source and first-live-year checks, stays outside coverage until a dated review. A held column reads null, with no fallback to an older snapshot. | `status` (`held`); `slice_hold` | national | Holds and dated overrides (ADR-0004). | ADR-0004:16–21 | none | worked_around | |
| SURV-31 | No official district list of *Aedes* presence exists; DIGESA publishes aggregates only. | none | national | Every district is kept. Elevation ships as a static. Any mask is the modeler's. | #8, ADR-0004:82 | CDC, P2: dated district escenario lists (already in #21's body). | worked_around | |
| SURV-32 | No machine-readable outbreak log (SIEPI-Brotes) or endemic-channel specification. | none | national | No outbreak labels in the panel; outbreak definitions are the modeler's (ADR-0005). | #8, #13 | none | worked_around | |
| SURV-33 | Sala Situacional PDFs, 2020 to 2025: 289 archived, 288 matching, 26 of 314 weeks missing. `Last-Modified` may not mark first publication. | Sala PDF calibration table (companion) | pilot departments | Imputed `available_at`; companion only, never panel values. | #29 | none | worked_around | Independent evidence settles whether `Last-Modified` marks first publication. |
| SURV-34 | Sala PDFs list only each department's top 9 or 10 districts and lump the rest. | Sala PDF calibration table (companion) | pilot departments | Companion with its spatial grain stated. | #15, ADR-0002:14 | none | worked_around | |
| SURV-35 | The Sala diaria district-by-week table has district names and no UBIGEO. | none | national | Outside the panel. | #40 | none | worked_around | |
| SURV-36 | Mills et al. is a single 2023 SE 19 extract, and our pilot counts haven't been reconciled with it. | Mills calibration table (companion) | pilot | Calibration companion. | #6 | none | open → map item "Reconciling with Mills et al." | |
| SURV-37 | Settled live truth maturity `M = 4` is provisional. | scoring truth | national | Kept at 4 until calibration. | ADR-0003:25 | none | worked_around | Calibration on 2027 SE 10 to 20. |

## Geography

| ID | Gap | Affects | Scope | Handling | Evidence and decision | Ask | Status | Reopens when |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GEO-01 | 44 locality codes (4,091 rows) are never named, and 1,336 Piura 2023 rows have no `localcod`, so some parent counts may hold a child's cases. | `case_exception`; per-snapshot lineage diagnostics (companion) | Piura, national | No reallocation. `split_pending` and `may_include_split_child`; absorption windows ship as a diagnostic. | #11, ADR-0004:53–67 | CDC, P2: the `localcod` locality catalogue. | worked_around | CDC sends the catalogue. |
| GEO-02 | Five split-family entries are unverified: Uchuraccay's parent (Sivia has 1,225 rows, Huanta 1), Sangani's parent Perené, the parents of 050116, Samugari's date, and the week INEI re-coded Bagua province. All sit in Ayacucho, Junín and Amazonas, so pilot builds pass. | `district_creation`, `lineage_evidence` | Ayacucho, Junín, Amazonas | An unverified split family in a build's scope fails the build (ADR-0005). | #7, ADR-0004:75, ADR-0005:19 | none | open → #46 (blocks the first national build, not `/to-spec`) | |
| GEO-03 | INEI's `Distrito.gpkg` has no polygon for 130112 (Alto Trujillo), 160405 (Santa Rosa de Loreto) or 120307 (Sangani). | `district_statics`; `climate_era5land`, `climate_chirps` | the three districts | Statics and climate read null with `null_reason = no_boundary_polygon` until a boundary edition holds them. No proxy polygon. The modeler may borrow a parent's climate through the lineage table. | #14, data dictionary | INEI, P2: polygons for the three districts, or the date of the next IDE edition. | worked_around | A boundary edition includes them. |
| GEO-04 | No national dated table maps districts to health directorates, including the pre-2017 Lima DISAs; the Lima DIRIS rosters haven't been checked against the RM 467-2017-MINSA annex. | `district_directorate` | national | Norms first, then the case file's `diresa`; overlapping weeks are `ambiguous`, sourceless districts `unknown` (ADR-0004:74). #47 fills in the norms; it blocks nothing. | #7, #14, ADR-0004:74 | CDC, P2: the dated district-to-`diresa` lookup NotiWeb uses, including the Lima DIRIS history. | worked_around | #47 lands, or CDC sends the lookup. |
| GEO-05 | Other split windows (Tumbes 240201 to 240203, Bagua and La Peca), and Mazamari and Pangoa's disputed roster, leave some parent counts uncertain. | `case_exception` | Tumbes, Amazonas, Junín | Flags; counts are never reallocated. | #11, ADR-0004:55–60 | none | worked_around | |
| GEO-06 | Name-keyed sources: 100 district names repeat nationally, 13 within a department. | crosswalks | national | Joins use department, province and district with an alias table. | #7, #14 | none | worked_around | |
| GEO-07 | Loreto districts were re-keyed (184 rows under old codes), and province membership changed over time. | `district_membership_history` | Loreto | Dated membership; replays take the province from the as-of row, never from the code. | #11, #19, ADR-0004:73 | none | worked_around | |
| GEO-08 | Parents of later splits use current polygons for earlier years. | `district_statics`, climate | national | Documented, not corrected. | ADR-0003:39 | none | worked_around | |

## Population

| ID | Gap | Affects | Scope | Handling | Evidence and decision | Ask | Status | Reopens when |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| POP-01 | No dated release covers 2001, early 2002 (before Boletín 16, 2002-02-01) or 2006 to 2009 (before Boletín 18). | `district_population` | national | Null. Any carry-forward is the modeler's flagged choice (ADR-0001). | ADR-0001:20 | none | worked_around | An earlier dated release is found. |
| POP-02 | Nobody has verified that the June 1999 release and Boletín 16 include estimated census omission. | `population_release.omission_basis_verified` | national | Included with `omission_basis_verified = false`; the modeler decides. | ADR-0001:38 | none | worked_around | The basis is verified. |
| POP-03 | No projection bulletin covers 2016 and 2017. | `district_population` | national | The 2016 and 2017 Directorios supply values (`imputed_conservative_bound`); each year's opening weeks are null. | #30, ADR-0001:19 | none | worked_around | |
| POP-04 | INEI printed one combined value for Mazamari and Pangoa in 2016 and 2017. | `district_population` | Junín | Neither district gets a value. | #30, ADR-0001:19 | none | worked_around | |
| POP-05 | No release covers 2018 to February 2020 before Boletín 26 (2020-02-15). | `district_population` | national | Null. | ADR-0001:20 | none | worked_around | |
| POP-06 | 2021 and 2022 have no value before Boletín 27 became eligible on 2023-12-08. | `district_population` | national | Null. | ADR-0001:20, ADR-0001:34 | INEI, P2: a copy of the April 2022 Boletín 27 or its publication date. | worked_around | INEI sends it. |
| POP-07 | The original 2023 to 2025 MEF files have unknown dates; the opening weeks of 2023 to 2026 have no value. | `district_population` | national | The Directorios supply dated values; opening weeks are null. | #30, ADR-0001:20 | INEI, P2: the 2023 and 2024 MEF files with their publication dates. | worked_around | INEI sends them. |
| POP-08 | Alto Trujillo has no 2023 value before the 2018 to 2025 workbook (2025-09-27T00:54:21Z, 84,323). | `district_population` | La Libertad | Null until then. | #30, ADR-0001:35, ADR-0003:42 | none | worked_around | |
| POP-09 | No dated copy of the Censo 2025 file published 2026-07-10. | `district_population` (census) | national | Stamped at our capture, 2026-11-23T01:59:08Z. | #30, ADR-0001:18 | INEI, P2: the dated 1,892-district Censo 2025 file. | worked_around | INEI sends it. |
| POP-10 | No INEI district projection for 2027 or later had been found as of 2026-12-14. The pipeline carries nothing forward, so 2027 population may be null all year in live operation. When INEI moves to the Censo 2025 base, values jump again (Piura district's census figure is 19.9% below its projection). | `district_population` | national | Null until a release appears. Carry-forward is the modeler's (ADR-0001, ADR-0003 amendment of #35). | ADR-0001:18–20, map #1 | INEI, P2: when 2027+ district projections on the Censo 2025 base will be published. | worked_around | INEI publishes them. |
| POP-11 | Districts created after a release's cutoff have no value in it. | `district_population` | national | Null, never backdated. | #30 | none | worked_around | |
| POP-12 | Compendio Piura 2017 and the Compendio Estadístico Perú 2017 tables have no valid date evidence. Compendio Tumbes 2017 has valid evidence but Directorio 2016 shadows it. | `population_release` | Piura, national | Ineligible. | ADR-0001:38 | none | worked_around | Date evidence is found. |
| POP-13 | CDC's `TIA` denominators sit behind Cloudflare and diverge sharply from INEI. | none | national | Not reproduced; INEI is the only denominator. No ask is planned: the pipeline doesn't need them. | ADR-0001:11, #19 | none | worked_around | |
| POP-14 | The 2018 rebasing creates a jump between census bases. | `district_population` | national | No splice; documented. | ADR-0001:13 | none | worked_around | |

## Climate and ENSO

| ID | Gap | Affects | Scope | Handling | Evidence and decision | Ask | Status | Reopens when |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CLIM-01 | No archive of operational 1 to 4 week forecasts reaches back to 2000. | none | global | No forecast columns in v1. | #22 | none | excluded_v1 | |
| CLIM-02 | The product versions we hold (CHIRPS v3, OISST v2.1, the 1991-2020 base) didn't exist on most historical dates. | climate and ENSO families | global | Dated by our capture. Strict backtests before 2026 have no climate or ENSO inputs. Schedule proxies exist only as `closed_retrospective` relaxed gates. | ADR-0003:38 | none | worked_around | |
| CLIM-03 | CHIRPS preliminaries before 2025 were never archived; wet-week revisions have a median of 24.1%. | `climate_chirps` | national | `inputs:chirps_final_as_prelim_proxy` gate; `ptot_era5` ships as a second rain column. | #24 | none | worked_around | |
| CLIM-04 | ERA5-Land runs 5 to 6 days behind and CHIRPS preliminary 2 to 7 days, so the latest week is partial at run time. | `climate_era5land`, `climate_chirps` | national | Only complete 7-day weeks are stored. The run day is handed off (below). | #24, map #1 | none | worked_around | |
| CLIM-05 | Grid limits: Huancabamba r = 0.54 and a −5.5 °C bias; Tumbes shoreline tmax r 0.63 to 0.65; 33.1% of districts are smaller than one 0.1° cell; 28 of 116 pilot districts are ocean-masked. | `climate_era5land`, `climate_chirps` | national | Population-weighted means; nearest land cell for masked districts. Documented. | #24 | none | worked_around | |
| CLIM-06 | CHIRPS misses coastal drizzle (garúa); ERA5-Land overstates Andean rain by 100% to 190%. | `ptot_chirps`, `ptot_era5` | national | Two rain columns; the modeler chooses. | #18, #24 | none | worked_around | |
| CLIM-07 | CHIRPS v3 can carry −9999 infrared gaps after 2022 (none found over Peru in 101 daily grids and 96 pentads), and the 2025.01.3 preliminary pentad is missing. | `climate_chirps` | national | #24's completeness gate: a failing week reads null or is retracted as `incomplete`. | #24, ADR-0003:37 | none | worked_around | A gap appears over Peru. |
| CLIM-08 | The Observatorio's bundled climate columns have NaN districts and outages. | none | national | Ignored at ingest; cross-check only. | #18, #24, ADR-0002:21 | none | worked_around | |
| CLIM-09 | Centered ENSO indices use future data. | `enso_oisst`, `enso_oisst_relative` | global | CPC weekly OISST only. A new `anomaly_base` starts a new series. | #18, ADR-0003:38 | none | worked_around | |

The three districts without polygons are GEO-03.

## Statics

| ID | Gap | Affects | Scope | Handling | Evidence and decision | Ask | Status | Reopens when |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| STAT-01 | Socioeconomic covariates (urbanity, piped water, sanitation) are not chosen. | `district_statics` | national | None yet. | map #1 | none | open → map item "Static covariates beyond population and elevation" | |
| STAT-02 | The NTS 125-2016 Anexo 10 endemic-district flag is published by district name only. | `district_statics` | national | Planned, not specified. | #14, map #1 | none | open → map item "Static covariates beyond population and elevation" | |

## Optional enhancements

All five #34 families are out of v1.

| ID | Gap | Affects | Scope | Handling | Evidence and decision | Ask | Status | Reopens when |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| OPT-01 | Vector indices: Geo CDC's `indice_aedico` returns 22,514 rows with UBIGEO, but no historical release archive exists, so `available_at` can only run forward from our capture. | none | pilot, national | Not ingested; v2 candidate. | #34 | DIGESA, secondary: survey denominators and release history. | excluded_v1 | v2 planning. |
| OPT-02 | Human mobility: no open district-by-epi-week trip matrix exists for Peru. | none | national | Not ingested. | #34 | none | excluded_v1 | An open district matrix appears. |
| OPT-03 | NDVI: Copernicus published its whole 2014 to November 2025 v3 archive on 2025-12-05, leaving about one year of strict history. | none | global | Not ingested; needs a prototype first. | #34 | none | excluded_v1 | A prototype is run. |
| OPT-04 | Vector-control interventions: Geo CDC has monthly spraying and larval control, with partial coverage and no release archive. | none | pilot, national | Not ingested; v2 candidate. | #34 | DIGESA, secondary: spraying rounds and treated houses by district and date. | excluded_v1 | v2 planning. |
| OPT-05 | Serotypes: INS publishes at department or province grain with long lags and no tested denominators. | none | national | Not ingested. | #34 | INS, secondary: tested, typed and untyped counts by district and epi-week. | excluded_v1 | INS publishes district tables. |

## Capture

| ID | Gap | Affects | Scope | Handling | Evidence and decision | Ask | Status | Reopens when |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| OPS-01 | When a Datos Abiertos release fails the archiver's structural checks (`archiver/archive.py`, header and row-count checks), the run fails and uploads nothing. State doesn't advance, so the next run retries, but the bytes are lost if CDC replaces the file before someone fixes the check. The header check is a substring match, so a rename from `ano` to `año` would fail it. HTTP 418 is already handled. | `snapshot` (closed) | national | None yet; #10 wanted a failing release kept and flagged. | #2, #10 | none | open → #48 | |

## Handed off

These are not data gaps, so they live elsewhere.

- **Retired climate feeds** (PISCO, IMERG V07, CHIRPS v2, Open-Meteo, station data): #18.
- **The capture schedule** (11 of 83 scheduled slots ran; daily runs 6 to 8 hours late) and **who extends the closure table each year**: the map's "The weekly production run" item.
- **National runtime and memory**: #20's checks before national rollout.

## Coverage

Every item below maps to a row, to "handed off", or to "no gap" with a reason. An item that maps to nothing is a defect in this register.

### Closed map tickets

| Ticket | Rows |
| --- | --- |
| #2 Archive the dashboard and case-file versions | OPS-01; handed off (schedule) |
| #3 CDC dashboards | SURV-14 |
| #4 National sub-department sources | SURV-09, SURV-29 |
| #5 Regional sources | SURV-03, SURV-05 |
| #6 Secondary datasets | SURV-36 |
| #7 Reference geography | GEO-02, GEO-04, GEO-06 |
| #8 Risk context and outbreak definitions | SURV-31, SURV-32 |
| #9 Case-class and coding changes | SURV-06, SURV-20, SURV-25, SURV-26, SURV-27 |
| #10 Case-file totals | SURV-06, SURV-23, SURV-24, OPS-01 |
| #11 `ubigeo` meaning and validity | SURV-01, GEO-01, GEO-05, GEO-07 |
| #12 Piura delay | SURV-01 to SURV-05, SURV-07, SURV-08 |
| #13 What a forecast counts | SURV-02, SURV-22, SURV-27, SURV-28, SURV-32 |
| #14 Districts and empty weeks | SURV-29, GEO-03, GEO-04, GEO-06, STAT-02 |
| #15 Case-series sources | SURV-07, SURV-09 to SURV-12, SURV-18, SURV-34 |
| #16 Revisions and delay | SURV-20 |
| #17 As-of replay rehearsal | No gap: it tested rules, and its findings went into ADR-0005. |
| #18 Climate and ENSO sources | CLIM-06, CLIM-08, CLIM-09; handed off (retired feeds) |
| #19 Panel schema | GEO-07, POP-13 |
| #20 Python stack | Handed off (national capacity) |
| #22 Archived weather forecasts | CLIM-01 |
| #23 Copernicus account | No gap: an account task. |
| #24 Gridded to district values | CLIM-03 to CLIM-07 |
| #30 INEI population editions | POP-01 to POP-12 |
| #34 Optional enhancements | OPT-01 to OPT-05 |
| #40 Sala diaria capture | SURV-35 |

### "Unverified" and #21 mentions in the ADRs

| Line | Rows |
| --- | --- |
| ADR-0001:11 (`TIA` denominators) | POP-13 |
| ADR-0001:17 (`surveillance district` meaning) | SURV-01 |
| ADR-0001:38 (compendia; omission basis) | POP-02, POP-12 |
| ADR-0002:12 (−0.345%) | SURV-10 |
| ADR-0002:22 (Gate 3, "investigating with CDC") | SURV-17 |
| ADR-0003:21 (pre-2023 class-split proxy) | No gap: resolved by the 2024-12-11 class date (SURV-20). |
| ADR-0004:75 (unconfirmed lineage entries) | GEO-02 |
| ADR-0004:81 (negative notification) | SURV-29 |
| ADR-0005:19 (unverified split family fails the build) | GEO-02 |

### Null rules in the data dictionary

| Rule | Rows |
| --- | --- |
| `conventions.missing` (a failed completeness gate writes no row, or a retracted one) | CLIM-07, SURV-30 |
| `cases_confirmed`, `cases_probable` null on a classless slice | SURV-21 |
| `remap_evidence` null when nothing was remapped | No gap: nothing to describe. |
| `retraction_reason` null when published | No gap: nothing to describe. |
| `closure_state.probable_share` null when `cases_total` is 0 | No gap: the ratio is undefined. |
| `closure_state` `unlocated_*` on the national row only | No gap: unlocated cases have no department. |
| `fallback_intervals.deactivated_at` nullable | No gap: an open interval. |
| `snapshot.release_observed_at`, `published_on` nullable | SURV-20 |
| `row_state = retracted` | SURV-22 |
| `status = not_covered` | SURV-29 |
| `status = held` | SURV-30 |
| `status = not_created` | No gap: the district didn't exist yet. |
| `status = split_pending`, `exception` flags | GEO-01, GEO-02, GEO-05 |
| `null_reason = no_eligible_snapshot` | SURV-07, SURV-11, SURV-12, POP-01 to POP-11 |
| `null_reason = no_boundary_polygon` | GEO-03 |
| `label_status = immature` | SURV-37 |
| `label_status = no_qualifying_cut` | SURV-16 |
| `label_status = excluded_fallback` | SURV-18 |
| `label_status = null_cell` | SURV-29, SURV-30 |
| `district_population` missing values (national release prints none) | POP-04, POP-08 |
| `district_statics`: 130112, 160405, 120307 null | GEO-03 |
| climate: complete weeks only | CLIM-04, CLIM-07 |
| `slice` period and series columns nullable | No gap: they don't apply to every family. |
