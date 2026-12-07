# Observatorio Gate 3 verification

**Production ingest remains on hold at 2026 SE 47.** Independent TOTAL exports passed in the pilot and nationally. The six-district check failed exact agreement. Metaxénicas had 36 more cases, and its publication date was one day later.

| Live read, 7 December 2026 | Start (UTC) | Completed (UTC) | Fecha de corte | Actualización |
|---|---|---|---|---|
| Observatorio national snapshot | 2026-12-07T16:21:03Z | 2026-12-07T16:42:22Z | 2026-11-28 | 2026-12-02 |
| Observatorio independent national TOTAL | 2026-12-07T16:23:57Z | 2026-12-07T16:29:10Z | 2026-11-28 | 2026-12-02 |
| Observatorio monthly pilot check | 2026-12-07T16:21:08Z | 2026-12-07T16:23:55Z | 2026-11-28 | 2026-12-02 |
| Metaxénicas sentinel charts | 2026-12-07T16:24:02Z | 2026-12-07T16:24:57Z | 2026-11-28 | 2026-12-03 |

Each Observatorio run checked the page labels before and after the downloads. Metaxénicas displayed the same cut date and epi-week in its session and on the final page read. Its publication date was one day later. [Observatorio](https://app7.dge.gob.pe/maps2/shiny_observatorio_web/) · [Metaxénicas](https://app7.dge.gob.pe/maps2/shiny_metaxenicas_web/)

## Check A. Independent TOTAL export

**Pass.** For each surveillance district and onset week from SE 01 through 47, the independent `Tipo caso = TOTAL` count equalled `CONFIRMADO + PROBABLE`. All three exports had the same keys and one row per key. The comparison used the `Distrito` sheet and excluded post-cut padding. The national result includes the pilot and counts Lima once. For each case class, the 2,021 Lima Metropolitana cells and 6,016 Lima Región cells were disjoint and reproduced all 8,037 canonical Lima counts.

| Scope | Districts | District–epi-week cells | Confirmed | Probable | TOTAL | Nonzero residuals |
|---|---:|---:|---:|---:|---:|---:|
| Piura | 65 | 3,055 | 12,945 | 9,757 | 22,702 | 0 |
| Tumbes | 13 | 611 | 2,137 | 1,282 | 3,419 | 0 |
| Lambayeque | 38 | 1,786 | 13,703 | 9,398 | 23,101 | 0 |
| National | 1,891 | 88,877 | 93,641 | 42,684 | 136,325 | 0 |

The monthly pilot command fetched nine workbooks for epi-year 2026 (`CONFIRMADO`, `PROBABLE`, and `TOTAL` across Piura, Tumbes, and Lambayeque). To keep the one-off national cross-check within five minutes without re-downloading 50 existing case-class workbooks, the national check paired 25 ad-hoc 2026 `TOTAL` exports with the same cut's already-validated national C/P workbooks (79 workbooks in total) and verified that the Lima Metropolitana and Lima Región exports partitioned canonical Lima with zero differences. The committed `observatorio-total-check --departments all` command runs a standalone 75-workbook check (fetching `CONFIRMADO`, `PROBABLE`, and `TOTAL` together for all 25 canonical departments).

## Check B. Six sentinel districts

The two apps agreed on **539 of 564** district–epi-week–case class counts. The comparison used the Metaxénicas `ten-fig02a-echart` series. Each query verified the rendered chart's department, province and district against the six names selected for Gate 3. [Sentinel definitions](https://github.com/Goberlab/dengue-data-pipeline/blob/research/cdc-dashboards/docs/research/cdc-dashboards.md#test-panel-and-sentinel-districts)

**Check B did not pass for production acceptance.** Observatorio reported 15,206 cases and Metaxénicas 15,242. All 25 differences were higher in Metaxénicas, by 15 confirmed and 21 probable cases in total (0.236% of its six-district count). Of the 36 additional cases, 28 fell in SE 40–46 and eight in SE 22–39. Two details complicate a pure lag reading: all 12 case-class counts agreed in SE 47 (the newest epi-week, where a one-day-newer extract would ordinarily add cases), and all eight differences in SE 22–39 are `+1` confirmed with no matching decrease in probable (new confirmed additions rather than probable-to-confirmed reclassifications). A one-day publication lag remains plausible if both apps freeze notifications at the cut date while late entries or retrospective district updates land on 3 December.

Neither export dates individual revisions, and ADR-0002 specifies no numeric Gate 3 tolerance for an update-date gap. The closest precedent is the #3 dashboard research ([docs/research/cdc-dashboards.md](https://github.com/Goberlab/dengue-data-pipeline/blob/research/cdc-dashboards/docs/research/cdc-dashboards.md) on branch `research/cdc-dashboards`), where Piura department ran −29 / 19,263 (−0.15%) across a two-day update gap and was counted as a match; 0.236% across one day is in the same range. Still, without a same-date comparison these reads leave production acceptance open while not establishing the beyond-lag failure required to activate the Tier 1 pilot fallback. [Source decision](../adr/0002-case-series-sources.md)

**Next step to clear Check B:** rerun `archiver/check_sentinels.py` once both apps show the same `Actualización` date, or compare Metaxénicas `ten-tbl06a/c` department totals against Observatorio to distinguish late case entry from cross-district reassignments.

A second live Metaxénicas session (16:29:13–16:30:21 UTC) reproduced all 564 values. The checker returned exit code 1 on both comparisons. The two reads used the same nine-workbook Observatorio pilot snapshot.

| Surveillance district | UBIGEO | Observatorio C / P | Metaxénicas C / P | Unequal class cells / 94 |
|---|---|---:|---:|---:|
| Piura | 200101 | 629 / 814 | 629 / 815 | 1 |
| Castilla | 200104 | 1,203 / 1,073 | 1,204 / 1,074 | 2 |
| Tambo Grande | 200114 | 2,348 / 1,085 | 2,353 / 1,087 | 7 |
| Chiclayo | 140101 | 3,654 / 2,134 | 3,660 / 2,148 | 11 |
| Olmos | 140308 | 527 / 188 | 527 / 188 | 0 |
| Tumbes | 240101 | 1,059 / 492 | 1,062 / 495 | 4 |

<details>
<summary>Counts by onset week for all six surveillance districts</summary>

Each cell gives confirmed/probable. One pair means both apps agreed. Where counts differ, the Observatorio pair comes first, followed by the Metaxénicas pair.

| 2026 SE | Piura | Castilla | Tambo Grande | Chiclayo | Olmos | Tumbes |
|---:|---:|---:|---:|---:|---:|---:|
| 01 | 2/0 | 3/0 | 0/0 | 1/0 | 5/0 | 1/0 |
| 02 | 0/0 | 0/0 | 0/0 | 0/0 | 3/0 | 5/0 |
| 03 | 1/0 | 2/0 | 0/0 | 2/0 | 0/0 | 9/0 |
| 04 | 1/0 | 2/0 | 0/0 | 0/0 | 0/0 | 2/0 |
| 05 | 3/0 | 3/0 | 0/0 | 0/0 | 2/0 | 5/0 |
| 06 | 1/0 | 2/0 | 0/0 | 0/0 | 2/0 | 13/0 |
| 07 | 1/0 | 5/0 | 1/0 | 1/0 | 1/0 | 8/0 |
| 08 | 4/0 | 3/0 | 0/0 | 3/0 | 3/0 | 17/0 |
| 09 | 7/0 | 8/0 | 6/0 | 4/0 | 2/0 | 12/0 |
| 10 | 3/0 | 7/0 | 3/0 | 2/0 | 6/0 | 25/0 |
| 11 | 1/0 | 2/0 | 10/0 | 3/0 | 4/0 | 31/0 |
| 12 | 6/1 | 0/0 | 9/0 | 3/0 | 6/0 | 30/0 |
| 13 | 2/0 | 2/0 | 8/0 | 4/0 | 2/0 | 8/0 |
| 14 | 2/0 | 9/0 | 18/0 | 6/0 | 1/0 | 19/0 |
| 15 | 4/0 | 8/0 | 23/0 | 10/0 | 4/0 | 22/0 |
| 16 | 4/0 | 2/0 | 35/0 | 13/0 | 19/0 | 16/0 |
| 17 | 7/1 | 5/0 | 28/0 | 20/0 | 17/0 | 9/0 |
| 18 | 5/0 | 4/0 | 41/0 | 14/0 | 17/0 | 17/0 |
| 19 | 6/0 | 1/0 | 58/0 | 28/0 | 8/0 | 18/0 |
| 20 | 11/0 | 5/0 | 119/0 | 34/0 | 24/0 | 18/1 |
| 21 | 5/0 | 7/0 | 138/1 | 33/0 | 24/0 | 15/0 |
| 22 | 13/0 | 6/0 | 116/1 → 117/1 | 71/0 | 26/0 | 11/0 |
| 23 | 17/1 | 6/1 | 158/0 → 159/0 | 54/0 | 22/0 | 15/0 |
| 24 | 6/0 | 5/0 | 109/0 | 56/0 | 10/0 | 21/0 |
| 25 | 11/1 | 14/0 | 64/0 | 69/0 | 4/0 | 15/0 |
| 26 | 12/0 | 11/0 | 87/0 | 72/0 | 20/0 | 3/0 |
| 27 | 11/0 | 18/0 | 107/1 | 68/0 | 16/0 | 16/0 |
| 28 | 7/0 | 8/0 | 72/0 | 61/0 | 9/0 | 15/0 |
| 29 | 9/0 | 21/0 | 78/0 | 62/0 → 63/0 | 11/0 | 10/0 |
| 30 | 9/0 | 23/0 | 58/0 | 82/0 | 14/0 | 22/0 |
| 31 | 16/1 | 32/2 | 75/0 | 86/1 | 15/0 | 15/1 |
| 32 | 5/0 | 39/2 | 62/1 | 145/0 → 146/0 | 12/0 | 16/0 → 17/0 |
| 33 | 14/2 | 41/0 | 66/0 | 133/0 | 20/0 | 24/2 |
| 34 | 13/0 | 37/2 | 79/2 | 127/29 | 11/0 | 33/2 |
| 35 | 20/2 | 33/0 | 98/0 → 99/0 | 142/60 | 10/13 | 47/4 |
| 36 | 15/0 | 40/6 | 85/0 | 112/70 → 113/70 | 14/19 | 46/7 |
| 37 | 20/4 | 49/5 | 76/1 | 143/73 | 4/13 | 45/10 |
| 38 | 15/5 | 44/17 | 64/1 | 144/77 | 9/28 | 39/6 |
| 39 | 22/14 | 58/37 | 78/4 → 79/4 | 161/103 | 21/13 | 61/3 |
| 40 | 27/9 | 80/38 | 50/71 | 200/110 → 200/111 | 18/17 | 34/23 |
| 41 | 32/7 | 83/63 | 65/77 | 221/174 → 221/177 | 22/19 | 34/35 |
| 42 | 51/10 | 96/74 | 60/85 → 61/85 | 251/173 → 253/173 | 33/15 | 38/22 |
| 43 | 38/74 | 70/116 → 71/116 | 54/138 | 274/235 → 274/238 | 19/10 | 48/5 |
| 44 | 59/145 | 87/175 | 25/158 | 251/373 → 251/376 | 22/18 | 44/66 |
| 45 | 51/176 | 123/226 | 23/212 → 23/213 | 208/334 → 209/336 | 7/20 | 72/96 → 73/96 |
| 46 | 46/226 → 46/227 | 91/199 → 91/200 | 38/214 → 38/215 | 223/234 → 223/236 | 4/3 | 33/183 → 34/186 |
| 47 | 14/135 | 8/110 | 4/118 | 57/88 | 4/0 | 2/26 |

</details>

## Staging and reproduction

The national staging run validated 54 workbooks covering 2018–2026, including both Lima subsets, with 1,938,280 district rows across case classes. The recorded completion time sets `available_at`. An independent read verified the SHA-256 hashes of all 79 national snapshot and TOTAL workbooks. A second national invocation at 16:42:27 UTC returned `changed=false` for the same cut. Two local cut-log reads established and retained the same baseline, with `cut_advanced=false` in the step output. The 17 unit tests passed. All downloads stayed in gitignored local staging.

```sh
uv run archiver/archive.py observatorio --force
uv run archiver/archive.py observatorio-total-check
uv run archiver/check_sentinels.py path/to/pilot_meta.json /tmp/gate3-sentinels.json
uv run archiver/archive.py observatorio-total-check --departments all   # standalone 75-workbook national check
uv run --with openpyxl==3.1.5 python -m unittest discover -s archiver
```
