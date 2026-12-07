# Case classes, coding and surveillance practice in the national case file, 2000 to 2025

Prototype for ticket [#9](https://github.com/Goberlab/dengue-data-pipeline/issues/9). Scripts are in [`prototypes/case-file-regimes/`](../../prototypes/case-file-regimes/). Every number below comes from `analyze.py`, run on 2026-11-30 against the live file `datos_abiertos_vigilancia_dengue_2000_2025_0.csv` (SHA-256 `7865e8b2…abb8ba`, Last-Modified 2026-10-22) and the four earlier releases in `data/raw/datosabiertos-dengue-prior-versions-20261123/`. Five rounds of council review on 2026-11-30 and 2026-12-01 corrected several claims and four decisions; see [Decisions](#decisions).

## Short answer

The datosabiertos file is CDC Perú's database after annual closure, not what surveillance showed during the year. Closure resolves probable cases into confirmed or discarded, and how hard it did so changed over time. That, more than the written case definitions, drives the `tipo_dx` regimes:

- 2000 to 2007: closure left most probables as probable (56 to 94% of rows).
- 2008: 47% probable, almost all of it in Loreto.
- 2009 to 2014: closure resolved nearly all of them. The 2009 year-end bulletin showed 8,813 probables; the closed file has 12.
- 2015 to 2022: 9 to 28% stay probable, driven by a few departments: Ica, Loreto, Ucayali, and Tumbes in 2017, 2020 and 2021.
- 2023 to 2025: under 2% stay probable nationally, because the coastal epidemics are large and fully resolved. Loreto keeps 24% and 21% in 2023 and 2024, and Ucayali 13 to 21% through 2025.

The regimes differ by department, so a national calendar is not enough. A confirmed-only series is not comparable across years. Confirmed plus probable is more comparable, but closure also discards cases, and the discard rate changed too: year-end bulletins ran 5 to 14% above the closed file.

The written rules changed less than the data suggests. Probable has been the entry status for dengue since at least 2010. Suspected cases are not notified at all, which is why the file has no `S` rows. Confirmation by epidemiological link during outbreaks has been allowed since 2010, so the 2025 norm only narrows it. The A97 severity codes on every row, 2000 included, come from a 2010 directive that mapped older cases onto the new classes.

Exact duplicate rows are counted, as official totals and the live Observatorio count them. Chance explains most of them: shuffling onset weeks leaves 12.8% exact copies against 14.0% observed. No test can show they are distinct patients, because the national file has no case ID.

Closed counts are not what was known live, and the closed file itself went public late. At year end the live count ran 5 to 14% above the closed count. Mid-season in 2023, settled weeks ran 8 to 23% above it. Confirmed counts mostly grow after the fact, but some department-weeks and district-weeks lose confirmed cases at closure. Each closed year first appears in a public release late in the following year.

## What the file is

DS 046 ([RM 506-2012/MINSA](../../data/raw/minsa-ds046/RM506-2012.txt), §6.3) sets the annual closure. Each region does the final classification of probable cases within four weeks of notification, closes its database in the last epi-week of the year, and sends it to the national office by epi-week 9 of the next year. The datosabiertos file is that closed database:

- The prior-year column of each year-end bulletin checked equals the file to within one row. Four were checked, for 2011, 2012, 2013 and 2024. The 2012 bulletin's 2011 column is 3,508 + 176 + 24,400 = 28,084, which is the file's 2011 row count. The 2013 bulletin gives 28,505 for 2012 (file: 28,505) and the 2014 bulletin gives 13,092 for 2013 (file: 13,091). The 2025 SE 53 bulletin's 2024 column matches cell for cell in all three forms and both classes: 240,833 C and 3,910 P without alarm signs, 25,811 C and 241 P with them, 733 C and 3 P severe.
- The current-year column runs above the closed file. Table 7 compares each bulletin with the same forms and epi-weeks of the file:

| Year | Year-end bulletin, C + P | Closed file, same forms and weeks | Bulletin above file |
|---|---|---|---|
| 2008 | 13,118 (dengue clásico, SE 1 to 52) | 12,414 | +5.7% |
| 2009 | 15,308 (dengue clásico, SE 1 to 52) | 13,396, with the 81 SE 53 rows in SE 1 | +14.3% |
| 2010 | 18,546 (without alarm signs) | 16,669 | +11.3% |
| 2012 | 29,964 | 28,505 | +5.1% |
| 2013 | 13,833 | 13,091 | +5.7% |
| 2014 | 18,928 (SE 1 to 52) | 17,002 | +11.3% |
| 2025 | 39,018 (without and with alarm signs) | 35,668 | +9.4% |

Sources: CDC Perú Boletín Epidemiológico SE 52 for 2008 to 2014 (`https://www.dge.gob.pe/portal/docs/vigilancia/boletines/<year>/52.pdf`, saved in `data/raw/dge-boletines-2008-2014/`) and the 2025 SE 53 bulletin.

When each closed year went public is a separate question. The archived releases show it late in the next year:

| Closed year | Absent from | First archived release with it | With `tipo_dx` |
|---|---|---|---|
| 2023 | 2024-07-17 | 2024-12-11 | 2024-12-11 |
| 2024 | 2024-12-11 | 2025-12-16 | 2026-10-22 |
| 2025 | 2025-12-16 | 2026-10-21 | 2026-10-22 |

Three of the five releases have no `tipo_dx` column: 2024-07-17, 2025-12-16 and 2026-10-21.

Once a year is in the file it barely moves. Between the July 2024 and December 2024 releases, 12,019 of 12,463 changed rows were respelled province or district names with the same ubigeo, and 1 to 193 rows a year were dropped from 2009 to 2022 (193 in 2015). Every later release changed at most 40 rows in any past year, comparing all columns except `localidad`, `localcod` and `tipo_dx`. Between the two releases that carry `tipo_dx`, 2024-12-11 and 2026-10-22, keyed with the class, the only net changes for years through 2023 are one row dropped from 2013 and one added to 2022 (tables 4b, 4e). Two patients swapping classes within one group would not show. The 2026-10-21 and 2026-10-22 releases are identical on the compared columns; the second only adds `tipo_dx` back.

## Regime calendar

The calendar is three tables. Rules and events are known from their own dates. Regimes read from the closed file are known only when that file went public, so they are kept apart from the rules.

**Rules and events.** Each row is known from its date.

| Date | Rule or event | Evidence |
|---|---|---|
| 2004 | Directiva 064-MINSA/OGE-V.01 on febrile and probable dengue cases (RM 557-2004). Classes dengue clásico and dengue hemorrágico. Repealed by RM 658-2010. | |
| 2010-08 | DS 037-MINSA/DGE-V.01 ([RM 658-2010](https://www.gob.pe/institucion/minsa/normas-legales/244906-658-2010-minsa)). WHO 2009 classification; codes A97.0, A97.1, A97.2 (§6.2.5); old clásico cases mapped to without or with alarm signs, hemorrágico to grave (§6.2.6); suspected cases not notified (§6.2.2); confirmation by epidemiological link during outbreaks, except severe cases (§5.2.3.2). | [DS 037 text](https://www.hdhuacho.gob.pe/WEB/descargas_epi/vigilancia/VE007.pdf), pp. 44 to 48 |
| 2010 SE 44 | Regions start notifying cases with alarm signs. | 2010 SE 52 bulletin |
| 2011-02 | Clinical guide [RM 087-2011](https://www.dge.gob.pe/portal/docs/tools/dengue/4.GuiaMINSAA-DGSP.pdf) uses the same classification. | |
| 2012 | DS 046 (RM 506-2012): four-week final classification, annual closure, database to the national office by SE 9. | §6.3 |
| 2014 | Chikungunya surveillance, DS 057 (RM 734-2014). | |
| 2016-12 | NTS 125-MINSA/2016/CDC-INS ([RM 982-2016](https://cdn.www.gob.pe/uploads/document/file/192715/191438_RM-_N_982-2016-MINSA.pdf20180904-20266-jqjjk7.pdf?v=1593817150)). Probable is the entry status; confirmation by RT-PCR, ELISA NS1, single IgM in endemic areas, or link in outbreaks; link means contact within the two weeks before symptoms (§5.1.23); alarm-sign and severe cases need a sample (§5.1.36 b); a probable with no sample and no link is discarded (§5.1.37). | |
| 2020-03-16 | COVID-19 national quarantine starts. Labs diverted to SARS-CoV-2. It was extended in steps to 2020-06-30; each extension is known from its own decree. | |
| 2025-07-16 | NTS 230-MINSA/CDC-2025 ([RM 473-2025](https://www.gob.pe/institucion/minsa/normas-legales/6965655-473-2025-minsa)) repeals NTS 125 and DS 037. Link confirmation adds a 200 m radius and requires that no other arbovirus co-circulates (§5.1.33). Rapid NS1 and IgM tests are regulated for the first time: outside epidemics a positive enters as probable; during epidemics it supports the diagnosis (§5.1.52.4 g, h). | NTS 230 §5.1.33, §5.1.52.4 |

**Closure state by year, national and by department.** One row per year, and per department and year: rows, C, P, P share, with two dates: `rows_available_at`, when that closed year went public, and `class_available_at`, when a release also carried `tipo_dx`; see recommendation 2. This summary is for reading; the shipped table has one row per year.

| Years | National P share | Departments that differ | Tables |
|---|---|---|---|
| 2000 to 2007 | 56 to 94% | | 1, 1b |
| 2008 | 47% | Loreto 83%, San Martín 6%, Ucayali 2 of 931 rows; every other department 0 | 1b, 1b2 |
| 2009 to 2014 | 0 to 12 P rows a year | none | 1 |
| 2015 to 2022 | 9 to 28% | Ica 37 to 94%; Loreto 14 to 62% from 2016; Ucayali up to 61% from 2019; Tumbes 56% in 2017, 76% in 2020, 20% in 2021 | 1c |
| 2020 | 24% | Within the year, 22 to 46% of cases with onset in the quarantine weeks stayed probable; Tumbes 86% | 8, 8c |
| 2023 to 2025 | 0.6 to 2.0% | Loreto 24% and 21% in 2023 and 2024, 0 in 2025; Ucayali 18%, 21% and 13%; Ica 0 | 1c |

Severity coding has its own break: A97.1 is 0 to 0.8% of rows before 2011 and 12.5% in 2011, after alarm-sign notification started.

**Context events.** These are not breaks in the case file. They explain outbreak sizes and are for reading only, not for joining to the panel: the counts and peaks in them are known only when that year's closed file went public.

| Year | Event | In the file | Evidence |
|---|---|---|---|
| 2017 | El Niño Costero. | 68,290 cases; pilot 49,999 (Piura 44,275); peak SE 18 nationally and in the pilot. | Table 9 |
| 2019 | DENV-2 Cosmopolitan first detected, Madre de Dios; spreads nationally in 2022. Published in 2023. | | [Amorim et al. 2023](https://pubmed.ncbi.nlm.nih.gov/37368743/); [Bailon et al. 2025](https://www.scielosp.org/article/rpmesp/2024.v41n4/375-384/en/) |
| 2023 | El Niño Costero and Cyclone Yaku (March 2023) with DENV-2 Cosmopolitan. | 256,641 cases; pilot 123,654; peak SE 20. | Table 9 |
| 2024 | Record year. | 271,531 cases, peak SE 14; pilot 46,818. | Table 9 |

**2009 SE 53.** 81 rows sit in a week that does not exist: 2009 had 52 epi-weeks. They are cases from the first days of 2009, and they go in 2009 SE 1. How they got week 53 is not known, and some onsets may fall on 1 to 3 January, which is 2008 SE 53. The checks:

- GERESA Loreto's `week` is an onset week: its 2009 week 1 holds no case notified before 3 January, and cases notified on 4 to 6 January spread over its weeks 52, 53 and 1, as onset weeks would (table 5g). The 59 Loreto rows fit GERESA case IDs that national rows leave unmatched in its 2009 week 1: 58 of 59. In every other week from 2008 SE 50 to 2010 SE 3, 0 to 12 fit (table 5d).
- In its 2009 week 1, GERESA has 203 IDs that national rows do not match, against 106 to 123 in weeks 2 to 6 (table 5d). The 59 rows fill most of that extra gap. GERESA's own 2008 week 53 is short too, 183 IDs against 330 in week 52, so the national dip there is a short week in both sources, not room for these rows; 2008 SE 53 fits at most a handful of them (tables 5c, 5c2, 5d).
- GERESA week 1 IDs in the same district, age and sex groups as these rows were notified earlier than the rest of that week: 29% by 6 January, against 5.5% in other groups. The only two IDs in that week notified before 4 January, when 2009 SE 1 starts, sit in those groups (table 5i). Onsets at the very start of the week or just before it fit this, which is why 1 to 3 January cannot be ruled out.
- Twins with rows already in 2009 SE 1 are no more common than in weeks 2 to 4: 19 of 81, against 12 to 23 (table 5h). That shows no sign of repeated rows but cannot prove identity.
- Six districts with these rows, among them Illimo, Los Órganos and Pariñas in the pilot, had cases from 2008 SE 52 to 2009 SE 2 and none from 2009 SE 51 to 2010 SE 2 (table 5e).

They move to 2009 SE 1 with a flag that also records the evidence: the GERESA group comparison for the 59 in Loreto, the rule alone for the other 22. They stay in epi-year 2009, so their `available_at` and closure year do not change. National 2009 SE 1 goes from 513 to 594 rows, against 514 in SE 2; Loreto from 239 to 298, against 273. The other week-53 rows fall in real 53-week years: 2003 (27), 2008 (380), 2014 (232), 2020 (1,183), 2025 (337). No other year has the same error.

![Probable share by year](case-file-regimes/p-share-by-year.png)

## Case class

`tipo_dx` holds only C and P. That is by rule, not by filtering: DS 037 §6.2.2 says suspected cases are not notified, and NTS 125 and NTS 230 make probable the first dengue status. The dictionary's `S = Sospechoso` is shared boilerplate from other diseases. Discarded cases are removed at closure.

What a "C" means depends on the closure regime. In 2009 the year-end bulletin had 6,495 confirmed, 8,813 probable and 5,246 discarded dengue clásico cases for SE 1 to 52. The closed file has 13,384 C and 12 P for the same form and weeks, counting the 81 SE 53 rows in SE 1. Between the two, confirmed cases rose by about 6,900 and the total fell by about 1,900. Probables being confirmed or discarded at closure is the likely explanation; the counts cannot show which case went where. In 2010 the bulletin had 11,253 C and 7,293 P without alarm signs; the file has 16,669 C and 0 P. A model trained on confirmed cases would see a jump in 2009 that is bookkeeping.

The CDC extract frozen at 2023 SE 19 (Mills et al.) confirms the source database is the same. For 2010 to 2022 it matches the file to within 40 cases per class per year. It also had no probables for 2010 and 2011.

## Severity coding

Every row uses A97.0, A97.1 or A97.2, never A90 or A91. WHO added A97 to ICD-10 only in the 2016 version (ratified October 2013), but DS 037 adopted it for Peru in August 2010 and set how old cases map onto it. In practice clásico went to A97.0 and hemorrágico to A97.2. The file does not say when each old record was recoded. The split between without and with alarm signs is meaningless before 2011. `enfermedad` is the text label of `diagnostic` and carries no extra information; only its spelling drifts between releases (SEÑALES or SIGNOS).

## Closed counts versus live counts

The 2023 SE 19 extract shows what CDC had mid-season. For onset weeks 1 to 17, the snapshot was 8.2 to 23.3% above the closed file. Week 18 is 2.1% below it and week 19 is 44% below, from late reports. In the snapshot, 41,791 of 83,693 cases in weeks 1 to 19 were probable (50%); in the closed file, 1,589 of 81,666 are (2%).

Summed over onset weeks 1 to 15, no department has fewer confirmed cases in the closed file than in the snapshot. Among the larger departments, the totals fall most where probables were many: Loreto −32%, La Libertad −32%, Ucayali −27%, Tumbes −22%, Piura −18%. In Piura, 7,037 probables and 4,878 confirmed in the snapshot compare with 9,784 confirmed in the closed file; testing that caught up is the likely reason.

Week by week it is not monotone. In onset weeks 1 to 17, 16 of the 322 department-weeks that have rows in the closed file show fewer confirmed cases, 58 in all; the worst is Loreto week 2, 240 to 210 (tables 6d, 6e). Two more department-weeks, with 2 confirmed cases in the snapshot, have no row at all in the closed file. For the districts found in both sources, 128 of the 3,731 district-weeks with closed rows lose 218 confirmed cases, one of them down to no confirmed case. Another 59 district-weeks, with 63 confirmed cases in the snapshot, have no closed row. District-weeks lose far more than department-weeks, so most of the district-level loss is offset by gains elsewhere in the same department-week. Corrected onset weeks, cases reassigned to another district and reversed confirmations would all do this; the counts cannot tell which. Late reports go the other way: Lambayeque grew 11% and Cajamarca 32% over weeks 1 to 15. The snapshot also holds 118 cases with no department in weeks 1 to 15, and 23 of its districts do not match a district in the closed file by name; 5 of them are in Nasca province, which the closed file spells Nazca (table 6d2).

![2023 snapshot vs closed file](case-file-regimes/snapshot-2023-vs-closed.png)

The live source behaves the same way today. In #3, the Observatorio showed Piura district at 511 confirmed and 505 probable for 2026 SE 1 to 45.

## COVID-19 in the pilot

![2020 probable share](case-file-regimes/covid-2020-p-share.png)

The clearest COVID-19 signature is in the case class, not the counts. Nationally, counts did not drop at SE 12 (1,190 in SE 11, 1,001 in SE 12, 1,442 in SE 16). The probable share went from 3 to 10% in SE 4 to 10 to 22 to 46% in SE 12 to 26, fell back as the season ended, and rose again to 44% late in the first COVID-19 wave.

- Tumbes: the 2020 season kept growing through the quarantine (512 and 590 cases in the four-week blocks from SE 13 and SE 17). 86% of quarantine-week cases stayed probable, against 66% in the rest of 2020 and under 1% in 2019.
- Piura: a small 2020 season (125 cases, against 70 in 2019 and 4,072 in 2021). [Plasencia-Dueñas et al. 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8661613/) found Piura the only endemic region whose incidence fell during the pandemic (IRR 0.83 adjusted) and raise under-reporting as one explanation.
- Lambayeque: 568 cases in 2020 against 770 in 2019, almost all confirmed. [Zhou-Chau et al. 2025](http://www.scielo.org.pe/scielo.php?pid=S2308-05312025000100107&script=sci_arttext&tlng=es) found median notification delay grew from 4 to 6 days in Chiclayo and from 4 to 8.5 in Ferreñafe, correlated with COVID-19 cases (p = 0.042).

The file cannot separate under-reporting from a real low season, because there is no denominator such as febrile visits or tests run. The probable share and notification delays are the measurable effects.

## Duplicates

14.0% of rows (148,787) are exact copies of another row on all 15 columns, and 22.9% sit in an identical-row group. Groups reach 27 rows. The share follows outbreak size: 39.2% in 2011, 21.1% in 2024, 2.4% in 2018.

The file only has district, onset week, age in years, sex, locality and severity, so in a big outbreak many patients share all of them. Three checks:

1. Chance. Shuffling onset weeks within each district-year keeps the outbreak's size and age mix and breaks copies tied to one week. The shuffled file still has 12.8% exact copies, against 14.0% observed. The excess, about 1.2% of rows, is not a count of repeat notifications: the shuffle also breaks real clustering, such as one locality in one week. It is a monitoring statistic. Among department-years with 1,000 rows or more, the largest excess is Ucayali 2012, 4.0% (table 2b).
2. Case IDs, a weak test. The GERESA Loreto line list (Carcamo et al. 2025, obtained by public-information request) gives each notification an `id`, 2000 to 2021. For each district, year, week, age and sex, I counted national rows against distinct GERESA IDs. 99.2% of rows in cells with an exact copy are matched one for one, against 97.2% in other cells. But GERESA holds more IDs than the national file has rows in every year, up to 3.3 times in 2010, so this test passes almost regardless. In the years where the counts are close, the result holds: in 2013, 103 IDs per 100 rows, 98.5% against 98.9%; in 2011, 121 per 100, 99.9% against 99.5% (table 3a). An `id` is a notification record, not a patient.
3. Official counts. CDC's bulletins, dashboards and the live Observatorio count every row. The CDC dashboards give 256,641, 271,531 and 35,853 for 2023 to 2025, the file's row counts. The Observatorio matches the file on 99.2% of Piura district-weeks (#3). The live source only gives counts, so deduplication could not be applied at serving time anyway.

## Smaller notes

- 14 rows have impossible ages in years (113 to 71,963,641), 11 of them in 2017. Not a panel concern; flag for any age work.
- `diresa` is the health directorate whose jurisdiction holds the row's `ubigeo`, not the directorate that notified the case (#11). Piura rows carry 31, 32 and 48.
- `localidad` is free text with stray quotes in some releases (`"PSJE. VICTORIA N"51"`). `load.py` splits around it. The ingest step needs the same defence.

## Recommendations for the spec

1. The case count is every row. Carry `cases_total`, `cases_confirmed` and `cases_probable`. When a release has no `tipo_dx`, `cases_total` is known and the other two are missing, never 0. Never present a confirmed-only series across 2009 to 2014.
2. `available_at` for closed values is when the closed year went public. For 2023 to 2025, the first archived release that contains the year: 2024-12-11, 2025-12-16 and 2026-10-21. Confirmed and probable counts take the first release that also has `tipo_dx`: 2024-12-11 for 2023, 2026-10-22 for 2024 and 2025. For years before 2023, epi-week 52 of the next year, flagged as a proxy. The next year-end bulletin shows the closed totals by then for the years checked, 2011 to 2013, and is assumed for the others. Bulletins appear days after their week ends, so SE 52 is approximate; the measured release dates for 2023 and 2024 fall earlier, in SE 50 and SE 51 of the next year. Epi-week 9 of the next year, the DS 046 deadline, is only an optimistic sensitivity run. Live values come from Observatorio snapshots and get their snapshot time.
3. No deduplication of any kind. Monitor each new release instead: rows per year against the previous release, and the exact-copy share against the shuffled baseline, by department and year so a double load in one region is not lost in the national rate.
4. Move the 81 rows of 2009 SE 53 to 2009 SE 1 and keep a flag on them that records the evidence. Their `available_at` is 2009's, as before.
5. Ship the regime calendar as static tables next to the panel: rules and events, each with its own date, and closure state by year nationally and by department, with `rows_available_at` and `class_available_at`. Context events stay in the documentation. The modeler decides whether to use them as features, breaks or weights.
6. Treat A97.1 and A97.2 shares as meaningful only from 2011.

## Decisions

Taken on [#9](https://github.com/Goberlab/dengue-data-pipeline/issues/9) on 2026-11-29 and revised after five rounds of council review on 2026-11-30 and 2026-12-01:

1. Count every row as one case, the way the Observatorio and CDC's bulletins do. No deduplication; monitor each release by department and year instead.
2. Move the 81 rows of 2009 SE 53 to 2009 SE 1, with a flag. This replaces the 2026-11-29 decision to move them to 2010 SE 1, which would have put them a year late, and a 2026-11-30 decision for 2008 SE 53 that rested on a wrong reading of GERESA's weeks.
3. Carry `cases_total`, `cases_confirmed` and `cases_probable`; the last two are missing when a release lacks `tipo_dx`.
4. Ship the regime calendar as static tables next to the panel: rules and events, each with its own date, and closure state by year and department, with separate dates for row counts and for the class split. Context events stay in the documentation.
5. A closed year's `available_at` is the first archived release that contains it, by column; for years before 2023, epi-week 52 of the next year, flagged as a proxy. _Amended in [#16](https://github.com/Goberlab/dengue-data-pipeline/issues/16) / [ADR-0003](../adr/0003-revisions-availability-and-replay.md):_ `2024-07-17` backs the `2000–2022` `Y+1 SE 52` totals proxy (`imputed_historical_proxy`), while pre-2023 `case class` (`C`/`P`) is tightened to `class_available_at = 2024-12-11` (`observed_publication_date`), the first archived release carrying `tipo_dx`, preserving strict `2024-07-17 → 2024-12-11` chronology.

## Reproduce

```sh
uv run prototypes/case-file-regimes/load.py      # five releases to parquet, about 1 min
uv run prototypes/case-file-regimes/analyze.py   # every table in this doc
uv run prototypes/case-file-regimes/charts.py    # the three figures
```

Inputs, all gitignored: the live CSV in `~/Downloads/`, the four releases in `data/raw/datosabiertos-dengue-prior-versions-20261123/`, `data/raw/loreto-synchrony/dengue.csv` (GERESA Loreto, from [healthinnovation/loreto_synchrony](https://github.com/healthinnovation/loreto_synchrony)), `data/raw/mills-peru-dengue-province/2010_2021_cases_full_data.csv` (CDC extract frozen at 2023 SE 19, from [cathalmills/peru_dengue_province](https://github.com/cathalmills/peru_dengue_province)), the bulletins in `data/raw/dge-boletines-2008-2014/` and `data/raw/dge-boletines-pdfs/`, and the norms in `data/raw/case-definition-norms/` and `data/raw/minsa-ds046/`.

## Not settled

- Why closure resolved nearly all probables from 2008 (outside Loreto) to 2014 and stopped doing so in 2015. No norm explains either change. A CDC Perú query would.
- How bulletins dated cases before 2015 (onset or notification week). The year totals agree, so the panel is unaffected.
- How the 81 rows got week 53, and whether some onsets were 1 to 3 January. The 22 outside Loreto move by the same rule; no case-ID list covers them.
- For years before 2023, the bulletins prove the closed totals and forms were public by the next year-end bulletin only for 2011 to 2013, and the closed confirmed and probable split only for 2024. District values may have gone public later than totals; [#16](https://github.com/Goberlab/dengue-data-pipeline/issues/16) / [ADR-0003](../adr/0003-revisions-availability-and-replay.md) resolves the pre-2023 class-split assumption by setting `class_available_at = 2024-12-11` (first archived proof) in strict replay and keeping `Y+1 SE 52` as an `imputed_historical_proxy` for `2000–2022` totals only.
- Closed values keep changing a little after they go public: 2022 gained 39 confirmed and 10 probable cases after 2023 SE 19, and the July to December 2024 releases dropped up to 193 rows from a past year. A release-dated panel carries those changes as new versions.
- The exact ENFEN dates of the 2017 and 2023 coastal El Niño events. The climate panel's Niño 1+2 series carries the timing, so the calendar only needs the year.
