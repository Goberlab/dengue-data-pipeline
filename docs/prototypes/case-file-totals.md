# The case file's annual totals against CDC Perú's published figures

Prototype for ticket [#10](https://github.com/Goberlab/dengue-data-pipeline/issues/10). Scripts and the hand-copied official figures are in [`prototypes/case-file-totals/`](../../prototypes/case-file-totals/). Every number below comes from `compare.py`, run on 2026-11-29 against the live file `datos_abiertos_vigilancia_dengue_2000_2025_0.csv` (Last-Modified 2026-10-22) and its four earlier releases. Reviewed by a three-model council (Opus 5.5, GPT-6.1 Sol, Gemini 4 Neon); their corrections are folded in.

## Short answer

Yes, once you compare like with like. CDC publishes two different numbers for each year, and the file matches one of them.

- **The file equals CDC's latest closed figure.** A CDC report published after a year's closure gives that year's closed count in its prior-year columns. Taking the latest such figure for each year and geography, 22 of 25 equal the file's row count exactly, nationally and for Piura, Tumbes and Lambayeque. The other three are off by 1 to 3 rows (2015, 2019 and 2025 national).
- **CDC's closed figures still move a little.** Earlier closed figures for the same year can differ from the latest one by up to 76 rows. 2022 national was 63,168 in CDC's 2024 reports and 63,217 in the November 2026 sala. One PDF even disagrees with itself: the 2020 SE 53 sala prints 25,187 for 2016 on its first page and 25,160 in its department table.
- **Live year-end figures are always higher.** The current-year column of a year's last bulletin is what surveillance held before closure. The file is below it in all 30 comparisons. Nationally the closed count is 3.3 to 21% below live (live is 3.4 to 26.7% above closed). For one pilot department in one year, closed runs 0.2 to 65% below live (live up to 188% above, Tumbes 2022).
- **Most of the gap is probables leaving at closure.** Probable counts collapse between the two, and confirmed counts usually rise as some probables get confirmed. Not always: Lambayeque had 2,400 confirmed at the 2022 year end and 2,385 in the file. Totals can't follow individual cases, so they can't separate discarded probables from late additions or cases moved between departments.

![Closed file vs live year-end count](case-file-totals/live-vs-closed.png)

For the ticket's two side questions:

- **Duplicates.** CDC's closed totals equal the file's row count, exact copies included. CDC counts every row as a case. Totals alone can't prove the copies are distinct patients, since a double entry in CDC's database would sit in CDC's totals too. That part rests on #9's case-ID test (99.2% of copies matched by distinct GERESA Loreto IDs). What the totals do rule out is any deduplication between CDC's figures and the published file.
- **No sign that a recent year is cut short.** 2023 and 2024 equal CDC's closed figure; 2025 agrees within one row. 2025 has rows in all 53 onset weeks with a normal end-of-year tail (200 to 380 a week from SE 37 on). CDC's own live count at 2025 SE 53 was 39,211, so 2025 is a small season after the 2024 record, not a partial year. This says the file holds all of what CDC counted, not that CDC caught every case.

## The two numbers CDC publishes

| Vintage | Where it comes from | What it is |
|---|---|---|
| Live year-end | Current-year column of the year's SE 52 or 53 bulletin, sala or dengue report | Surveillance before closure: confirmed plus probables still pending |
| Closed | Prior-year columns of a report published after the closure deadline (SE 9 of the next year, DS 046) | The closed database, the same one datosabiertos publishes, give or take later CDC revisions |

The switch is visible in CDC's own reports. The 2023 SE 52 report gave 274,246 cases for 2023. The 2024 SE 19 report, published 2024-05-20, gave 256,641 for the same year, which is the file's count. Every later report repeats 256,641.

## Ticket years, side by side

Closed = the file's row count, release 2026-10-22. Live = CDC's year-end report for that year. Gap = (closed − live) / live. "Kept" is a rough share of live probables still in the file as C or P. It assumes no live confirmed case left, none arrived late and none moved department, so treat it as an estimate. Live pilot figures for 2011, 2024 and 2025 come from bulletin tables by notifying directorate (Piura is the sum of three directorates); the rest are by department.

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

**The December 2024 release removed 444 rows with an unknown place of infection.** The July 2024 release had 444 rows with `ubigeo` 999999 (`diresa` 99, no department) across 2009 to 2022, 193 of them in 2015 and 76 in 2016. The December 2024 release dropped exactly those, and no later release has any. CDC's own closed figures already excluded them: the 2020 SE 53 sala gives 25,160 for 2016, the count without them. The 2017 bulletin's 25,236 for 2016 matches the count with them, which the July 2024 release still carried.

**After that cleanup, a closed year barely moves.** From the 2024-12-11 release on, no closed year's national count changed by more than 1 row between releases (table 5 in `compare.py`).

**A year enters the file about 10 to 11.5 months after it ends.** CDC's figures were closed by May 2024 for 2023, but 2023 first appears in the 2024-12-11 release, 2024 in 2025-12-16 and 2025 in 2026-10-21.

**A release check replayed on the five releases.** Table 4 compares each release with the CDC closed figures already published on its release date, using the latest one for each year and geography. The July 2024 release is off by up to 192 rows (0.54%, the 999999 rows). Every later release is off by at most 49 rows nationally (2022) and 8 in the pilot, never more than 0.17%. A check that blocked at more than 2 rows would have stopped every release.

**Secondary sources mix vintages.** WHO's global dengue file (downloaded 2026-09-18) holds the live count for 2017 (76,093) and 2025 (39,211) but the closed count for 2023 and 2024. OpenDengue's national series comes from PAHO and tracks the live count (76,223 vs 76,093 for 2017, 275,881 vs 274,246 for 2023, 280,726 exactly for 2024); its Admin2 rows for the pilot match the closed file within 12 cases. Its 2011 national figure (31,439, MOH) matches neither CDC number. Any validation against these has to pick the matching vintage first.

**Bulletins and salas cut departments differently, and imported cases barely show in either.** The weekly bulletin's Tabla 2-A counts by notifying directorate and splits Piura into three (Piura, Luciano Castillo, Morropón-Huancabamba). The salas use departments, and their closed columns match the file's `ubigeo` prefix exactly. #11 asked whether bulletins counting imported cases where they were notified run above the file in non-endemic regions. They barely do: the live 2024 bulletin has Tacna 0, Moquegua 0 and Arequipa 50 (file 21), and Lima's DIRIS plus Lima Región sum to 88,104 against 87,864 in the file. The 2025 bulletin has 0 for all three. So the near-absence of cross-department cases that #11 found is already in CDC's live notification counts, not something the open file removes. Whether NotiWeb files imported cases under the infection side or they go unnotified, these sources can't say.

**Transcription notes.** The 2011 SE 52 bulletin tabulates by directorate (Tabla 3), with C, P and discarded columns; its narrative text gives the same Piura and Tumbes figures. The 2024 SE 52 bulletin's Tabla 1 has a duplicated text layer, so I took its 2024 figures from Tabla 1 and checked them against the Tabla 2-A Perú row (280,726 both ways). The 2026 SE 44 sala's text layer is broken by its watermark; the 2020 and 2025 national values were read from the rendered page. `published` is the PDF's creation date where it has one; the two CDC dengue reports without one carry the month only.

## Recommendations for the spec

1. **Check each new datosabiertos release against CDC's closed totals, without ever losing the release.**
   - The archiver always stores the raw release first, whatever the check says. Its datosabiertos checks already fail the run (`archiver/README.md`), and datosabiertos overwrites the file in place, so a check that stopped capture would lose that release for good.
   - Compare each closed year's national and pilot row counts with the latest CDC closed figure published before the release. Years the fixture doesn't cover yet (2000 to 2010, most pilot years before 2017) are reported as unvalidated, not failed.
   - Warn on any nonzero difference, and list it in the run report.
   - Hold the release out of the panel for a person to review only on gross failure: a closed year or pilot department missing, a year duplicated, or a difference above 1%. No release so far would have been held.
   - A held release that is later accepted keeps `available_at` = its release time (#9).
   - `official_totals.csv` is the starting fixture, extended from each new sala's prior-year columns. This catches a dropped department or a year loaded twice, which #9's release-to-release check misses if the previous release was already wrong.
2. **Never validate live values against the closed file expecting equality.** Closed annual totals ran 3.3 to 21% below live year-end totals nationally in the years checked, and up to 65% below for a single department and year. #9's "5 to 19%" measured something else (settled weeks mid-season in 2023, nationally), and the department spread is much wider.
3. **Ship the closure record as a small static table next to the panel.** One row per published figure: year, geography (national and pilot only), vintage (live or closed), source, `published` as its `available_at`, geography basis (department or notifying directorate), total and C/P where printed. No derived ratios; shrink rates and "kept" shares are the modeler's to compute. Before snapshot capture began in November 2026 (#3), it is the main record of how much each year shrank at closure by department. The Mills 2023 SE 19 extract and the WHO and PAHO live counts add national detail only.
4. **2025 is a valid baseline year.** It covers the full onset year and agrees with CDC within one row; it is small.

## For the gap register

- Whether cases notified outside their department of infection are filed under the infection-side directorate or never notified. CDC's live bulletins and the open file agree that almost none exist, so the open file isn't dropping them. A CDC Perú query would settle where they go.

## Decisions needed

1. Release check: warn on any difference and hold a release out of the panel only on gross failure (missing year or department, duplicated year, or more than 1%), with the raw release always archived (recommended)? Or block at more than 2 rows, as first proposed? The replay shows that would have blocked every release.
2. Closure table: ship the published live and closed figures (national and pilot, with `published` and geography basis, no derived ratios) as a static table next to the panel (recommended), or keep them in docs only?

## Reproduce

The scripts read the parquet files that #9's loader writes. The loader lives on branch `prototype/case-file-regimes`, and the data folder is gitignored, so run from a checkout that has `data/`, or point `DENGUE_DATA` at it:

```sh
git show prototype/case-file-regimes:prototypes/case-file-regimes/load.py > /tmp/load.py
uv run /tmp/load.py                              # five releases to parquet (#9), about 1 min; run from the checkout with data/
export DENGUE_DATA=/path/to/dengue-data-pipeline/data   # only if data/ isn't next to this checkout
uv run prototypes/case-file-totals/compare.py    # every table in this doc
uv run prototypes/case-file-totals/charts.py     # the figure
```

Sources, all gitignored under `data/raw/`:

- Bulletins: `dge-boletines-2008-2014/b_2011_52.pdf`, `b_2012_52.pdf`; `dge-boletines-pdfs/boletin_2015_SE52.pdf`, `boletin_2025_SE53.pdf`; `dge-boletines-2016-2024/` (2016 and 2017 SE 52 from `dge.gob.pe/portal/docs/vigilancia/boletines/<year>/52.pdf`, 2024 SE 52 from `epipublic.dge.gob.pe/uploads/boletin/boletin_202452_30_101117.pdf`, fetched 2026-11-29).
- Dengue reports and salas: `cdc-dengue-semanal/dengue-2022-52.pdf`, `dengue-2023-52.pdf`, `dengue-semanal-2024-19.pdf`; `dge-sala-dengue-pdfs/2020_SE53_dengue.pdf`, `2026_SE44_dengue.pdf`.
- Secondary: `who-global-dengue/dengue-global-data-2026-09-18.xlsx`, `opendengue-v1.3.1-full/`.

The 2018 SE 52 bulletin (2017's closed column) timed out and isn't used; three later CDC reports give the same 2017 closed figures. The 2024 SE 52 sala in `cdc-sala-dengue/` is a truncated download, and that folder's PDFs have no text layer.
