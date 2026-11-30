# What `ubigeo` means in the national case file, and which codes are valid when

Ticket: [#11](https://github.com/Goberlab/dengue-data-pipeline/issues/11). Prototype code: [`prototypes/ubigeo-validity/`](../../prototypes/ubigeo-validity/). Data: the live datosabiertos file (`datos_abiertos_vigilancia_dengue_2000_2025_0.csv`, Last-Modified 2026-10-22, 1,065,274 rows), checked against INEI SISCONCODE versions 1 to 9 (2010 to 2026) and the 72 district creations listed in the [district geography research](https://github.com/Goberlab/dengue-data-pipeline/blob/research/district-geography/docs/research/district-geography.md) (#7). Every number below is printed by `analyze.py`. Epi-weeks follow the CDC rule MINSA uses (Sunday to Saturday, week 1 holds 4 January), which matches the MINSA calendar built for #24 on all 3,252 days from 2018.

Revised after five rounds of a three-model review. The first version misread `diresa` and missed the input #12 and #10 had posted on this ticket.

## Short answer

`ubigeo` is an INEI district code. The datosabiertos dictionary calls it the probable place of infection. But #12 found that DIRESA Piura's file, whose dictionary calls the same field the patient's residence, carries the same value in 1,661 of 1,662 matched cases. So both dictionaries describe one NotiWeb field, and this file can't say which meaning holds. `diresa` is the health jurisdiction of the `ubigeo`, not the notifying directorate.

My reading of the evidence is that the file writes every year in **current codes but contemporaneous boundaries**. CDC re-keyed old codes to today's list: Putumayo, Teniente Manuel Clavero (2014) and the Datem del Marañón districts (2005) carry their current codes back to 2000. Splits run the other way: no child district has rows before its creation (Bagua aside), and a new district's first row comes a median of 3 years after its creation law (0.7 to 20 years). When the parent has rows in that gap, some of them may be the child's cases. I call those potential absorption windows. For the pilot there are two. Piura (200101) has 5,038 rows between Veintiséis de Octubre's (200115) creation and its first onset, and locality codes suggest part of them are 200115's. Zorritos and Casitas have 108 rows between Canoas de Punta Sal's (240203) creation and its first onset.

All 662 codes in the file are valid in SISCONCODE 2026, and none is a retired code. A "valid in its epi-year" check against the code list of the time would wrongly reject 385 rows. 184 are re-keyed Loreto rows dated before their law. 201 are Mazamari and Pangoa rows from 2010 to 2013, filed under the districts' own codes while INEI's v1 list replaced both with the dispute code 120699. The useful check is a different one: does the parent keep reporting after the child exists?

## What the fields mean

The dictionary says:

| Field | Dictionary wording |
| :--- | :--- |
| `distrito` | Lugar probable de infección |
| `ubigeo` | Código de ubigeo del lugar probable de infección, "Estandar INEI" |
| `localcod` | Código de localidad del lugar probable de infección |
| `diresa` | Dirección de salud que notifica |

The data contradict the `diresa` line. It behaves as a lookup from `ubigeo`:

- Only 42 of 6,439 district-years have more than one `diresa` (a blank counts as a code), and 38 of those fall in three years. Only 3,523 rows (0.3%) fall outside their district-year's usual code.
  - 2005, 14 district-years: 13 with Lambayeque's cross-department rows (three of them Jaén districts also split between 38 and 35), plus Huarango in San Ignacio (38 and 35).
  - 2022, 9 district-years: 7 in Morropón-Huancabamba moving from 32 to 48, plus Boquerón and Huipoca going from blank to 25.
  - 2025, 15 district-years: 13 in Jaén and San Ignacio moving from 38 to 35, with both codes in onset weeks 1 to 26, plus Callayuc and Choros in Cutervo (46 and 35).
- Tambogrande has all 11,678 of its rows under 31 (Sullana's network), and Piura district has 40,002 of 40,003 under 32. If 31 were the notifier, some Tambogrande cases would surely have been notified by Piura city hospitals.
- Before 2022, Huancabamba and Huarmaca districts were under 48 and the rest of Huancabamba province and all of Morropón under 32. During 2022 onset weeks 1 to 13 those move to 48, and every Morropón or Huancabamba row from week 14 is 48. That looks like a change to the lookup, a whole sub-region (Morropón-Huancabamba) moving to one code. In Ayabaca, Frías and Pacaipampa are under 32 (Frías also has two 48 rows in 2024), and the rest of the province is under 31.
- The only 23 rows with a blank `diresa` belong to two districts created in 2021, Boquerón (250307) and Huipoca (250306). That fits a lookup that hadn't been updated yet.
- #12 found 382 cases notified by Piura facilities with a non-Piura `ubigeo`. For 349 of them, the national file has the same case under the same non-Piura code, with that code's `diresa`. So cross-department cases are kept, not dropped, and `diresa` follows `ubigeo`.

That also explains why `diresa` and the `ubigeo` department agree in all but 55 rows. It says nothing about the meaning of `ubigeo`. 52 of the 55 are Lambayeque in 2005 (Jaén 18, Bagua 8, Bagua Grande 7, Tarapoto 3, Tumbes 3 and others, 6% of Lambayeque's 856 rows that year), so the lookup wasn't applied that year.

Infection or residence stays open, and the southern departments don't help. Tacna and Huancavelica have no rows, Moquegua 1 and Arequipa 28. #10 found CDC's live 2024 bulletin (Tabla 2-A) also has Tacna 0, Moquegua 0 and Arequipa 50, and its 2025 bulletin 0 for all three. But #10 also found the table doesn't say whether it groups by the notifying facility's directorate or by the case's district, and its Piura figures fit either reading. If it groups by the case's district, those zeros restate the same field and say nothing about where cases were notified. Even a true count by notifying directorate wouldn't tell where the patient lives or where they were infected. Settling it needs CDC's own definition of the NotiWeb field, or records that carry both places. That belongs with the MINSA transparency request (#21).

## Codes against INEI's lists

| Check | Result |
| :--- | :--- |
| Distinct codes | 662, all 6 digits, all in SISCONCODE 2026 |
| Retired codes (120699 Mazamari-Pangoa, 160109, 160114) | 0 rows. Each code is only in SISCONCODE v1 |
| Codes outside INEI's list | 0 in this release. The July 2024 release had 444 rows with `ubigeo` 999999 (unknown place, 2009 to 2022, found by #10). The December 2024 release deleted them rather than reassigning them: every year from 2009 to 2021 fell by exactly its 999999 count, and 2022 by 9 of its 10, 443 rows in all |
| Codes with more than one name | 0. CDC joins names from a current lookup, so this says nothing about the codes' history |
| Province names differing from SISCONCODE 2026 | Nazca/Nasca (5 districts), Callao/"Prov. Const. del Callao" (7) |
| District names differing from SISCONCODE 2026 | Raimondi/Raymondi, Caspizapa/Caspisapa, Nazca/Nasca. U+FFFD replaces Ñ in 12 district names and in the province names of 29 codes |

Rows a code-list-of-the-time check would wrongly reject. Re-keyed codes are dated by onset epi-week against the law's publication week:

| Code | District | Change | Code at the time | Rows before the change |
| :--- | :--- | :--- | :--- | ---: |
| 160801 | Putumayo | Ley 30186, 2014-05-06 (2014 SE 19) | 160109 | 168 (9 of them in 2014 SE 7 to 11) |
| 160803 | Teniente Manuel Clavero | Ley 30186, 2014-05-06 | 160114 | 1 |
| 160701 to 160705 | Barranca, Cahuapanas, Manseriche, Morona, Pastaza | Ley 28593, 2005-08-02 (2005 SE 31) | 1602xx | 15 |
| 120604, 120606 | Mazamari, Pangoa | Not re-keyed: the districts kept their codes. INEI's v1 list (labelled 2010) replaced both with the dispute code 120699, and v3 (2014) restored them. The file never uses 120699 | 120699 in INEI's v1 list | 201 in 2010 to 2013, if v1 applied to those years. Before 2010 there is no INEI list or law to test against (118 rows). 73 more in 2014 would fail if v3 came into use after their onset |

Bagua (010201) is the one district with rows before its creation: 934 rows before Ley 28884's week in 2006. La Peca (010206) has no rows until 2009, and the pre-2009 010201 rows include La Peca localities (30 rows named LA PECA). #7 notes INEI only recorded Bagua in 2008. Before 2009, treat 010201 and 010206 as one unit.

The pre-2005 Alto Amazonas codes for the Datem districts, which #7 flagged as UNCONFIRMED, can't be recovered from this file. Only three 2007 rows under 160701 keep an old 1602 prefix in `localcod`: one full code (`1602030045`) and two truncated to `16020`. Putumayo's re-keying shows the same way: 26 rows under 160801 (2008 to 2022) keep a `localcod` with the old 160109 prefix.

## District created vs first observed onset

What this extract shows is each district's first observed onset week. That is not when surveillance started accepting the code, and not when the district first notified. A child with no cases for years just shows a late first row.

40 of the 72 districts created since 2000 have rows, and 32 never do. None has rows before its creation, Bagua aside. The first observed onset comes a median of 3.0 years after the law (0.7 to 20.4, Bagua excluded). The lag can only point to absorption where the parent had rows between the creation week and the child's first onset. Even then, parent rows alone don't show whose territory a case came from. Reporting children with at least 100 such parent rows, plus the pilot:

| Child | Created | First onset | Parent rows in the gap | Child share after | Child population share |
| :--- | :--- | :--- | ---: | ---: | ---: |
| **200115 Veintiséis de Octubre** | 2013-02-03 | 2016 SE 5 | 5,038 | 31% | 51% (2018) |
| 130112 Alto Trujillo | 2022-12-15 | 2024 SE 1 | 4,423 | 15% | 27% (2023) |
| 100608 Castillo Grande | 2015-12-08 | 2018 SE 20 | 630 | 19% | 20% |
| 080913 Villa Kintiarina | 2015-10-15 | 2017 SE 51 | 581 | 6% | 11% |
| 221006 Santa Lucía | 2021-03-04 | 2022 SE 40 | 511 | 2% | 12% (2021) |
| 080915 Kumpirushiato | 2021-03-18 | 2022 SE 33 | 357 | 23% | 25% (2021) |
| 100610 Santo Domingo de Anda | 2016-07-24 | 2021 SE 49 | 235 | 4% | 10% |
| 160804 Yaguas | 2014-05-06 | 2024 SE 21 | 233 | 8% | 14% |
| 250306 Huipoca | 2021-03-09 | 2022 SE 4 | 230 | 4% | 13% (2021) |
| 080918 Unión Asháninka | 2021-05-18 | 2022 SE 3 | 227 | 12% | 20% (2021) |
| 190308 Constitución | 2010-06-15 | 2015 SE 1 | 225 | 55% | 44% |
| 080917 Manitea, 100607 Pucayacu, 250307 Boquerón, 080916 Cielo Punco, 050513 Río Magdalena | 2015 to 2021 | 2021 to 2023 | 106 to 184 each | | |
| **240203 Canoas de Punta Sal** | 2006-04-11 | 2009 SE 16 | 108 | 38% | 31% |

Population shares are from INEI's 2018 to 2026 table, using the first year it lists the child. Full list, including children with no rows: `data/prototypes/ubigeo-validity/split_families.csv`. One district with no rows matters: Uchuraccay (050410, created 2014 SE 28), whose parents Huanta and Sivia have 1,226 rows since. The other six silent children have 2 to 18 parent rows. Most of the 32 silent districts are highland, many in Huancavelica, with no dengue rows in this extract.

The ticket's "300 of 662 codes first appear in 2014 or later" is mostly spread, not new codes. Only 34 of the 300 are districts created since 2000. The other 266 existed in 2000 and first appear in this extract later. Districts with at least one row grew from 90 in 2000 to 561 in 2024.

## Pilot regions

**Piura.** Veintiséis de Octubre is the only split. The locality codes give a lead on how much of the gap's 5,038 rows could be 200115's. `localcod` (filled in 81 to 98% of rows from 2007) is the district code plus a 4-digit locality number. 44 Piura codes never carry a name in any row of the extract. I read them as old Piura numbers for localities that later moved to 200115. That reading is a lead, not proof: it would take CDC's locality catalogue to confirm it. Three things support it.

- None of 200115's 58 named localities appears by name under 200101 from 2007 to 2015, though those areas had cases. The names do appear under 200101 in 2001 (29 rows), when `localidad` was free text. From 2016 on, only 12 such rows appear.
- The never-named codes fade out once 200115 is coded: 1,174 rows in 2015, 879 in 2017, then 0 to 39 a year.
- Piura holds 48% of all never-named rows nationally (4,091 of 8,459).

Their share is weaker support. They are about a third of Piura's coded rows in 2013 to 2015, roughly 200115's later share of the family. But they were also 14 to 78% in 2009 to 2012, which is expected if these localities were Piura's until 2013, so the share alone doesn't mark the gap years.

The suffixes don't line up: only 8 of the 44 never-named codes share their 4-digit locality number with a named 200115 code, so CDC renumbered rather than re-prefixed. Only the locality catalogue can confirm the link.

Never-named codes elsewhere temper this. The test also skips 2,656 rows whose `localcod` has letters (2,652 in Cusco; the most common is `080910X151`, 134 rows). El Porvenir has 1,162 rows (2007 to 2015), Manantay 839, Barranca 548 and La Esperanza 263. Tumbes district has 160 rows across 21 codes, all in 2015. 200115 itself has 122 rows (85% of its few coded rows in 2021). Castilla, Catacaos and Sullana have none.

![Piura family rows by locality code status](ubigeo-validity/piura-split.png)

Rows under 200101 by locality-code status, and under 200115 (low-volume years 2018 to 2020 and 2025 left out; they hold 2 never-named rows, in 2018 SE 2 and 2020 SE 47):

| Year | Piura, named locality | Piura, no 10-digit code (untestable) | Piura, code never named | Veintiséis de Octubre |
| ---: | ---: | ---: | ---: | ---: |
| 2013 | 74 | 0 | 32 | 0 |
| 2014 | 1,129 | 2 | 553 | 0 |
| 2015 | 2,044 | 20 | 1,174 | 0 |
| 2016 | 627 | 36 | 131 | 480 |
| 2017 | 6,793 | 5,302 | 879 | 6,652 |
| 2021 | 118 | 3 | 36 | 43 |
| 2022 | 742 | 54 | 39 | 360 |
| 2023 | 10,826 | 1,336 | 1 | 4,136 |
| 2024 | 3,118 | 287 | 0 | 1,767 |

So from 2013 to 2015, about a third of Piura's coded rows carry locality codes that may now belong to 200115. Never-named codes keep appearing in 2016 and 2017 (1,010 rows), one each in 2018 and 2020, 75 in 2021 and 2022 (all with codes first used in 2008 to 2015), and one in 2023 SE 22. The untestable rows mean this is not a clean bill for 2023 on, though: 1,336 Piura rows in 2023 have no locality code. Before 2013 the never-named rows are legitimately Piura, because the territory belonged to it then.

Piura's drop from 3,238 rows in 2015 to 794 in 2016 is a fall of 2,444. The 480 rows coded 200115 in 2016 are 20% of it. By locality-code status, the never-named rows fell from 1,174 to 131 (1,043 fewer), which would fit 200115's territory moving to its own code if those codes are its localities. The rest of Piura district fell from 2,064 to 663 (1,401 fewer), and I can't explain that part. Neighbouring Castilla rose from 1,134 to 1,241, so it wasn't simply a smaller season across the city.

**Tumbes.** Canoas de Punta Sal was created in 2006 SE 15, and its first onset is 2009 SE 16. Its parents, Zorritos and Casitas, had 17 rows from the creation to the end of 2008. Then 91 more in 2009 weeks 4 to 15, mostly Zorritos localities, though one is PUNTA SAL. That's 108 rows in the gap, a small potential absorption window that runs into the 2009 season. Canoas takes 38% of the family's rows once it is coded, but that share can't say how many of the 108 were its cases.

**Lambayeque.** It had no splits since 1998.

Coverage: 112 of 116 pilot districts have at least one row (Lambayeque 37/38, Piura 62/65, Tumbes 13/13). The four without rows are Incahuasi, Lagunas (Piura), Montero and Sicchez, all highland.

## What the spec should take from this

1. **Key the panel on the case file's codes as they are.** They are current INEI codes and all exist in SISCONCODE 2026. Don't re-key back to codes of the time. Fail ingest on any code that is neither in the current INEI list nor on a documented sentinel list. 999999 (unknown place) goes on that list. Archived snapshots keep it as an explicit unknown-place count, not a district.
2. **Ship a district lineage table:** child, parents, creation date and epi-week, and first observed onset epi-week, built from #7's 72 creations plus this file. The first observed onset is a diagnostic, not a coding date. Recompute it from each snapshot, so it carries that snapshot's `available_at`.
3. **Decide child weeks before the first observed onset week by week.** Where a parent has rows in the same epi-week, mark the child missing, not zero, since some of those rows may be the child's. The parent's count is an upper bound. Where no parent has rows, the child follows whatever rule the panel adopts for districts with no rows, and so do the children that never report. That rule isn't decided here.
4. **Don't reallocate counts.** Flag the potential absorption windows and let the modeler pool or drop them:
   - Pilot: 200101 and 200115 from 2013 SE 6 to 2017 SE 52; and 240201, 240202 and 240203 from 2006 SE 15 to 2009 SE 15.
   - Pilot, single weeks: the 200101 rows carrying never-named locality codes after 2017 (2018 SE 2, 2020 SE 47, 75 rows in 2021 and 2022, 2023 SE 22). Flag the rows, not the season. Whether a code is never named depends on the whole extract, so these flags and the 2017 end of the Piura window come from the 2026-10-22 snapshot and are recomputed with each release.
   - Outside the pilot: 010201 and 010206 before 2009; Uchuraccay's parents (050401, 050407) from 2014 SE 28 to the end of the file; and every family in `split_families.csv` with at least 100 parent rows in the gap.
5. **On each new release, run two checks for unfinished splits.**
   - A child with no rows while its parent keeps reporting. Watch Santa Rosa de Loreto (2025), Sangani (2026) and Uchuraccay.
   - A diff of the `localcod`-to-name map against the previous release. A renumbering empties old names across all past years at once, so the current-year share won't show it.

   Scope both to recent splits: never-named codes also turn up for reasons that have nothing to do with splits.

## Not settled here

- Whether `ubigeo` is place of infection or residence. It needs CDC's definition of the NotiWeb field, or records that carry both places (#21).
- Whether the never-named Piura locality codes are the moved localities. That needs CDC's locality catalogue, which isn't public.
- What drove the rest of Piura district's 2016 drop.
- Bagua before 2006: whether 010201 then meant La Peca's old code or a back-cast. Either way the fix is the same: pool 010201 and 010206 before 2009.
