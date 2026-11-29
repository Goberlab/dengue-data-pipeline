# The case file's annual totals against CDC Perú's published figures

Prototype for ticket [#10](https://github.com/Goberlab/dengue-data-pipeline/issues/10). Scripts and the hand-copied official figures are in [`prototypes/case-file-totals/`](../../prototypes/case-file-totals/). Every number below comes from `compare.py`, run on 2026-11-29 against the live file `datos_abiertos_vigilancia_dengue_2000_2025_0.csv` (Last-Modified 2026-10-22) and its four earlier releases.

## Short answer

Yes, exactly, once you compare like with like. CDC publishes two different numbers for each year, and the file matches one of them.

- **Closed figures match to the row.** A later CDC report's prior-year column is the closed database. 19 of 21 such figures equal the file's row count exactly, nationally and for Piura, Tumbes and Lambayeque. The other two differ by 1 row (2025 national, 35,852 against 35,853) and 76 rows (2016, which the 2017 bulletin took from an earlier release, see below).
- **Live year-end figures are always higher.** The current-year column of a year's last bulletin is what surveillance held before closure. The file sits below it in all 30 comparisons. Nationally the gap is 3.3% to 21%. For a single pilot department and year it runs from 0.2% to 65%.
- **The gap is probables discarded at closure.** Confirmed counts rise between the two (some probables get confirmed); probable counts collapse. Of the live probables, 32 to 84% survive closure nationally, and anywhere from 0 to 100% in a given pilot department.

![Closed file vs live year-end count](case-file-totals/live-vs-closed.png)

For the ticket's two side questions:

- **Duplicates.** CDC's closed totals equal the file's row count, exact copies included. CDC counts every row as a case. Totals alone can't prove the copies are distinct patients, since a double entry in CDC's database would sit in CDC's totals too. That part rests on #9's case-ID test (99.2% of copies matched by distinct GERESA Loreto IDs). What the totals do rule out is any deduplication between CDC's figures and the published file.
- **Recent years are complete.** 2023, 2024 and 2025 each equal CDC's closed figure. 2025 has rows in all 53 onset weeks with a normal end-of-year tail (200 to 380 a week from SE 37 on). CDC's own live count at 2025 SE 53 was 39,211, so 2025 is a small season after the 2024 record, not a partial year.

## The two numbers CDC publishes

| Vintage | Where it comes from | What it is |
|---|---|---|
| Live year-end | Current-year column of the year's SE 52 or 53 bulletin, sala or dengue report | Surveillance before closure: confirmed plus probables still pending |
| Closed | Prior-year columns of any report published after the closure deadline (SE 9 of the next year, DS 046) | The closed database, the same one datosabiertos publishes |

The switch is visible in CDC's own reports. The 2023 SE 52 report gave 274,246 cases for 2023. The 2024 SE 19 report, published 2024-05-20, gave 256,641 for the same year, which is the file's count. Every later report repeats 256,641.

## Ticket years, side by side

Closed = the file's row count, release 2026-10-22. Live = CDC's year-end report for that year. "Kept" is the share of live probables still in the file as C or P, assuming no live confirmed case is dropped (the file's confirmed count is at or above the live one in every row with both).

| Year | Geography | Live year-end | Closed (file) | Gap | Live P share | Kept | CDC closed figure |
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

The script also covers national 2015, 2016, 2020 and 2022, and the pilot in 2020 and 2022. The worst pilot gaps are there: Tumbes 2022 went from 2,084 live to 723 closed (−65%), keeping 22 of 1,383 probables. Piura 2020 went from 208 to 125.

How hard closure cuts depends on the department and the year, not on a national rule. In 2023 Piura kept 96% of its probables and Lambayeque 1%. Tumbes kept nearly all in 2020 and 2% in 2022. The live probable share predicts the size of the cut only loosely.

## Smaller findings

**The 2016 mismatch is a later release, not a disagreement.** The 2017 bulletin gives 25,236 for 2016. The July 2024 release of the file has exactly 25,236 rows for 2016; the December 2024 release dropped 76 of them, and every later release has 25,160. #9 found the same release dropping 193 rows from 2015.

**A year enters the file 10 to 12 months after it ends.** CDC's figures were closed by May 2024 for 2023, but 2023 first appears in the 2024-12-11 release, 2024 in 2025-12-16 and 2025 in 2026-10-21. After that a year moves by at most a few rows (table 3 in `compare.py`).

**Secondary sources mix vintages.** WHO's global dengue file (downloaded 2026-09-18) holds the live count for 2017 (76,093) and 2025 (39,211) but the closed count for 2023 and 2024. OpenDengue's national series comes from PAHO and tracks the live count (76,223 vs 76,093 for 2017, 275,881 vs 274,246 for 2023, 280,726 exactly for 2024); its Admin2 rows for the pilot match the closed file within 12 cases. Its 2011 national figure (31,439, MOH) matches neither CDC number. Any validation against these has to pick the matching vintage first.

**Bulletins and salas cut departments differently.** The weekly bulletin's Tabla 2-A splits Piura into three notifying directorates (Piura, Luciano Castillo, Morropón-Huancabamba) and labels rows by health directorate. The salas use departments, and their closed columns match the file's `ubigeo` prefix exactly. In the file, `diresa` and the `ubigeo` department disagree on only 55 of 1,065,274 rows (23 more have no `diresa`), so the file can't show whether part of a live-versus-closed department gap is cases moved between departments. National totals are unaffected.

**Transcription notes.** The 2011 SE 52 bulletin tabulates by directorate (Tabla 3), with C, P and discarded columns; its narrative text gives the same Piura and Tumbes figures. The 2024 SE 52 bulletin's Tabla 1 has a duplicated text layer, so I took its 2024 figures from Tabla 1 and checked them against the Tabla 2-A Perú row (280,726 both ways). The 2026 SE 44 sala's text layer is broken by its watermark; the 2020 and 2025 national values were read from the rendered page.

## Recommendations for the spec

1. **Gate each new datosabiertos release on CDC's closed totals.** For every closed year, national and pilot row counts must equal CDC's latest published closed figure, within 2 rows. `official_totals.csv` is the fixture, extended each year from the next sala's prior-year columns. This catches a dropped department or a year loaded twice, which #9's release-to-release check only catches if the previous release was right.
2. **Never validate live values against the closed file expecting equality.** Expect live counts to exceed closed ones by 3 to 21% nationally and by up to 65% for a department and year. #9's "5 to 19% for settled weeks" holds nationally but is too narrow per department.
3. **Treat this table as the only record of closure's size before snapshots start.** Bulletins give live year-end counts by department back to 2011; snapshot capture (#3) only began in November 2026. Ship the live and closed department-year totals as a small static table next to the panel, so the modeler can see how much a live year shrank at closure. It holds no district or week detail, so it can't correct anything by itself.
4. **2025 is a valid baseline year.** It is complete; it is small.

## Decisions needed

1. Release gate: block ingest when a closed year's total differs from CDC's published closed figure by more than 2 rows (recommended), or only warn?
2. Closure table: ship live versus closed department-year totals as a static table next to the panel (recommended), or keep them in docs only?

## Reproduce

```sh
uv run prototypes/case-file-regimes/load.py     # five releases to parquet (from #9), about 1 min
uv run prototypes/case-file-totals/compare.py   # every table in this doc
uv run prototypes/case-file-totals/charts.py    # the figure
```

Sources, all gitignored under `data/raw/`:

- Bulletins: `dge-boletines-2008-2014/b_2011_52.pdf`, `b_2012_52.pdf`; `dge-boletines-pdfs/boletin_2015_SE52.pdf`, `boletin_2025_SE53.pdf`; `dge-boletines-2016-2024/` (2016 and 2017 SE 52 from `dge.gob.pe/portal/docs/vigilancia/boletines/<year>/52.pdf`, 2024 SE 52 from `epipublic.dge.gob.pe/uploads/boletin/boletin_202452_30_101117.pdf`, fetched 2026-11-29).
- Dengue reports and salas: `cdc-dengue-semanal/dengue-2022-52.pdf`, `dengue-2023-52.pdf`, `dengue-semanal-2024-19.pdf`; `dge-sala-dengue-pdfs/2020_SE53_dengue.pdf`, `2026_SE44_dengue.pdf`.
- Secondary: `who-global-dengue/dengue-global-data-2026-09-18.xlsx`, `opendengue-v1.3.1-full/`.

The 2018 SE 52 bulletin (2017's closed column) timed out and isn't used; three later CDC reports give the same 2017 closed figures. The 2024 SE 52 sala in `cdc-sala-dengue/` is a truncated download, and that folder's PDFs have no text layer.
