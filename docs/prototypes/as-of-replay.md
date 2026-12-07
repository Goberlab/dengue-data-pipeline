# What the pilot could know at forecast time

Piura's 2026 SE 42 count fell from **1,480 to 1,041** between forecasts issued in SE 47 and SE 48. Both counts survive in the change-only store. The strict rehearsal found **zero post-cutoff reads** among 25,944 non-null inputs and 4,338 non-null training labels. Only the two late-2026 issue weeks have contemporary live surveillance in this archive. [Reproduction and query example](../../prototypes/as-of-replay/README.md) · [Issue #17](https://github.com/Goberlab/dengue-data-pipeline/issues/17)

## Two issue weeks, one revised onset week

| Issue week | Forecast cutoff in UTC | Latest eligible Observatorio capture in UTC | Cut week | Piura cases with onset SE 42 |
|---|---|---|---:|---:|
| 2026 SE 47 | Nov 29, 05:00 | Nov 23, 16:36:21 | 45 | 1,480 |
| 2026 SE 48 | Dec 6, 05:00 | Dec 4, 11:55:30 | 47 | 1,041 |

The December 1 capture repeated cut SE 45. All 116 pilot districts had the same confirmed and probable counts as on November 23. Its heartbeat advances neither the winning snapshot nor the date a value first appeared. No capture supplied cut SE 46. All 116 districts first gained an onset SE 46 cell in the December 4 capture. The live totals below sum the two class workbooks. The independent TOTAL-workbook check remains with #33. [November archive](https://github.com/Goberlab/dengue-data-archive/releases/tag/observatorio-2026-11) · [December archive](https://github.com/Goberlab/dengue-data-archive/releases/tag/observatorio-2026-12)

| Department | Onset SE 42, earlier → later | Districts with revisions | District-weeks with any revision | With a total revision | Net total | Net confirmed | Net probable |
|---|---:|---:|---:|---:|---:|---:|---:|
| Lambayeque | 1,739 → 1,807 | 34 | 289 | 248 | +1,662 | +1,658 | +4 |
| Piura | 1,480 → 1,041 | 54 | 234 | 221 | −451 | +697 | −1,148 |
| Tumbes | 224 → 154 | 13 | 59 | 56 | −135 | +267 | −402 |
| Pilot | 3,443 → 3,002 | 101 | 582 | 525 | +1,076 | +2,622 | −1,546 |

The revision columns compare onset SE 1–45 in both captures. Another 57 cells changed the class split while keeping the same total. The tests read both original district workbooks for each department and compare every in-cut cell with replay. They also recover Piura's −439 directly from the saved H1 frames using the five- and six-epi-week inputs.

## Forecast cutoffs, membership and population

The forecast cutoff is the **Sunday following** the issue week's closing Saturday, at 00:00 in Lima. Equality excludes the release. A Saturday Lima date-only publication therefore misses that issue week's cutoff. The manifest distinguishes the physical release date from a value's eligibility. For pre-2023 closed totals, the July 2024 release supplies a flagged historical proxy at the close of SE 52 of the following epi-year. December edits and class splits retain their own release dates. An archive can verify the proxy rule but cannot reveal changes made before its first capture. [ADR-0003](../adr/0003-revisions-availability-and-replay.md)

The rehearsal built H1–H4 frames at 13 issue weeks, including both district creations, both live issues and 2025 SE 52, 2025 SE 53 and 2026 SE 1. Inputs use the cutoff of their own example. The saved strict training extract uses a fit week of 2026 SE 48. A second test moves the fit week from SE 46 to SE 47 for the same SE 40 example. Its H1 label becomes available at four epi-weeks of live maturity. H2–H4 remain censored. Every present value identifies its winning snapshot and the fact that first supplied the value. Note that because the prototype's change-only store compares full value tuples, when `2024-12-11` adds confirmed/probable splits to unchanged closed totals, `value_first_available_at` updates to `2024-12-11` (erring conservatively late, which also accounts for `0` of `4,338` present training labels being flagged imputed; `#19` should decide whether to track `value_first_available_at` per measure). Of the strict inputs, 5,544 of 25,944 (21.4%) used imputed availability, compared with 0 of 4,338 present training labels. An imputed time is an assumption even when it passes the gate.

- **Seasonal-naive input.** Read the prior epi-year's same-number onset week through the example's own cutoff. Piura district (`200101`) at 2026 SE 47 had inputs of 1, 1, 0 and 0 for H1–H4. The zeros are covered counts. A target SE 53 with no matching SE 53 in the prior year stays null. The 2025 line list has 337 genuine SE 53 cases nationally, nine in the pilot. The separate 2009 remap moves 81 national cases, nine in the pilot, into SE 1 with a count of remapped rows. From 2025 SE 52 to 2026 SE 3 the maturity is four epi-weeks.
- **Held-out province.** Every issue includes the then-known members of Piura province (`2001`) in its held-out inputs. Its districts contribute zero training labels. The April 2000 SUNAT annex establishes 114 pilot districts. The dated creation laws bring the roster to 115 in 2006 and 116 in 2013. Piura province had nine districts in 2013 SE 5 and ten in SE 6 after Veintiséis de Octubre entered. Boletín 18 still gave Piura district 292,784 people and supplied no separate denominator for the new district. The build keeps that null. In Tumbes the SE 14–15 transition in 2006 adds only Canoas de Punta Sal. The pinned split families identify the affected parent or parents. [SUNAT resolution and annexes](https://www.sunat.gob.pe/legislacion/superin/2000/048.htm) · [District lineage findings](https://github.com/Goberlab/dengue-data-pipeline/issues/11)
- **Population release.** Boletines 18, 26, 27 and the December 2025 workbook each compete only for their own projection reference years. The 2016–17 gap stays null. The 1,893-district Censo 2025 workbook uses the conservative end of its November 22, 2026 Lima archive date. No earlier issue reads that workbook. At SE 48, Piura district has a 2025 census observation of 155,566 and a 2026 projection of 197,373. Each retains its reference period. [ADR-0001](../adr/0001-inei-total-population-denominator.md)
- **Climate.** Only complete seven-day observations enter the store. ERA5-Land uses the #24 Lima-day, population-weighted rainfall extract. Its final historical copy has a November 25, 2026 cache-date bound. CHIRPS v3 uses the daily satellite-disaggregated grids and #24 population weights. For 2026 the build takes the latest file date across all seven days, maps the date to the next midnight in UTC−12, and retains the least-final contributing stage. SE 7 preliminary rainfall becomes eligible February 28 at 12:00Z. Its archived final files become eligible November 19 at 12:00Z. Older cached final grids lack individual publication records here and use the November 25 cache-date bound. This matters even for 2023 observations: their NetCDF metadata give a creation date in September 2025. A climate input carries its observation epi-week so the modeler can see the age of the last available value. [CHC preliminary directory](https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/prelim/sat/2026/) · [CHC final directory](https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/final/sat/2026/) · [Climate prototype](https://github.com/Goberlab/dengue-data-pipeline/issues/24)

Written MINSA case definitions use their publication dates or flagged end-of-month/year bounds where #9 records less precision. The department-year closure summary gets its own total and class eligibility from the closed snapshots. The strict rehearsal keeps populated inputs and null features for all families. In particular the national unlocated-case companion has no contemporary live observation. [Regime findings](case-file-regimes.md)

## What the change-only store recovered

The 717 manifest slices include one heartbeat. Replaying the persisted facts reproduced **889,985 normalized keys** across all accepted slices, including nullable measures. The tests independently regrouped all five closed line lists, including duplicate case rows, and reread the live workbooks. A second property check compares the grid and every other family's complete key set and nullable values against digests computed before differencing.

| Family | Normalized keys across accepted slices | Stored fact rows, including retractions |
|---|---:|---:|
| Sparse district cases | 104,751 | 44,764 |
| Covered district grid | 760,305 | 313,669 |
| National unlocated cases | 212 | 424 |
| Climate | 20,068 | 19,986 |
| District population | 3,928 | 3,000 |
| District lineage | 345 | 116 |
| MINSA case definitions | 4 | 4 |
| Department-year closure state | 372 | 155 |

The July 17, 2024 release contained **444 cases** assigned to `999999` across **212 onset-week keys**. The December 11 release removed them all. Replay writes 212 retractions with null measures. A district-week whose last row disappears also receives a sparse retraction. Its grid value depends on that snapshot's coverage, legal creation and split evidence. A covered empty cell can be a recorded zero. A pending child stays null while parent cases stay under their published district. These rules apply to the three pilot departments reviewed here. [Proposed ADR-0004](https://github.com/Goberlab/dengue-data-pipeline/pull/36)

After December 16, 2025, a `total_only` query for 2023 selects that classless release. Reading it masks both class counts in every cell. A `total_and_class` query retains December 11, 2024 with `class_snapshot_stale = True`. October 22, 2026 restores the split. The resolver makes one decision per epi-year, spatial scope and measure set. Tests with narrower coverage, a regressing live cut and a dated fallback interval check the cases the two real cuts could not exercise. No pilot fallback interval occurred; note that between `activated_at` and the first accepted `metaxenicas` capture, Observatorio is suppressed and pilot live inputs resolve to null. Pre-upgrade 2026 Observatorio captures use ADR-0002's verified last-asset upload timestamps (`2026-11-23T16:36:21Z`, `2026-12-04T11:55:30Z`) until `#33` records `completed_at_utc` directly in `meta.json`.

## Closed retrospective outbreak counts

The retrospective extract pins the October 22, 2026 Datos Abiertos release. For every example issued at `s`, the only case observations it can read have onset at or before `s − k_lag`. The rehearsal runs once at one epi-week and once at two. Population, geography, climate and the closure-state summary keep their strict gates. An optional rainfall sensitivity substitutes the final CHIRPS value at S+7 (placed at `cutoff(onset) + 6 days` = start of Saturday S+7 in `America/Lima` as a synthetic sensitivity instant, since ADR-0003's UTC−12 date-only rule would land 7 hours after `cutoff(s)` and exclude lag-1) and records `inputs:chirps_final_as_prelim_proxy` in `relaxed_gates`. The source's actual availability stays visible.

The role matters here—and this rehearsal surfaces a **spec defect in ADR-0003 that needs an explicit ADR amendment (not just a `#19` schema detail)**. Applied literally to **training labels** as ADR-0003 specifies ("to both features and training labels relative to each example's `s`"), `s + H ≤ s − k_lag` admits zero H1–H4 targets (`0` of `9,320` retrospective label rows are non-null), making `closed_retrospective` unable to fit a supervised model. Historical outbreak counts below therefore use separately pinned **scoring truth**. Before `#19` relies on `closed_retrospective` for training, ADR-0003 needs an explicit fit-week-relative training-label rule (`target_onset <= t - k_lag`, recorded in `relaxed_gates` as `training_labels:...`). For the two strict live issues, all 928 prospective district–horizon targets also lack settled live scoring truth at the SE 48 evaluation cutoff. The minimum supported maturity (`M = 4`, passed as a query parameter) selects the first accepted cut in the `[M, M + 2]` window and the latest accepted capture of that cut before evaluation.

For this rehearsal an outbreak starts with the first of at least **three consecutive epi-weeks with five or more reported cases in one district**, following a known week below five. A null breaks the run. Consecutive qualifying weeks count once, including runs that cross New Year. Starts belong to the epi-year of their first onset week. The scan reads 2014 for the left boundary, counts starts in 2015–2025 and requires three observed weeks before the end of the pinned release. This definition belongs to the modeler.

To count as evaluable at a horizon, the district must exist at the issue week preceding the start by that horizon. Both its lagged total and its seasonal-naive input must be present. The pilot count includes the held-out province. Population and rainfall availability do not determine whether a count-based forecast can be scored.

| Seasons | District outbreak starts | Evaluable at all H1–H4, lag 1 | Evaluable at all H1–H4, lag 2 |
|---|---:|---:|---:|
| Nine other seasons in 2015–2025 | 286 | 284 | 284 |
| 2017 | 53 | 53 | 53 |
| 2023 | 125 | 125 | 125 |

The nine comparison seasons include 2024, which contributed 68 evaluable starts. Their annual median was 33. Both excluded starts were in Veintiséis de Octubre in 2016, at SE 6 and SE 33. The corresponding 2015 seasonal-naive cells were split pending. At H1, the more recent input for the first event was also split pending. These counts describe closed retrospective evaluation only.

![Annual evaluable district outbreak starts, 2015 to 2025. Counts are 58, 42, 53, 2, 6, 19, 33, 44, 125, 68 and 12.](as-of-replay/outbreak-starts.png)

## Checks for the schema and stack

For #19, the sparse revision, grid status, resolved snapshot and first-available fact answer different questions. The national sentinel has an independent spatial scope. A census observation needs an explicit reference year beside a projected denominator. A seasonal baseline needs a policy for SE 53. A missing label needs both its role and its time gate. The frame can retain all these distinctions through a Parquet round trip.

For #20, DuckDB 2.0.1 grouped the five closed Parquet files by district and onset week without materializing the national line lists as Python objects. Calamine read the district sheets, netCDF4 read the rainfall grids, and PyArrow 26.0.1 wrote the manifest and eight family tables. The pilot used in-memory Python dictionaries to resolve revisions. On arm64 macOS with Python 3.12.14, two cached rebuilds took about 16–18 seconds each and used under 0.9 GiB peak resident memory. One cost to measure at national scale is the dense grid: 313,669 fact rows for coverage and flags, compared with 44,764 sparse district facts. The separate physical tables make that cost measurable. This run did not benchmark Polars or national memory use.

The commands below ran from the worktree root, against the pinned local inputs.

```sh
export DENGUE_DATA=/Users/rodrigocastillo/.t3/projects/dengue-data-pipeline/data
.venv/bin/python prototypes/as-of-replay/rehearse.py
.venv/bin/python -m pytest -v -p no:cacheprovider prototypes/as-of-replay/test_replay.py
```

| Acceptance check | Result |
|---|---|
| All-family manifest, provenance, strict input and training-label cutoffs, H1–H4, seasonal-naive and imputed shares | Passed across 86,964 strict frame rows |
| Held-out province, legal creation weeks, split-pending cells, versioned INEI reference years | Passed for the Piura holdout and both pilot creations |
| Live revisions, same-cut heartbeat, missing cut and first SE 46 onset cells | Passed against both archived district workbooks for each department and both saved issue-time extracts |
| Change-only equivalence, coverage-scoped retractions, classless read masking, restored classes | Passed on all accepted slices, including all 444 retracted unlocated cases |
| MINSA 53-week calendar, historical remap and fixed-maturity scoring truth | Passed, including a same-cut republication across an epi-year boundary |
| Named retrospective extracts, both lags, role-specific relaxed gates, S+7 rainfall sensitivity and event counts | Passed across 146,248 retrospective frame rows plus the separate proxy test |
| Regressing cut, stage precedence, pilot fallback activation, recovery and label exclusion | Passed on explicit counterexamples |
| Deterministic rebuild | All 11 Parquet files and the fallback interval file matched SHA-256 byte for byte under different Python hash seeds |

All 16 tests passed. The full run uses 60 pinned input files and writes its raw downloads, derived store, two extracts and count summaries under the worktree's ignored data directory.
