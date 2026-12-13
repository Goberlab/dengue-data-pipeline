# The case file's annual totals against CDC Perú's published figures

Prototype for ticket [#10](https://github.com/Goberlab/dengue-data-pipeline/issues/10). Scripts and the hand-copied official figures are in [`prototypes/case-file-totals/`](../../prototypes/case-file-totals/). Every count from the case file below comes from `compare.py` (run on 2026-11-30); CDC's figures come from the PDFs listed under Reproduce, and those compared with the file are in `official_totals.csv`. The script runs against the live file `datos_abiertos_vigilancia_dengue_2000_2025_0.csv` (Last-Modified 2026-10-22) and its four earlier releases. Reviewed over five rounds by a three-model council (Opus 5.5, GPT-6.1 Sol, Gemini 4 Neon); their corrections are folded in.

## Short answer

Yes, once you compare like with like. CDC publishes two different numbers for each year, and the file matches one of them.

- **The file equals CDC's latest closed figure.** A CDC report published after a year's closure gives that year's closed count in its prior-year columns. Taking the latest such figure from a CDC table for each year and geography, 37 of 39 equal the file's row count exactly, nationally and for Piura, Tumbes and Lambayeque. The other two are 1 row off (2015 and 2025 national).
- **CDC's closed figures still move a little, and its summary charts disagree with its tables.** Between CDC tables, a year's closed figure moved by up to 49 rows: 2022 national was 63,168 in CDC's 2024 reports and 63,217 in the November 2026 sala. (The 2017 bulletin's figure label for 2016 is 76 rows above today's, but that label still counted the `ubigeo` 999999 rows described below.) CDC's summary charts carry 25,187 for 2016 (2020 SE 53 sala, page 1; 2024 SE 19 report, page 17) against 25,160 in the 2020 SE 53 sala's department table, and 47,933 for 2020 (2024 SE 19 report, page 17) against 47,932 in that report's own department table.
- **Live year-end figures are always higher.** The current-year column of a year's last bulletin is what surveillance held before closure. The file is below it in all 30 comparisons. Nationally the closed count is 3.3 to 21% below live (live is 3.4 to 26.7% above closed). For one pilot department in one year, closed runs 0.2 to 65% below live (live up to 188% above, Tumbes 2022).
- **Most of the gap is probables leaving at closure.** Probable counts collapse between the two, and confirmed counts usually rise as some probables get confirmed. Not always: Lambayeque had 2,400 confirmed at the 2022 year end and 2,385 in the file. Totals can't follow individual cases, so they can't separate discarded probables from late additions or cases moved between departments.

![Closed file vs live year-end count](case-file-totals/live-vs-closed.png)

For the ticket's two side questions:

- **Duplicates.** CDC's closed totals equal the file's row count, exact copies included. CDC counts every row as a case. Totals alone can't prove the copies are distinct patients, since a double entry in CDC's database would sit in CDC's totals too. That part rests on #9's case-ID test (99.2% of copies matched by distinct GERESA Loreto IDs). What the totals do rule out is any deduplication between CDC's figures and the published file.
- **No sign that a recent year is cut short.** 2023 and 2024 equal CDC's closed figure; 2025 agrees within one row. 2025 has rows in all 53 onset weeks with a normal end-of-year tail (200 to 380 a week from SE 37 on). CDC's own live count at 2025 SE 53 was 39,211, so 2025 is a small season after the 2024 record, not a partial year. This says the file holds what CDC counted, not that CDC caught every case.

## The two numbers CDC publishes

| Stage | Where it comes from | What it is |
|---|---|---|
| Live year-end | Current-year column of the year's SE 52 or 53 bulletin, sala or dengue report | Surveillance before closure: confirmed plus probables still pending |
| Closed | Prior-year columns of a report published after the closure deadline (SE 9 of the next year, DS 046) | The closed database, the same one datosabiertos publishes, give or take later CDC revisions |

The switch is visible in CDC's own reports. The 2023 SE 52 report gave 274,246 cases for 2023. The 2024 SE 19 report, published 2024-05-20, gave 256,641 for the same year, which is the file's count. Every later report repeats 256,641.

## Ticket years, side by side

Closed = the file's row count, release 2026-10-22. Live = CDC's year-end report for that year. Gap = (closed − live) / live. "Kept" is a rough share of live probables still in the file as C or P. It assumes no live confirmed case left, none arrived late and none moved department, so treat it as an estimate. Live pilot figures for 2011, 2024 and 2025 come from bulletin tables by health directorate (Piura is the sum of three directorates); the rest are by department.

| Year | Geography | Live year-end | Closed (file) | Gap | Live P share | Kept (est.) | CDC latest closed figure |
|---|---|---|---|---|---|---|---|
| 2011 | Perú | 29,810 | 28,084 | −5.8% | 16% | 64% | 28,084 (2012 SE 52) |
| 2011 | Piura | 280 | 183 | −35% | 67% | 48% | none found |
| 2011 | Tumbes | 258 | 104 | −60% | 60% | 0% | none found |
| 2011 | Lambayeque | 22 | 10 | −55% | 55% | 0% | none found |
| 2017 | Perú | 76,093 | 68,290 | −10.3% | 64% | 84% | 68,290 (2020 SE 53 sala) |
| 2017 | Piura | 48,675 | 44,275 | −9.0% | 73% | 88% | 44,275 |
| 2017 | Tumbes | 5,432 | 4,145 | −24% | 87% | 73% | 4,145 |
| 2017 | Lambayeque | 1,622 | 1,579 | −2.7% | 4% | 39% | 1,579 |
| 2023 | Perú | 274,246 | 256,641 | −6.4% | 16% | 59% | 256,641 (2024 SE 19, 2024 SE 52) |
| 2023 | Piura | 79,706 | 79,304 | −0.5% | 11% | 96% | 79,304 |
| 2023 | Tumbes | 12,915 | 12,890 | −0.2% | 1% | 70% | 12,890 |
| 2023 | Lambayeque | 39,723 | 31,460 | −21% | 21% | 1% | 31,460 |
| 2024 | Perú | 280,726 | 271,531 | −3.3% | 7% | 52% | 271,531 (2025 SE 53), cell for cell by class |
| 2024 | Piura | 35,506 | 32,246 | −9.2% | n/a | n/a | 32,246 (2026 SE 44 sala) |
| 2024 | Tumbes | 5,629 | 5,267 | −6.4% | n/a | n/a | 5,267 |
| 2024 | Lambayeque | 10,206 | 9,305 | −8.8% | n/a | n/a | 9,305 |
| 2025 | Perú | 39,211 | 35,853 | −8.6% | 13% | 32% | 35,852 (2026 SE 44 sala) |
| 2025 | Piura | 1,375 | 1,117 | −19% | n/a | n/a | 1,117 |
| 2025 | Tumbes | 1,295 | 1,061 | −18% | n/a | n/a | 1,061 |
| 2025 | Lambayeque | 1,365 | 678 | −50% | n/a | n/a | 678 |

The script also covers national 2015, 2016, 2020 and 2022, and the pilot in 2020 and 2022. The worst pilot gaps are there: Tumbes 2022 went from 2,084 live to 723 closed (−65%), keeping about 22 of 1,383 probables. Piura 2020 went from 208 to 125. Lambayeque 2022 is the one row where confirmed fell (2,400 to 2,385), so its "kept" estimate is left blank.

How hard closure cuts depends on the department and the year, not on a national rule. In 2023 Piura kept about 96% of its probables and Lambayeque about 1%. Tumbes kept nearly all in 2020 and about 2% in 2022. The live probable share predicts the size of the cut only loosely.

## Smaller findings

**The December 2024 release removed 444 rows with an unknown `ubigeo`.** The July 2024 release had 444 rows with `ubigeo` 999999 (`diresa` 99, no department) across 2009 to 2022, 193 of them in 2015 and 76 in 2016. The December 2024 release dropped all of them (and added one row in 2022), and no later release has any. CDC's department tables already excluded them: the 2020 SE 53 sala's table gives 25,160 for 2016, the count without them. The 2017 bulletin's 25,236 for 2016 matches the count with them, which the July 2024 release still carried.

**After that cleanup, a closed year barely moves.** From the 2024-12-11 release on, no closed year's national count changed by more than 1 row between releases (table 5 in `compare.py`).

**A year enters the file within about 10 to 11.5 months of its end.** CDC's figures were closed by May 2024 for 2023, but 2023 first appears in the captured 2024-12-11 release, 2024 in 2025-12-16 and 2025 in 2026-10-21. Releases nobody captured could have added a year sooner, so these are upper bounds.

**The proposed release check, replayed on the five releases.** Table 4 applies recommendation 1's rule to each release in turn, against the CDC closed figures from tables already published on its release date and against the last release accepted into the panel. No release would have been held. The other year and geography cells in each release (64 to 71) have no CDC table figure yet and are reported as unvalidated. Four self-tests assert the rule's edges: removing 2025 from the last release holds it, although CDC had no 2025 figure out yet; removing 2024 from the last two releases holds both; dropping a 4-row pilot department-year only warns; and a missing closed year turns from pending to a warning on December 31 of the following year. The July 2024 release gets 11 warnings (up to 192 rows, 0.54%, mostly the 999999 rows) and 4 "pending" for 2023, which CDC had closed but datosabiertos hadn't loaded yet. Every later release gets 4 warnings: 2015 at 1 row, and 2022 at 4 to 49 rows (up to 0.17%) against the 2024 figures CDC later revised. A check that blocked at more than 2 rows would have stopped every release.

**Secondary sources mix the two numbers.** WHO's global dengue file (downloaded 2026-09-18) holds the live count for 2017 (76,093) and 2025 (39,211) but the closed count for 2023 and 2024. OpenDengue's national series comes from PAHO and tracks the live count (76,223 vs 76,093 for 2017, 275,881 vs 274,246 for 2023, 280,726 exactly for 2024); its Admin2 rows for the pilot match the closed file within 12 cases. Its 2011 national figure (31,439, MOH) matches neither CDC number. Any validation against these has to pick the matching stage first.

**Bulletins and salas cut departments differently, and neither settles imported cases.** The weekly bulletin's Tabla 2-A groups cases by health directorate (DIRESA or DIRIS) and splits Piura into three (Piura, Luciano Castillo, Morropón-Huancabamba). Its heading says only "Direcciones de salud", so it doesn't say whether a case sits under the notifying facility's directorate or under the case's own district. The file's `diresa` follows `ubigeo` (#11). The bulletin's three Piura directorates sit 5 to 15% above the file's three `diresa` codes in 2024 (15,492 against 14,720, 1,768 against 1,687, 18,246 against 15,839) and 8 to 68% above in 2025 (801 against 740, 478 against 320, 96 against 57). That fits either reading: the live count runs above the closed file anyway, and that gap would hide any shift of cases between directorates. The salas use departments, and their closed columns match the file's `ubigeo` prefix exactly.

#11 asked whether bulletins counting imported cases where they were notified run above the file in non-endemic regions. The live 2024 bulletin has Tacna 0, Moquegua 0 and Arequipa 50 (file 21), and Lima's DIRIS plus Lima Región sum to 88,104 against 87,864 in the file. The 2025 bulletin has 0 for all three. If the bulletin groups by the case's district, these zeros restate the same field and say nothing about where cases were notified. If it groups by notifier, they would. So #10 can't tell whether imported cases are notified, moved or dropped; that belongs with the open question of what `ubigeo` means (#21).

**Transcription notes.** The 2011 SE 52 bulletin tabulates by directorate (Tabla 3), with C, P and discarded columns; its narrative text gives the same Piura and Tumbes figures. The 2024 SE 52 bulletin's Tabla 1 has a duplicated text layer, so I took its 2024 figures from Tabla 1 and checked them against the Tabla 2-A Perú row (280,726 both ways). The 2026 SE 44 sala's text layer is broken by its watermark; the 2020 and 2025 national values were read from the rendered page. `published` is the PDF's creation date, or its modification date for the two CDC dengue reports that have no creation date (`date_basis` says which). Either is a lower bound on when the public could see the figure, not a confirmed publication time. `table_type` marks figures from summary charts or figure labels, which the release check skips.

## Recommendations for the spec

1. **Check each new datosabiertos release against CDC's closed totals at panel ingest, downstream of capture.**
   - The check never stops the archiver. Today the archiver runs its own structural checks (header, line count) before storing and keeps nothing when they fail (`archiver/archive.py`). Datosabiertos overwrites the file in place, so a rejected release is lost for good. Making the archiver keep such a release, flagged, is a follow-up below.
   - Compare each closed year's national and pilot row counts, raw `ano` before #9's 2009 SE 53 re-keying, with the latest CDC closed figure from a table published before the release. Skip summary charts and figure labels; they disagree with CDC's own tables. Separately, compare the release's years and pilot department-years with the last release accepted into the panel (not simply the previous capture, which may have been held), whether or not CDC has a figure for them.
   - **ok**: exact. **warn**: any other difference, listed in the run report. A short list of acknowledged differences (against today's fixture, 2015 national at −1 and 2025 national at +1) keeps warnings from repeating every run. All five replayed releases also warned on 2022, at +4 to +57 rows, because they predate CDC's November 2026 sala, whose 2022 table matches today's file.
   - **pending**: CDC has closed a year that the release doesn't cover yet and no accepted release had it. Not a failure; datosabiertos adds a year months after CDC closes it. From December 31 of the following year, a year still missing becomes a warning. A year that an accepted release had is never pending; its absence is a hold.
   - **hold** the release out of the panel for a person to review only when a year in the last accepted release is gone, a pilot department-year with more than 25 rows there is gone, a pilot department has 0 rows where CDC's figure is above 25, or a difference is both above 25 rows and above 1% (unrounded). The floor keeps small pilot years (Lambayeque 2018 has 4 rows) from tripping on CDC's routine 4 to 8 row revisions. No release so far would have been held.
   - Years and geographies with no closed figure from a table in `official_totals.csv` are reported as unvalidated, not failed.
   - A held release that is later accepted keeps `available_at` = its release time (#9).
   - `official_totals.csv` is the starting fixture, extended from each new sala's prior-year columns. This catches a dropped pilot department, a non-pilot department large enough to move the national count past the threshold, or a year loaded twice. #9's release-to-release check misses these if the previous release was already wrong.
2. **Never validate live values against the closed file expecting equality.** Closed annual totals ran 3.3 to 21% below live year-end totals nationally in the years checked, and up to 65% below for a single department and year. #9's "5 to 19%" measured something else (settled weeks mid-season in 2023, nationally), and the department spread is much wider.
3. **Ship the closure record as a small static table next to the panel.** One row per published figure: year, geography (national and pilot only), stage (live or closed), source, the source date and its basis, geography basis (department or health directorate), table type (table, summary chart or text), total and C/P where printed. Keeping summary-chart rows with their type lets a reader see where CDC disagrees with itself without mistaking them for the reference figure. No derived ratios; shrink rates and "kept" shares are the modeler's to compute. The source dates are PDF timestamps, which are lower bounds on publication, so `available_at` can't simply copy them. The spec sets the rule: for figures captured from now on, the archiver's capture time; for historical figures, a conservative date the spec chooses, flagged as estimated. Before snapshot capture began in November 2026 (#3), this table is the main record of how much each year shrank at closure by department. The Mills 2023 SE 19 extract and the WHO and PAHO live counts add national detail only.
4. **2025 is a valid baseline year.** It covers the full onset year and agrees with CDC within one row; it is small.

## For the gap register

- Nothing new. Whether cases notified outside their department are filed under their own district, moved or dropped is part of #21's open question on what `ubigeo` means. #10's bulletins can't settle it, for the reason above.

## Decisions needed

1. Release check: the rule in recommendation 1 (recommended)? It runs at panel ingest and never stops capture. It warns on any difference, marks years not yet loaded as pending, and holds a release out of the panel only when a year, or a pilot department-year with more than 25 rows, disappears relative to the last accepted release, a pilot department goes missing where CDC's figure is above 25, or a difference exceeds both 25 rows and 1%. Or block at more than 2 rows, as first proposed? The replay shows that would have blocked every release.
2. Closure table: ship the published live and closed figures (national and pilot, with source date and basis, geography basis, table type, no derived ratios) as a static table next to the panel (recommended), or keep them in docs only?

## Follow-ups (outside #10)

- The archiver should keep a datosabiertos release that fails a structural check, flagged for review, instead of dropping it. Only a truncated download should be discarded.
- The weekly production run (on the map's "not yet specified" list) should take recommendation 1 as an input on what happens when a source fails a check.
- Who extends `official_totals.csv` each year, and how, is for `/to-spec`.
- #9's `load.py` reads the 2026-10-22 release from `~/Downloads/`.

## Reproduce

The scripts read the parquet files that #9's loader writes. The loader lives on branch `prototype/case-file-regimes` and finds `data/` relative to its own location, so it has to sit at `prototypes/case-file-regimes/load.py` inside a checkout that has `data/`. It also reads the 2026-10-22 release from `~/Downloads/`. From that checkout:

```sh
mkdir -p prototypes/case-file-regimes
git show prototype/case-file-regimes:prototypes/case-file-regimes/load.py > prototypes/case-file-regimes/load.py
uv run prototypes/case-file-regimes/load.py      # five releases to parquet (#9), about 1 min
rm prototypes/case-file-regimes/load.py          # unless you are on #9's branch
```

Then, from this branch (set `DENGUE_DATA` only if `data/` isn't next to this checkout):

```sh
export DENGUE_DATA=/path/to/checkout/with/data
uv run prototypes/case-file-totals/compare.py    # every table in this doc
uv run prototypes/case-file-totals/charts.py     # the figure
```

Sources, all gitignored under `data/raw/`:

- Bulletins: `dge-boletines-2008-2014/b_2011_52.pdf`, `b_2012_52.pdf`; `dge-boletines-pdfs/boletin_2015_SE52.pdf`, `boletin_2025_SE53.pdf`; `dge-boletines-2016-2024/` (2016 and 2017 SE 52 from `dge.gob.pe/portal/docs/vigilancia/boletines/<year>/52.pdf`, 2024 SE 52 from `epipublic.dge.gob.pe/uploads/boletin/boletin_202452_30_101117.pdf`, fetched 2026-11-29).
- Dengue reports and salas: `cdc-dengue-semanal/dengue-2022-52.pdf`, `dengue-2023-52.pdf`, `dengue-semanal-2024-19.pdf`; `dge-sala-dengue-pdfs/2020_SE53_dengue.pdf`, `2026_SE44_dengue.pdf`.
- Secondary: `who-global-dengue/dengue-global-data-2026-09-18.xlsx`, `opendengue-v1.3.1-full/`.

The 2018 SE 52 bulletin (2017's closed column) timed out and isn't used; three later CDC reports give the same 2017 closed figures. The 2024 SE 52 sala in `cdc-sala-dengue/` is a truncated download, and that folder's PDFs have no text layer.
