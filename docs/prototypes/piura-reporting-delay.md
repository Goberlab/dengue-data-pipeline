# Reporting delay in Piura, 2023 to 2026

Prototype for ticket [#12](https://github.com/Goberlab/dengue-data-pipeline/issues/12). Scripts are in [`prototypes/piura-reporting-delay/`](../../prototypes/piura-reporting-delay/). Every number below comes from `analyze.py`, run on 2026-11-29 against:

- DIRESA Piura's vector-borne file `dataset_metaxenicas_saneada020726.csv` (SHA-256 `26382352…c49d71`, last modified 2026-07-02), in `data/raw/piura-metaxenicas-csv-20261123/`.
- The national file `datos_abiertos_vigilancia_dengue_2000_2025_0.csv` (Last-Modified 2026-10-22), in `data/raw/datosabiertos-dengue-current-20261022/`.
- The CDC extract frozen at 2023 SE 19 (Mills et al.), in `data/raw/mills-peru-dengue-province/`.

"Closed C+P" below means rows whose class in the file is confirmed or probable. The file also keeps discarded rows (D), which the national file drops.

## Short answer

The delay from onset to notification is short. Median 3 days in every year, 90th percentile 7 to 9 days, and 91 to 97% of cases notified by the end of the epi-week after onset.

What limits the panel is the later step, entry into NotiWeb (`FECHA_ING`). Take an issue week that starts on a Sunday. By then only 24 to 36% of the latest onset week's final count has been entered, and two weeks back it is 65 to 86%. At the 2023 peak the two-weeks-back figure fell to 56%.

So yes, the last one or two onset weeks are provisional at every issue week, and the H1 lag needs either a nowcast or the modeler skipping that week. Revisions also go both ways. The CDC snapshot at 2023 SE 19 had the latest Piura week at 44% of its closed count, while weeks 2 to 6 back sat 15 to 40% above closed, because probables later discarded were still counted.

The Piura file and the national file are the same database. Counts by district and onset week agree on 97 to 99.8% of cells, and the two `UBIGEO` columns hold the same value.

## What the file is

| Onset epi-year | Cut (`FECHA_CORTE`) | Dengue rows | C | P | D | Last entry |
|---|---|---|---|---|---|---|
| 2023 | 2025-05-22 | 109,153 | 79,359 | 29 | 29,408 | 2024-03-18 |
| 2024 | 2025-05-22 | 57,647 | 32,226 | 46 | 25,198 | 2025-03-03 |
| 2025 | 2026-07-01 | 11,926 | 1,117 | 1 | 10,696 | 2026-03-09 |
| 2026 | 2026-07-01 | 10,150 | 3,352 | 1,870 | 4,824 | 2026-06-30 |

Class counts are Piura `UBIGEO` only (tables 0a, 0c). Two cuts are stitched together. 2023 and 2024 were taken after annual closure, so their last entries fall about when DS 046 says the year's database is closed (SE 9 of the next year). 2026 is live and right-truncated, so delay statistics for 2026 use onsets up to SE 16 (2026-04-25), which leaves nine or more weeks of follow-up.

Checks (table 0b): `ANO` is the onset epi-year on every row, and `SEMANA_NOT` equals the MINSA (CDC MMWR) week of `FECHA_NOT` on every row. No row is notified before onset. 1,072 rows (0.6%) have an entry date before their notification date.

The 7th character of `E_SALUD` marks the notifying subsector (table 0d): A for MINSA and regional facilities, C for EsSalud, D for police and armed forces, X for private clinics. The letter is read from facility names. No dictionary defines it.

## Delay distributions

Closed C+P, Piura `UBIGEO`, in days (tables 1a to 1c):

| Onset year | n | Onset to notification: median, p90 | ≤ 7 d | ≤ 14 d | ≤ 28 d | Notification to entry: median, p90 | Onset to entry: median, p90 | ≤ 7 d | ≤ 14 d | ≤ 28 d |
|---|---|---|---|---|---|---|---|---|---|---|
| 2023 | 79,388 | 3, 7 | 92.2% | 96.0% | 97.4% | 2, 72 | 6, 77 | 56.9% | 70.1% | 77.2% |
| 2024 | 32,272 | 3, 9 | 87.9% | 92.2% | 94.6% | 1, 19 | 5, 41 | 65.7% | 79.5% | 86.4% |
| 2025 | 1,118 | 3, 7 | 92.0% | 98.8% | 99.6% | 2, 20 | 6, 24 | 59.8% | 82.1% | 91.9% |
| 2026 (to SE 16) | 1,453 | 3, 8 | 89.7% | 96.6% | 98.4% | 1, 4 | 4, 13 | 78.3% | 91.3% | 95.4% |

In epi-weeks (tables 2a, 2b), notification falls in the onset week itself for 51 to 55% of cases, and within one week after for 91 to 97%. Entry is slower: 24 to 36% enter in the onset week, 65 to 86% within one week, 72 to 93% within two, and 79 to 97% within four.

Discarded rows are notified as fast as confirmed ones (table 1d). The class does not change the onset-to-notification delay.

### The long tail is EsSalud entering in batches

In 2023, 23% of EsSalud's closed C+P cases were entered more than 60 days after notification, against 3% for MINSA facilities (table 1e). Of the twelve facility-years with the most late entries, eleven are EsSalud (table 1g). Hospital III José Cayetano Heredia alone had 3,107, with a median of 133 days. The late entries arrive in batches: about 200 a day on 2023-07-31 to 08-02, 2023-10-12 to 16, and 2024-01-19 to 02-07, just before annual closure (table 1h). EsSalud's backlog shrank in 2024 (7% over 60 days) and 2025 (under 1%).

![Entries by notifying subsector](piura-reporting-delay/entries-by-subsector.png)

### By epidemic phase

Phases are set per year from the weekly closed C+P count by onset week, smoothed over three weeks (table 3a). Peak means the run of weeks around the maximum at 60% of it or more. Rising and falling are the weeks before and after, and inter-season means under 15% of the maximum. 2025 had no season (at most 58 cases a week), so it gets no phases.

| Year | Rising | Peak | Falling |
|---|---|---|---|
| 2023 | SE 12 to 18 | SE 19 to 24 (38,896 cases) | SE 25 to 31 |
| 2024 | SE 3 to 8 | SE 9 to 18 (20,500 cases) | SE 19 to 23 |
| 2026 | SE 11 to 19 | SE 20 to 24 (provisional, file cut 2026-07-01) | |

Onset to notification barely moves with phase (tables 3b, 3e). The median stays at 3 days throughout. Pooled, the p90 is 6 days in rising and inter-season weeks and 8 days at the peak, and the share within 7 days drops from 94% to 89%. 2024's falling phase had the longest tail (p90 15 days).

Entry is what slips. At the 2023 peak, the onset-to-entry median was 8 days and the p90 130, against 5 and 51 to 67 in the other phases. Only 48% of peak cases were entered within 7 days. The slowdown hit every subsector, so it is the surge, not only EsSalud: by k = 1, MINSA facilities had entered 61% of peak-week cases against 85% in other weeks, and EsSalud 49% against 60% (table 4e). 2024's peak shows no such slip: its notification-to-entry p90 is 21 days, against 9 to 25 days in the other phases.

![Weekly series and one-week completeness](piura-reporting-delay/season-and-k1.png)

## What was knowable at each issue week

For onset week w and lag k, the table gives the share of w's closed C+P count already notified, or already entered, by the Saturday that ends epi-week w + k. At an issue week starting the next Sunday, k = 0 is the most recent complete onset week. The "Wednesday" column moves the cut four days later, to when the Observatorio usually cuts its data (#3). Tables 4a and 4c:

| Onset year | k | Notified | Entered by Saturday | Entered by Wednesday |
|---|---|---|---|---|
| 2023 | 0 | 55.4% | 26.0% | 54.6% |
| 2023 | 1 | 94.8% | 65.1% | 70.0% |
| 2023 | 2 | 96.4% | 72.3% | 74.5% |
| 2024 | 0 | 53.2% | 30.5% | 63.6% |
| 2024 | 1 | 90.6% | 73.5% | 79.4% |
| 2024 | 2 | 92.8% | 81.5% | 83.3% |
| 2025 | 0 | 50.8% | 23.9% | 59.9% |
| 2025 | 1 | 96.6% | 71.4% | 82.1% |
| 2026 | 0 | 53.9% | 36.1% | 75.5% |
| 2026 | 1 | 93.5% | 85.6% | 91.9% |
| 2023 peak | 0 | 52.3% | 19.7% | 45.2% |
| 2023 peak | 1 | 92.1% | 55.6% | 60.6% |

Week-to-week spread is wide (table 4b). In 2023 at k = 1, the middle 80% of onset weeks ran from 57% to 86% entered. The ratio moves with the season and the backlog, so one fixed inflation factor would be wrong.

![Completeness by lag](piura-reporting-delay/completeness-by-lag.png)

### `FECHA_ING` holds up against a real snapshot

The CDC extract frozen at 2023 SE 19 is a record of what the national system held mid-season. Table 5 lines it up against the Piura file:

1. **The extract can't predate 2023-05-16.** Its onset week 19 count (2,238) exceeds the rows of any class the Piura file shows entered by 2023-05-15 (1,750) and is first covered on 05-16 (2,485). Week 18 fits the same date (table 5c). The extract's own date is unknown, so this doesn't bound the national system's lag behind regional entry. It does match the Wednesday-cut estimate above: the snapshot held 44% of week 19's closed count, and the Wednesday cut gives 45% for k = 0 at the 2023 peak.
2. **`FECHA_ING` does not move when a record is reclassified.** For onset week 13, the snapshot still had 1,201 probables open, and all of them were later confirmed or discarded. Yet only 210 of that week's 3,317 rows carry a `FECHA_ING` after 2023-05-20 (table 5b). If `FECHA_ING` were a last-modified date, at least 1,201 would. The pattern repeats for weeks 1 to 17. It behaves as a first-entry date.
3. **Revisions go both ways.** Against the closed file, the snapshot's latest week (19) was 56% low and week 18 was 2% high. Weeks 13 to 16 were 26 to 40% high, and weeks 1 to 12 were 7 to 17% high. The excess is probables that closure later discarded: 65% of the snapshot's Piura cases for 2023 were probable, against under 0.1% in the closed file. The Piura file can't show when each case was discarded, because it keeps only the final class.

## Piura file against the national file

Table 6a, closed C+P with a Piura `UBIGEO`:

| Year | Piura file | National file | Difference |
|---|---|---|---|
| 2023 | 79,388 | 79,304 | +84 (0.11%) |
| 2024 | 32,272 | 32,246 | +26 (0.08%) |
| 2025 | 1,118 | 1,117 | +1 |

At district × onset week (table 6b), 96.8% of cells are identical in 2023, 97.5% in 2024 and 99.8% in 2025, and 99.1 to 100% are within one case. The largest single-cell gap is 17 cases. At region × onset week (table 6c), the largest gap is 17 cases (1.2%) in 2023 and 11 in 2024. The two files differ a little on class (in 2024 the Piura file has 46 probables where the national file has 1), not on totals.

### `UBIGEO` is the same field in both files

DIRESA Piura's dictionary says `UBIGEO` and the district names are the patient's residence. The datosabiertos dictionary says the national `ubigeo` is the probable place of infection. The files share no case ID, so rows were matched on onset year, onset week, age, age unit, sex and ICD code, keeping only keys that are unique on both sides:

- 1,661 of 1,662 one-to-one matches carry the same `UBIGEO` in both files (table 6d). In 642 of them the notifying facility is in a different district, so `UBIGEO` is not simply the facility's district.
- 382 closed C+P rows in the Piura file have a `UBIGEO` outside Piura. For 349 of them, the national file has a row with the same key and the same non-Piura `UBIGEO` (table 6e).

Both dictionaries describe one NotiWeb field. Whether that field is residence or place of infection is a question for #11, and comparing these two files can't settle it.

## Decisions needed

1. **Correction in the pipeline.** Apply no delay correction in the pipeline (recommended). Store every weekly Observatorio snapshot's count by onset week as its own version with its `available_at`, as the map already plans, and leave nowcasting or dropping the last week to the modeler. The alternative is a pipeline-side nowcast column, which would put a model inside the panel.
2. **Reconstructed history for Piura.** Ship a small reporting-delay table for Piura, 2023 to 2026, with counts by district, onset week and entry week, built from `FECHA_ING`, as a reference next to the panel and outside it (recommended). It gives the modeler a reporting triangle to train a nowcast on before the archiver has a season of snapshots. It is a lower bound on what the live source showed, because it has no probables that were later discarded. The other options are to load it into the panel as a reconstructed version, or not to ship it.

## For the spec

- A count by onset week takes its `available_at` from the snapshot it was read from, never from the onset week plus a fixed lag.
- Expect the latest onset week to hold about 45 to 75% of its closed count at the Observatorio's Wednesday cut, and the week before it about 60 to 92%. Expect weeks 2 to 6 back to run up to 40% above closed while probables are pending.
- EsSalud is the slow channel. Pooled over 2023 to 2025, 79% of its closed C+P were entered within 8 weeks of the onset week, against 97% for MINSA facilities (table 4d).
- The Piura file can't replace the Observatorio as a live source. It has had two cuts, a year apart. It is a validation and delay-modeling source.

## For the gap register

- No source records a case's class over time. Discard timing, the cause of the upward revisions, can only be seen through snapshots. The archiver captures them from 2026-11 on. A CDC Perú or DIRESA request for NotiWeb's audit dates would fill the past.
- `FECHA_ING` is the regional entry date. The lag from it to the national database, and to the Observatorio, is unmeasured. The 2023 SE 19 extract fits a cut three days after the week ends, but its exact date is unknown. A few weeks of archiver snapshots set against a later Piura cut would measure it.
- Tumbes and Lambayeque publish no case-level file, so their delays can only come from archived snapshots.
