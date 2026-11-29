# What `ubigeo` means in the national case file, and which codes are valid when

Ticket: [#11](https://github.com/Goberlab/dengue-data-pipeline/issues/11). Prototype code: [`prototypes/ubigeo-validity/`](../../prototypes/ubigeo-validity/). Data: the live datosabiertos file (`datos_abiertos_vigilancia_dengue_2000_2025_0.csv`, Last-Modified 2026-10-22, 1,065,274 rows), checked against INEI SISCONCODE versions 1 to 9 (2010 to 2026) and the 72 district creations listed in the [district geography research](https://github.com/Goberlab/dengue-data-pipeline/blob/research/district-geography/docs/research/district-geography.md) (#7).

## Short answer

`ubigeo` is the INEI code of the district of probable infection. The file writes every year in **current codes but contemporaneous boundaries**. CDC re-keyed old codes to today's list: Putumayo, Datem del Marañón, Mazamari and Pangoa all carry their post-2014 codes back to 2000. Splits run the other way. A new district has no rows until surveillance starts coding it, one to seven years after its creation law, and in the meantime its cases sit under the parent. For the pilot, that matters in one place: Piura (200101) holds Veintiséis de Octubre's (200115) cases from 2013 to 2015, and part of them through 2017.

All 662 codes in the file are valid in SISCONCODE 2026. None is a retired code, and every code keeps one name across 26 years. A "valid in year Y" check against the code list of the time would wrongly reject the 377 rows that use re-keyed codes in years before INEI issued them. The useful check is different. Does a child district report before its parent stops absorbing it?

## What the dictionary and the data say

The datosabiertos dictionary defines `ubigeo` as "Código de ubigeo del lugar probable de infección", values "Estandar INEI". It defines `distrito` and `localcod` the same way (place of infection) and `diresa` as "Dirección de salud que notifica".

The data agree with place of infection, with one twist:

- Only 55 of 1,065,274 rows (0.005%) have an infection department different from the notifying DIRESA's department, and 52 of those are Lambayeque in 2005 (cases from Jaén, Bagua, Tarapoto, Los Olivos). Peru's bulletins report imported cases every year in Lima, Arequipa and Tacna, yet Tacna and Huancavelica have no rows, Moquegua 1 and Arequipa 28.
- `diresa` is not simply derived from `ubigeo`. Piura's Morropón province moves from DIRESA code 32 to 48 in 2022, and San Ignacio province's districts appear under a second code (35) only in 2025. Tambogrande, in Piura province, is notified under Sullana's code 31 (11,678 rows). So it records a real notifying network.

That leaves two readings: the open file drops cases notified outside their department of infection, or CDC rewrites `diresa` to the infection side. Either way, `ubigeo` is place of infection and the file holds essentially no cross-department imported cases. Which reading is true is a question for the totals check (#10), and I've left it there.

## Codes against INEI's lists

| Check | Result |
| :--- | :--- |
| Distinct codes | 662, all 6 digits, all in SISCONCODE 2026 |
| Retired codes (120699 Mazamari-Pangoa, 160109, 160114) | 0 rows |
| Codes with more than one name | 0 |
| Names differing from SISCONCODE 2026 | 3 spellings: Raimondi/Raymondi, Caspizapa/Caspisapa, Nazca/Nasca (plus Ñ exported as U+FFFD) |

Re-keyed codes used before INEI issued them:

| Code | District | INEI change | Code at the time | Rows in the old-code period |
| :--- | :--- | :--- | :--- | ---: |
| 160801 | Putumayo | Ley 30186, May 2014 | 160109 | 159 |
| 160803 | Teniente Manuel Clavero | Ley 30186, May 2014 | 160114 | 1 |
| 160701 to 160705 | Barranca, Cahuapanas, Manseriche, Morona, Pastaza | Ley 28593, Aug 2005 | 1602xx | 16 |
| 120604, 120606 | Mazamari, Pangoa | INEI merged them as 120699 in 2010 to 2013 | 120699 | 201 |

Bagua (010201) is the one district with rows before its creation: 927 rows from 2000 to 2005, though Ley 28884 created it out of La Peca in 2006. La Peca (010206) has no rows until 2009, and the pre-2009 010201 rows include La Peca localities. Before 2009, treat 010201 and 010206 as one unit.

The pre-2005 Alto Amazonas codes for the Datem districts, flagged UNCONFIRMED in #7, cannot be recovered from this file because CDC already re-keyed them. Locality codes still carry the trace: 160701 rows from 2007 include `localcod` 1602030045.

## District first created vs first reports

Of the 72 districts created from 2000 to 2026, 40 ever report a case. None reports before its creation year (Bagua aside). The first report comes a median of 3 years after the law. That lag only matters where the parent had cases during it:

| Child | Created | First coded | Parent rows in the gap | Child share once coded | Child population share (2018) |
| :--- | :--- | :--- | ---: | ---: | ---: |
| **200115 Veintiséis de Octubre** | 2013-02 | 2016 (onset week 5) | 5,028 | 31% | 51% |
| 100608 Castillo Grande | 2015-12 | 2018 | 761 | 19% | 20% |
| 080913 Villa Kintiarina | 2015-10 | 2017 | 403 | 5% | 11% |
| 130112 Alto Trujillo | 2022-12 | 2024 | 4,443 (2023 outbreak) | 15% | not in 2018 table |
| 190308 Constitución | 2010-06 | 2015 | 225 | 55% | 44% |
| 160804 Yaguas | 2014-05 | 2024 | 241 | 8% | 14% |
| **240203 Canoas de Punta Sal** | 2006-04 | 2009 | 18 | 37% | 31% |
| 070107 Mi Perú | 2014-05 | 2021 | 9 | 11% | 11% |

Full table for all 72: `data/prototypes/ubigeo-validity/created_vs_first_report.csv`. Eight of the 32 districts that never report have parents with rows after the creation. Only Uchuraccay (050410) matters: its parents Huanta and Sivia have 1,226 rows since 2014, so some of those may be Uchuraccay's. The rest have 2 to 18 parent rows, or are too new (Santa Rosa de Loreto, 2025; Sangani, 2026, after the file ends). Most silent districts are highland or Huancavelica districts with no dengue at all.

The ticket's "300 of 662 codes first appear in 2014 or later" is mostly spread, not new codes. Only 34 of the 300 are districts created since 2000. The other 266 existed in 2000 and had their first case later. Districts with at least one row grew from 90 in 2000 to 561 in 2024.

## Pilot regions

**Piura.** Veintiséis de Octubre is the only split. Its absorption shows up in the locality codes. `localcod` (filled from 2007) is the district code plus a 4-digit locality number, and `localidad` is joined from a locality catalogue at export time. 44 Piura locality codes never resolve to a name in any row. They carry 11 to 78% of Piura's rows from 2009 to 2017, then fall to almost nothing once 200115 is coded. Castilla, Catacaos and Sullana have none. My reading is that these are the old Piura numbers of localities that moved to 200115 and were renumbered. Their share in 2013 to 2015 (30 to 36%) matches 200115's share in the large seasons after it is coded (25 to 38%).

![Piura family rows by code and locality](ubigeo-validity/piura-split.png)

| Year | Piura, other rows | Piura, orphan locality codes | Veintiséis de Octubre |
| ---: | ---: | ---: | ---: |
| 2012 | 89 | 14 | 0 |
| 2013 | 74 | 32 | 0 |
| 2014 | 1,131 | 553 | 0 |
| 2015 | 2,064 | 1,174 | 0 |
| 2016 | 663 | 131 | 480 |
| 2017 | 12,095 | 879 | 6,652 |
| 2018 to 2020 | 106 | 2 | 35 |
| 2021 | 121 | 36 | 43 |
| 2022 | 796 | 39 | 360 |
| 2023 to 2025 | 15,788 | 1 | 5,999 |

So from 2013 to 2015, about a third of the rows under 200101 are infections in what is now 200115. In 2016 and 2017 another 1,010 still leak to the parent through stale locality codes. From 2023 on the split is clean. The orphan count is a lower bound, since rows with a blank `localcod` (4,974 under 200101 in 2017 alone) can't be tested. Before 2013 the orphan rows are legitimately Piura: the territory belonged to it then.

The ticket's "Piura drops from 3,238 to 794 in 2016" is half split and half epidemic. 480 rows moved to the new code, and the 200101+200115 family still fell from 3,238 to 1,274 while neighbouring Castilla held steady (1,134 to 1,241).

**Tumbes.** Canoas de Punta Sal was created in April 2006 and first coded in 2009. Its parents, Zorritos and Casitas, had only 18 rows in 2006 to 2008. That's a negligible artefact, and the locality test can't reach it anyway because `localcod` starts in 2007. Before 2006 its territory is in Zorritos and Casitas, which is correct for the time.

**Lambayeque.** It had no splits since 1998.

Coverage: 112 of 116 pilot districts have at least one row (Lambayeque 37/38, Piura 62/65, Tumbes 13/13). The four without rows are Incahuasi, Lagunas, Montero and Sicchez, all highland.

## What the spec should take from this

1. **Key the panel on the case file's codes as they are.** They are current INEI codes and all exist in SISCONCODE 2026. Don't re-key back to codes of the time.
2. **Ship a district lineage table** (child, parents, creation date, first-coded epi-week) built from #7's 72 creations plus this file's first reports. The panel can then mark parent district-weeks between a child's creation and its first coded week as covering parent plus child territory.
3. **Child district-weeks before first coding are missing, not zero.** That's the missing-is-not-zero rule applied to geography.
4. **Don't reallocate absorbed counts.** The orphan-locality share is a diagnostic, not a split rule: it misses blank localities and is unproven outside Piura. The modeler can pool the family or drop the window.
5. **Pilot windows to flag:** 200101 and 200115 for 2013 to 2017, 010201 and 010206 before 2009 (outside the pilot), 240201, 240202 and 240203 for 2006 to 2008.
6. **Use orphan locality codes as a QA check** on every new release. Santa Rosa de Loreto (2025) and Sangani (2026) are the next splits to watch. A parent whose orphan share jumps, or a child that stays silent while its parent reports, is the signal.

## Not settled here

- Whether cross-department imported cases are dropped or reassigned. Left for #10, which compares totals with bulletins.
- Whether the orphan Piura localities are the moved ones. That needs CDC's locality catalogue, which isn't public. The timing and shares fit, and no control district shows the pattern.
- Bagua before 2006: whether 010201 then meant La Peca's old code or a back-cast. Either way the fix is the same, pool 010201 and 010206 before 2009.
