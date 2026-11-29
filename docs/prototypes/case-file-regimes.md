# Case classes, coding and surveillance practice in the national case file, 2000 to 2025

Prototype for ticket [#9](https://github.com/Goberlab/dengue-data-pipeline/issues/9). Scripts are in [`prototypes/case-file-regimes/`](../../prototypes/case-file-regimes/). Every number below comes from `analyze.py`, run on 2026-11-29 against the live file `datos_abiertos_vigilancia_dengue_2000_2025_0.csv` (SHA-256 `7865e8b2…abb8ba`, Last-Modified 2026-10-22) and the four earlier releases in `data/raw/datosabiertos-dengue-prior-versions-20261123/`.

## Short answer

The datosabiertos file is CDC Perú's database after annual closure, not what surveillance showed during the year. Closure resolves probable cases into confirmed or discarded, and how hard it did so changed over time. That, more than the written case definitions, drives the `tipo_dx` regimes:

- 2000 to 2008: closure left most probables as probable (47 to 94% of rows).
- 2009 to 2014: closure resolved nearly all of them. The 2009 year-end bulletin showed 8,813 probables; the closed file has 12.
- 2015 to 2022: 9 to 28% stay probable, driven by a few departments (Ica, Loreto, Ucayali, Tumbes in 2020).
- 2023 to 2025: under 2% stay probable.

So a confirmed-only series is not comparable across years. Confirmed plus probable is.

The written rules changed less than the data suggests. Probable has been the entry status for dengue since at least 2010. Suspected cases are not notified at all, which is why the file has no `S` rows. Confirmation by epidemiological link during outbreaks has been allowed since 2010, so the 2025 norm only narrows it. The A97 severity codes on every row, 2000 included, come from a 2010 directive that recoded older cases backwards.

Exact duplicate rows are distinct patients and must all be counted. A GERESA Loreto line list with case IDs matches 99.2% of the Loreto rows that sit in identical-row groups. Official totals and the live Observatorio counts include them.

Closed counts are not what was known live. At year end the live count ran 2 to 14% above the closed count. Mid-season in 2023, settled weeks ran 8 to 19% above it. Confirmed counts only grow after the fact; probables get confirmed or discarded.

## What the file is

DS 046 ([RM 506-2012/MINSA](../../data/raw/minsa-ds046/RM506-2012.txt), §6.3) sets the annual closure. Each region does the final classification of probable cases within four weeks of notification, closes its database in the last epi-week of the year, and sends it to the national office by epi-week 9 of the next year. The datosabiertos file is that closed database, published once a year:

- The prior-year column of each year-end bulletin equals the file exactly. The 2012 bulletin's 2011 column is 3,508 + 176 + 24,400 = 28,084, which is the file's 2011 row count. The 2013 bulletin gives 28,505 for 2012 (file: 28,505) and the 2014 bulletin gives 13,092 for 2013 (file: 13,091). The 2025 SE 53 bulletin's 2024 column matches cell for cell: 240,833 C and 3,910 P without alarm signs, 25,811 C and 241 P with them.
- The current-year column runs above the closed file (table 7 in `analyze.py`):

| Year | Year-end bulletin, C + P | Closed file | Bulletin above file |
|---|---|---|---|
| 2008 | 13,118 (dengue clásico only) | 12,824 | +2.3% |
| 2009 | 15,308 (dengue clásico only) | 13,407 | +14.2% |
| 2010 | 18,546 (without alarm signs only) | 16,842 | +10.1% |
| 2012 | 29,964 | 28,505 | +5.1% |
| 2013 | 13,833 | 13,091 | +5.7% |
| 2014 | 18,928 | 17,234 | +9.8% |
| 2025 | 39,018 (without and with alarm signs) | 35,668 (same two forms) | +9.4% |

Sources: CDC Perú Boletín Epidemiológico SE 52 for 2008 to 2014 (`https://www.dge.gob.pe/portal/docs/vigilancia/boletines/<year>/52.pdf`, saved in `data/raw/dge-boletines-2008-2014/`) and the 2025 SE 53 bulletin.

Once a year is in the file it barely moves. Between the July 2024 and December 2024 releases, 12,019 of 12,463 changed rows were respelled province or district names with the same ubigeo, and 1 to 193 rows a year were dropped from 2009 to 2022 (193 in 2015). Every later release changed at most 40 rows in any past year. The 2026-10-21 and 2026-10-22 releases are identical on their shared columns; the second only adds `tipo_dx` back.

## Regime calendar

Dates are of signature or publication. "File" is what the change does to the closed file.

| From | To | What changed | Effect in the file | Evidence |
|---|---|---|---|---|
| 2000 | 2008 | Classes dengue clásico and dengue hemorrágico. From 2004, Directiva 064-MINSA/OGE-V.01 on febrile and probable dengue cases (RM 557-2004, repealed by RM 658-2010). | P is 47 to 94% of rows. Every row already carries an A97 code. | Table 1 |
| 2008 | 2008 | P drops to 0 in every department except Loreto (83%) and San Martín (6%). No norm found. | 2008 P is almost all Loreto. | Table 1b |
| 2009 | 2014 | Closure resolves nearly all probables. No norm found; closure practice. | 0 to 12 P rows a year. C in these years includes cases that would be P in other years. | Tables 1, 7; 2009 bulletin: 6,495 C, 8,813 P, 5,246 discarded |
| 2010-08 | 2025-07 | DS 037-MINSA/DGE-V.01 ([RM 658-2010](https://www.gob.pe/institucion/minsa/normas-legales/244906-658-2010-minsa)). WHO 2009 classification; codes A97.0, A97.1, A97.2 (§6.2.5); old clásico cases recoded as with or without alarm signs, hemorrágico as grave (§6.2.6); suspected cases not notified (§6.2.2); confirmation by epidemiological link during outbreaks, except severe cases (§5.2.3.2). | A97 on all years. A97.1 is 0 to 0.8% before 2011. No `S` rows ever. | [DS 037 text](https://www.hdhuacho.gob.pe/WEB/descargas_epi/vigilancia/VE007.pdf), pp. 44 to 48 |
| 2010 SE 44 | | Regions start notifying cases with alarm signs. | A97.1 jumps from 0.8% (2010) to 12.5% (2011). | 2010 SE 52 bulletin |
| 2011-02 | | Clinical guide [RM 087-2011](https://www.dge.gob.pe/portal/docs/tools/dengue/4.GuiaMINSAA-DGSP.pdf) uses the same classification. | Same as above. | |
| 2012 | | DS 046 (RM 506-2012): four-week final classification, annual closure, database to the national office by SE 9. | The file is the closed database. | §6.3 |
| 2015 | 2022 | P stays after closure again. Coincides with chikungunya surveillance (DS 057, RM 734-2014). No dengue norm change found. | P 9 to 28%, concentrated by department: Ica 37 to 94% through 2022, Loreto 14 to 62% from 2016, Ucayali up to 61%. | Table 1c |
| 2016-12 | 2025-07 | NTS 125-MINSA/2016/CDC-INS ([RM 982-2016](https://cdn.www.gob.pe/uploads/document/file/192715/191438_RM-_N_982-2016-MINSA.pdf20180904-20266-jqjjk7.pdf?v=1593817150)). Probable is the entry status; confirmation by RT-PCR, NS1, single IgM in endemic areas, or link in outbreaks; a probable with no sample and no link is discarded (§5.1.37). | No visible break in 2017. | |
| 2017 | | El Niño Costero. | 68,290 cases; pilot 49,999 (Piura 44,275); peak SE 18 nationally and in the pilot. | Table 9 |
| 2019 | | DENV-2 Cosmopolitan first detected, Madre de Dios ([Amorim et al. 2023](https://pubmed.ncbi.nlm.nih.gov/37368743/)); spreads nationally in 2022 ([Bailon et al. 2025](https://www.scielosp.org/article/rpmesp/2024.v41n4/375-384/en/)). | | |
| 2020-03-16 | 2020-06-30 | COVID-19 national quarantine. Labs diverted to SARS-CoV-2. | National P share 3 to 10% in SE 4 to 10, 22 to 46% in SE 12 to 26, 10 to 13% in SE 30 to 32, then 33 to 44% in SE 37 to 42 during the first COVID-19 wave. Tumbes 86% P in SE 12 to 26. | Table 8, figure 3 |
| 2023 | | El Niño Costero and Cyclone Yaku (March 2023) with DENV-2 Cosmopolitan. P falls below 2% and stays there; Ica goes from 37% to 0. | 256,641 cases; pilot 123,654; peak SE 20. | Tables 1c, 9 |
| 2024 | | Record year. | 271,531 cases, peak SE 14; pilot 46,818. 21% of rows are exact copies, by chance. | Tables 2, 9 |
| 2025-07-16 | | NTS 230-MINSA/CDC-2025 ([RM 473-2025](https://www.gob.pe/institucion/minsa/normas-legales/6965655-473-2025-minsa)) repeals NTS 125 and DS 037. Link confirmation narrowed to 200 m and onset within 2 prior weeks, only when no other arbovirus co-circulates, never for alarm-sign or severe cases. Rapid NS1/IgM tests no longer confirm; positives enter as probable. | 2025 is too small (35,853 cases, 0.6% P) to show an effect. The norm should push the live P share up from 2026. | NTS 230 §5.1.33, §5.1.52 |
| 2009 SE 53 | | 81 rows in a week that does not exist: 2009 had 52 epi-weeks. 59 are Loreto. | Counting 7-day weeks on from 2009 SE 1 (from 2009-01-04), week 53 is 2010-01-03 to 01-09, which is 2010 SE 1. | Table 5 |

The other week-53 rows fall in real 53-week years: 2003 (27), 2008 (380), 2014 (232), 2020 (1,183), 2025 (337).

![Probable share by year](case-file-regimes/p-share-by-year.png)

## Case class

`tipo_dx` holds only C and P. That is by rule, not by filtering: DS 037 §6.2.2 says suspected cases are not notified, and NTS 125 and NTS 230 make probable the first dengue status. The dictionary's `S = Sospechoso` is shared boilerplate from other diseases. Discarded cases are removed at closure.

What a "C" means depends on the closure regime. In 2009 the year-end bulletin had 6,495 confirmed, 8,813 probable and 5,246 discarded dengue clásico cases. The closed file has 13,395 C and 12 P. Closure therefore confirmed about 6,900 probables and dropped about 1,900. In 2010 the bulletin had 11,253 C and 7,293 P without alarm signs; the file has 16,842 C and 0 P. A model trained on confirmed cases would see a jump in 2009 that is bookkeeping.

The CDC extract frozen at 2023 SE 19 (Mills et al.) confirms the source database is the same. For 2010 to 2022 it matches the file to within 40 cases per class per year. It also had no probables for 2010 and 2011.

## Severity coding

Every row uses A97.0, A97.1 or A97.2, never A90 or A91. WHO added A97 to ICD-10 only in the 2016 version (ratified October 2013), but DS 037 adopted it for Peru in August 2010 and ordered old cases recoded. In practice clásico went to A97.0 and hemorrágico to A97.2. The split between without and with alarm signs is meaningless before 2011. `enfermedad` is the text label of `diagnostic` and carries no extra information; only its spelling drifts between releases (SEÑALES or SIGNOS).

## Closed counts versus live counts

The 2023 SE 19 extract shows what CDC had mid-season. For onset weeks 1 to 17, the closed file is 7.5 to 18.9% lower than the snapshot. Week 18 is 2.1% higher and week 19 is 80% higher, from late reports. In the snapshot, 41,791 of 83,693 cases in weeks 1 to 19 were probable (50%); in the closed file, 1,589 of 81,666 are (2%).

Department by department, confirmed counts in the closed file are never below the snapshot. The drop is all probables being discarded: Loreto −32%, La Libertad −32%, Ucayali −27%, Tumbes −22%, Piura −18% for onset weeks 1 to 15. Where testing caught up, probables became confirmed: in Piura, 7,037 probables and 4,878 confirmed became 9,784 confirmed.

![2023 snapshot vs closed file](case-file-regimes/snapshot-2023-vs-closed.png)

The live source behaves the same way today. In #3, the Observatorio showed Piura district at 511 confirmed and 505 probable for 2026 SE 1 to 45.

## COVID-19 in the pilot

![2020 probable share](case-file-regimes/covid-2020-p-share.png)

The clearest COVID-19 signature is in the case class, not the counts. Nationally, counts did not drop at SE 12 (1,190 in SE 11, 1,001 in SE 12, 1,442 in SE 16). The probable share went from 3 to 10% to 22 to 46%, fell back as the season ended, and rose again to 44% during the first COVID-19 wave.

- Tumbes: the 2020 season kept growing through the quarantine (512 and 590 cases in the four-week blocks from SE 13 and SE 17). 86% of quarantine-week cases stayed probable, against 66% outside it and 0 to 1% in 2019.
- Piura: a small 2020 season (125 cases, against 70 in 2019 and 4,072 in 2021). [Plasencia-Dueñas et al. 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8661613/) found Piura the only endemic region whose incidence fell during the pandemic (IRR 0.83 adjusted) and raise under-reporting as one explanation.
- Lambayeque: 568 cases in 2020 against 770 in 2019, almost all confirmed. [Zhou-Chau et al. 2025](http://www.scielo.org.pe/scielo.php?pid=S2308-05312025000100107&script=sci_arttext&tlng=es) found median notification delay grew from 4 to 6 days in Chiclayo and from 4 to 8.5 in Ferreñafe, correlated with COVID-19 cases (p = 0.042).

The file cannot separate under-reporting from a real low season, because there is no denominator such as febrile visits or tests run. The probable share and notification delays are the measurable effects.

## Duplicates

14.0% of rows (148,787) are exact copies of another row on all 15 columns, and 22.9% sit in an identical-row group. Groups reach 27 rows. The share follows outbreak size: 39.2% in 2011, 21.1% in 2024, 2.4% in 2018.

The rows are distinct patients. The file only has district, onset week, age in years, sex, locality and severity, so in a big outbreak many patients share all of them. Three tests:

1. Case IDs. The GERESA Loreto line list (Carcamo et al. 2025, obtained by public-information request, with a case `id`) covers 2000 to 2021. For each district, year, week, age and sex, I counted national rows against distinct GERESA IDs. 99.2% of national rows in identical-row groups are matched one for one by distinct IDs, more than the 97.2% for singleton rows. In Iquitos, 2011 SE 3, the national file has 35 rows for one-year-old boys, 27 of them identical, and GERESA has 41 distinct IDs.
2. Chance. Shuffling onset weeks within each district-year breaks any real duplication but keeps the outbreak's size and age mix. The shuffled file still has 12.8% exact copies, against 14.0% observed. Chance alone explains about nine-tenths of them. The rest fits real clustering, such as the same locality in the same week.
3. Official counts. CDC's bulletins, dashboards and the live Observatorio count every row. The CDC dashboards give 256,641, 271,531 and 35,853 for 2023 to 2025, the file's row counts. The Observatorio matches the file on 99.2% of Piura district-weeks (#3). The live source only gives counts, so deduplication could not be applied at serving time anyway.

## Smaller notes

- 14 rows have impossible ages in years (113 to 71,963,641), 12 of them in 2017. Not a panel concern; flag for any age work.
- `diresa` is the notifying health directorate (31 and 32 both cover Piura), not a department code.
- `localidad` is free text with stray quotes in some releases (`"PSJE. VICTORIA N"51"`). `load.py` splits around it. The ingest step needs the same defence.

## Recommendations for the spec

1. The case count is every row, confirmed plus probable. Carry `cases_confirmed` and `cases_probable` as separate panel values so the modeler can choose, and never present a confirmed-only series across 2009 to 2014.
2. The datosabiertos file is the closed version. Its values get `available_at` = the release's publication time (for 2025, 2026-10-22), never the epi-week. Live values come from Observatorio snapshots and get their snapshot time. Expect closed values 5 to 19% below live values for settled weeks, and above them for the last 2 to 3 weeks.
3. No deduplication of any kind. Monitor each new release instead: rows per year against the previous release, and the exact-copy share against the shuffled baseline. A release that doubles a year shows up there.
4. Re-key the 81 rows of 2009 SE 53 to 2010 SE 1 and keep a flag on them.
5. Ship the regime calendar as a small static table next to the panel: one row per regime with start and end epi-week and a code. The modeler decides whether to use it as a feature, a break or a weight.
6. Treat A97.1 and A97.2 shares as meaningful only from 2011.

## Decisions (2026-11-29)

All four recommendations were accepted on [#9](https://github.com/Goberlab/dengue-data-pipeline/issues/9):

1. Count every row as one case, the way the Observatorio and CDC's bulletins do. No deduplication; monitor each release instead.
2. Re-key the 81 rows of 2009 SE 53 to 2010 SE 1, with a flag.
3. Carry `cases_confirmed` and `cases_probable` as separate panel values.
4. Ship the regime calendar as a static table next to the panel.

## Reproduce

```sh
uv run prototypes/case-file-regimes/load.py      # five releases to parquet, about 1 min
uv run prototypes/case-file-regimes/analyze.py   # every table in this doc
uv run prototypes/case-file-regimes/charts.py    # the three figures
```

Inputs, all gitignored: the live CSV in `~/Downloads/`, the four releases in `data/raw/datosabiertos-dengue-prior-versions-20261123/`, `data/raw/loreto-synchrony/dengue.csv` (GERESA Loreto, from [healthinnovation/loreto_synchrony](https://github.com/healthinnovation/loreto_synchrony)), `data/raw/mills-peru-dengue-province/2010_2021_cases_full_data.csv` (CDC extract frozen at 2023 SE 19, from [cathalmills/peru_dengue_province](https://github.com/cathalmills/peru_dengue_province)), the bulletins in `data/raw/dge-boletines-2008-2014/`, and the norms in `data/raw/case-definition-norms/` and `data/raw/minsa-ds046/`.

## Not settled

- Why closure resolved nearly all probables from 2008 (outside Loreto) to 2014 and stopped doing so in 2015. No norm explains either change. A CDC Perú query would.
- How bulletins dated cases before 2015 (onset or notification week). The year totals agree, so the panel is unaffected.
- The exact ENFEN dates of the 2017 and 2023 coastal El Niño events. The climate panel's Niño 1+2 series carries the timing, so the calendar only needs the year.
