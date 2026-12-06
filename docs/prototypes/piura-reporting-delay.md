# Reporting delay in Piura, 2023 to 2026

Prototype for ticket [#12](https://github.com/Goberlab/dengue-data-pipeline/issues/12). Scripts are in [`prototypes/piura-reporting-delay/`](../../prototypes/piura-reporting-delay/). Every number below comes from `analyze.py`, run on 2026-11-29 and again on 2026-12-05 with section 7 added after review. Two figures come only from the reviewer's own checks and are marked as such: the Salitral cell and the 45% and 75% peak thresholds. Inputs:

- DIRESA Piura's vector-borne file `dataset_metaxenicas_saneada020726.csv` (SHA-256 `26382352…c49d71`, last modified 2026-07-02), in `data/raw/piura-metaxenicas-csv-20261123/`.
- The national file `datos_abiertos_vigilancia_dengue_2000_2025_0.csv` (Last-Modified 2026-10-22), in `data/raw/datosabiertos-dengue-current-20261022/`.
- The CDC extract frozen at 2023 SE 19 (Mills et al.), in `data/raw/mills-peru-dengue-province/`.

"Closed C+P" below means rows whose class in the file is confirmed or probable. The file also keeps discarded rows (D), which the national file drops.

## Short answer

The delay from onset to notification is short. Median 3 days in every year, 90th percentile 7 to 9 days, and 91 to 97% of cases notified by the end of the epi-week after onset.

What limits the panel is the later step, entry into NotiWeb (`FECHA_ING`). Take an issue week that starts on a Sunday. By then only 24 to 36% of the latest onset week's final count has been entered, and two weeks back it is 65 to 86%. At the 2023 peak the two-weeks-back figure fell to 56%.

So yes, the last one or two onset weeks are provisional at every issue week, and the H1 lag needs either a nowcast or the modeler skipping that week. Revisions also go both ways. The CDC snapshot at 2023 SE 19 had the latest Piura week at 44% of its closed count, while weeks 2 to 6 back sat 15 to 40% above closed, because probables later discarded were still counted. That snapshot is the one CDC published that week: its Piura week 19 count (2,238) is the one in the 2023 SE 19 Sala Situacional PDF.

These percentages describe regional entry into NotiWeb, not what a public source showed. They move with the assumed cut day, and they are not a bound in either direction (see "Decisions" below).

The Piura file and the national file are the same database. Counts by district and onset week agree on 97 to 99.8% of cells, and the two `UBIGEO` columns hold the same value.

## What the file is

| Onset epi-year | Cut (`FECHA_CORTE`) | Dengue rows | C | P | D | Last entry |
|---|---|---|---|---|---|---|
| 2023 | 2025-05-22 | 109,153 | 79,359 | 29 | 29,408 | 2024-03-18 |
| 2024 | 2025-05-22 | 57,647 | 32,226 | 46 | 25,198 | 2025-03-03 |
| 2025 | 2026-07-01 | 11,926 | 1,117 | 1 | 10,696 | 2026-03-09 |
| 2026 | 2026-07-01 | 10,150 | 3,352 | 1,870 | 4,824 | 2026-06-30 |

Class counts are Piura `UBIGEO` only (tables 0a, 0c). Two cuts are stitched together. 2023 and 2024 were taken after annual closure, so their last entries fall about when DS 046 says the year's database is closed (SE 9 of the next year). 2026 is live and right-truncated, so delay statistics for 2026 use onsets up to SE 16 (2026-04-25), which leaves nine or more weeks of follow-up. Its denominator is still provisional: of those 1,453 C+P cases, 217 were probable at the July cut, and the Observatorio export of 2026-11-23 holds 1,310 for the same onset weeks (1,292 confirmed, 18 probable). Read 2026 as "C+P at the 2026-07-01 cut".

Checks (table 0b): `ANO` is the onset epi-year on every row, and `SEMANA_NOT` equals the MINSA (CDC MMWR) week of `FECHA_NOT` on every row. No row is notified before onset. 1,072 rows (0.6%) have an entry date before their notification date.

337 closed C+P rows go further: their entry date comes before onset (313 by at least one epi-week). The gap has a median of 43 days (middle half 16 to 81, longest 300). 335 are in 2023 and 2024, and 216 of 2023's 273 were entered in March to May 2023, the peak. They come from MINSA (221) and EsSalud (116) facilities, and three facilities hold 138 (65 at `200101C101`, 44 at `200401A101`). Every one was entered before it was notified, by a median of 48 days. So the record existed before the dates it now carries: either the onset and notification dates were changed after entry, or an earlier record was reused for a new episode. Only DIRESA Piura can say which (#21). These rows count as entered at k = 0 in the tables below. Any use of `FECHA_ING` should flag them.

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

Onset to notification keeps its median with phase but not its tail (tables 3b, 3e). The median is 3 days in every phase except 2026's inter-season weeks (4 days, 235 cases). Pooled, the p90 is 6 days in rising and inter-season weeks and 8 days at the peak, and the share within 7 days drops from 94% to 89%. Pooling hides 2024: its p90 is 7 days rising, 11 at the peak and 15 falling, and the review found the same with the peak threshold at 45% or 75%. A one-week horizon feels that tail.

These phases are retrospective. The centred smoothing and the season's maximum use weeks after the one being labelled, so they can't serve as an issue-week feature. Only 2023 and 2024 contribute a measured peak, since 2026's delay statistics stop at SE 16.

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

The cut day matters. At k = 0, moving the cut from Tuesday to Wednesday to Thursday gives 47.8%, 54.6% and 59.7% in 2023, and 67.1%, 75.5% and 80.0% in 2026. The Wednesday column counts every entry dated that Wednesday, whatever the hour, and includes no transfer lag from the region to CDC. The real cut day and hour are still unmeasured (#2, #21).

Week-to-week spread is wide (table 4b). In 2023 at k = 1, the middle 80% of onset weeks ran from 57% to 86% entered. The ratio moves with the season and the backlog, so one fixed inflation factor would be wrong.

![Completeness by lag](piura-reporting-delay/completeness-by-lag.png)

### `FECHA_ING` holds up against a real snapshot

The CDC extract frozen at 2023 SE 19 is a record of what the national system held mid-season. Table 5 lines it up against the Piura file:

1. **The extract matches the SE 19 release.** Its onset week 19 count for Piura (2,238) is the "casos en la SE 19" figure in CDC's 2023 SE 19 Sala Situacional PDF. That PDF prints "Corte al 16/05/2023 H:16:00" (a Tuesday), but only on its hospitalisation table, so the case cut isn't confirmed. The Piura file is consistent with that date: 2,238 exceeds the rows of any class it shows entered by 2023-05-15 (1,750) and is first covered on 05-16 (2,485). Week 18 fits the same date (table 5c). This assumes the regional file kept every case with its original dates and district, which the Salitral example below puts in doubt. It does match the Wednesday-cut estimate above: the snapshot held 44% of week 19's closed count, and the Wednesday cut gives 45% for k = 0 at the 2023 peak.
2. **`FECHA_ING` does not move when a record is reclassified.** For onset week 13, the snapshot still had 1,201 probables open, and all of them were later confirmed or discarded. Yet only 210 of that week's 3,317 rows carry a `FECHA_ING` after 2023-05-20 (table 5b). If `FECHA_ING` were a last-modified date, at least 1,201 would. The pattern repeats for weeks 1 to 17. It is not rewritten on every class change. That doesn't make the other dates fixed: the 337 rows entered before onset show that a record's onset and notification dates can end up later than its entry.
3. **Revisions go both ways.** Against the closed file, the snapshot's latest week (19) was 56% low and week 18 was 2% high. Weeks 13 to 16 were 26 to 40% high, and weeks 1 to 12 were 7 to 17% high. The excess is probables that closure later discarded: 65% of the snapshot's Piura cases for 2023 were probable, against under 0.1% in the closed file. The Piura file can't show when each case was discarded, because it keeps only the final class. With one extract and no case histories, these percentages are observations from one outbreak, not a ceiling or a typical rate.
4. **Entry-date reconstruction can also run high.** The review found that in Salitral (Morropón), 2023 onset week 9, the extract has 1 C+P case while the Piura file has 5 eventual C+P cases already entered by 2023-05-13. A later district reassignment, a different coverage or a changed date can each explain it, and each breaks a lower bound for that cell.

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

Both dictionaries describe one NotiWeb field. Whether that field is residence or place of infection can't be settled from these two files. #11 sent the question to the transparency request (#21).

## Decisions

Recorded on #12 on 2026-11-30 and revised on 2026-12-05 after an independent review (GPT-6.2 Astra).

1. **No correction in the pipeline.** Store every weekly Observatorio snapshot's count by onset week as its own version with its `available_at`, and leave nowcasting or dropping the last week to the modeler. Unchanged by the review. Its cost: no weekly snapshots survive for 2023 to 2025, so past issue weeks lack the counts known at the time, except what the weekly Sala Situacional PDFs kept (department totals and each department's top districts). Whether those PDFs feed the panel is for #15 and #16.
2. **A Piura reporting-delay table next to the panel, outside it.** Revised:
   - It is a retrospective description of regional entry delay, not a lower bound on any published count. The 2026 and Salitral examples above both run above what CDC showed.
   - Grain: district × onset week × entry **day**, so any cut day can be rebuilt. An entry-week grain can't reproduce the Wednesday figures.
   - Rows entered before onset carry a flag, and the table's summaries come with and without them.
   - The table carries the file's cut dates and its own `available_at`: the date the file was first public (2026-07-02 for the current file), not its internal entry dates. Past replays may read it only after that date.
   - 2026 is labelled "C+P at the 2026-07-01 cut".
   - It is not enough alone to train a live-count nowcast. That needs the archived snapshots.

   The other options were loading it into the panel as a reconstructed version, or not shipping it.

## For the spec

- A count by onset week takes its `available_at` from the snapshot it was read from, never from the onset week plus a fixed lag.
- As a regional entry estimate, expect the latest onset week to hold about 45 to 75% of its closed count at a Wednesday cut, and the week before it about 60 to 92%. These are season averages: 8 of the 52 onset weeks of 2023 with 20 or more cases fall outside the range at k = 0, and a Tuesday or Thursday cut moves the figures by 4 to 8 points. In 2023, weeks 2 to 6 back ran up to 40% above closed while probables were pending. Replace these with figures from archived snapshots once a season exists.
- EsSalud is the slow channel. Pooled over 2023 to 2025, 79% of its closed C+P were entered within 8 weeks of the onset week, against 97% for MINSA facilities (table 4d).
- The Piura file can't replace the Observatorio as a live source. It has had two cuts, a year apart. It is a validation and delay-modeling source.

## For the gap register

- No source records a case's class over time. Discard timing, the cause of the upward revisions, can only be seen through snapshots. The archiver captures them from 2026-11 on. A CDC Perú or DIRESA request for NotiWeb's audit dates would fill the past.
- `FECHA_ING` is the regional entry date. The lag from it to the national database, and to the Observatorio, is unmeasured. The 2023 SE 19 extract fits a Tuesday cut three days after the week ends, and the SE 19 PDF prints that cut for its hospitalisation table only. Checking the Observatorio's "Semana de corte" several times a day for a few weeks would time the live cut (#2). Snapshots set against a later Piura cut would measure the lag.
- What writes `FECHA_ING`, and why 337 cases carry an entry date before onset, needs DIRESA Piura (#21).
- Tumbes and Lambayeque publish no case-level file, so their delays can only come from archived snapshots.
