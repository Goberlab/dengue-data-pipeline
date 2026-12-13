# Archiver

CDC Perú replaces its dengue dashboards in place, and the national case file on datosabiertos is overwritten about once a year. Nobody else keeps the old copies, so each day not captured is lost. The archiver keeps a dated **snapshot** of each source, so later work can replay what was known on each date (see `available_at` in `GLOSSARY.md`).

It runs once a day on GitHub Actions in the private [Goberlab/dengue-data-archive](https://github.com/Goberlab/dengue-data-archive) repo (its `.github/workflows/archive.yml`, 23:17 UTC = 18:17 Lima), one job per source. That workflow checks out this repo's `main` and runs `archiver/archive.py`. It can also be started by hand from that repo's Actions tab, for one source, a subset of departments, or another ref of this repo. Scheduled runs often start hours late (four hours or more on some days in November and December 2026), so a run's timestamp is when it ran, not when it was scheduled.

A second workflow in that repo, `.github/workflows/cut-log.yml`, requests a read of the Observatorio's cut week every two hours. Actual gaps can be much longer. See [Cut log](#cut-log).

## Sources

| Source | What is saved | When a snapshot is taken | Checks that fail the run |
|---|---|---|---|
| `sala-diaria`: [Sala situacional diaria de dengue](https://app7.dge.gob.pe/maps2/sala_diaria_dengue.html) | The raw HTML (gzipped) and its four embedded workbooks (department indicators, district indicators, district cases by clinical form, death records) | When the page's ETag or Last-Modified changes. One conditional request a day. | Truncated or short body, no closing `</html>`, fewer than 30 widget payloads, no "Fecha de corte", the four workbooks missing or not valid xlsx |
| `observatorio`: [Observatorio de Clima y Salud](https://app7.dge.gob.pe/maps2/shiny_observatorio_web/) | The "Descargar base" workbook per department and case class (confirmed, probable), 2018 to the current year: district × epi-week cases plus the app's weekly climate columns | When the cut epi-year, cut epi-week or cut date changes, or 7 days after the last national capture | Inputs that will not hold, non-xlsx response, missing `Distrito` sheet, bad UBIGEO, wrong department or case class in rows, districts with unequal week counts, years not matching the request |
| `datosabiertos`: [Vigilancia epidemiológica de dengue](https://www.datosabiertos.gob.pe/dataset/vigilancia-epidemiol%C3%B3gica-de-dengue) | The `package_show` metadata JSON, and each listed CSV (gzipped) | Metadata when its hash changes. A CSV when its Content-Length or Last-Modified changes and its hash differs. | API not `success`, truncated CSV, header without `ubigeo`, `ano` and `semana`, fewer than 100,000 lines |
| `sala-pdf`: Sala situacional dengue PDF (`dge.gob.pe/portal/docs/vigilancia/sala/<year>/SE<nn>/dengue.pdf`) | Each weekly PDF. Its meta.json also records what the PDF says about itself: CreationDate, ModDate, the epi-week it reports ("Corte Hasta la SE nn") and any printed cut ("Corte al dd/mm/yyyy H:hh:mm") | Weeks in the last six not yet held, or whose Last-Modified moved. `--years` walks whole years instead (see [Sala PDF backfill](#sala-pdf-backfill)) | Not a PDF, truncated, a week that redirects anywhere but the portal home |

A run that finds nothing new uploads nothing and only updates its bookkeeping. A failed check exits non-zero, which turns the Actions run red and emails whoever last edited the schedule.

### Source quirks worth knowing

- **datosabiertos** answers HTTP 418 to any User-Agent that isn't a plain browser string, including one that names this project. CDC Perú's servers accept a named client, so they get one.
- **Sala diaria** started redirecting to a [Shiny app](https://app7.dge.gob.pe/maps2/shiny_sala_diaria_web/?enf=dengue) on 13 December 2026. The old URL now serves 319 bytes of HTML with a JavaScript redirect. The new page has download buttons and no embedded workbooks. The static capture fails its size check, and the cut log's Sala diaria headers now describe the redirect.
- **Sala PDF**: a week that isn't on the server answers 302 to `https://www.dge.gob.pe/portalnuevo/`, a 200 HTML page, not 404. The archiver doesn't follow redirects, so a missing week can't pass for a found one. A redirect anywhere else fails the run, since it could mean the PDFs moved. The server's Last-Modified is 2025-04-29 for 258 of the 2020 to 2025 PDFs (a bulk re-upload) and 2026-01-15 for three late-2025 ones, so it is not their publication date. The 2025 SE52 path serves the SE49 PDF.
- **Observatorio** is an R Shiny app. Its export exists only inside a live session, so the job drives headless Chromium: it sets the inputs, presses "Click para mostrar / Procesar", then fetches the download URL. The year slider defaults to the last two years and limits the export, so the job widens it to the slider's full range. Epi-weeks after the cut are padded with `Casos = 0` and an empty `Tipo caso`. Those zeros are not data. The `Pais` (national) export double-counts Lima Metropolitana and is not captured.

## Cut log

The Observatorio replaces its export when CDC cuts a new week, and the [reporting-delay prototype](https://github.com/Goberlab/dengue-data-pipeline/issues/12) showed that completeness at the latest onset week moves 4 to 8 points with the cut day. The daily run can only tell which day it first saw a new cut. The cut log bounds the change between two successful reads.

The Observatorio's HTML, as served before any Shiny session starts, already states the cut: "Semana de corte 47", "Fecha de corte: 28-11-2026 (SE47)" and "Actualización: 02-12-2026" (plus the dates of the climate indices and sea surface temperature). So `cut-log` is one plain GET of a 270 KB page, with no browser and no export, plus a HEAD of Sala diaria for its Last-Modified as a cheaper proxy to compare against, and HEADs for the newest Sala PDF. The PDF's first appearance tests whether its Last-Modified is the upload time or a file time the upload kept: in 2026, Last-Modified equals the PDF's own CreationDate to the second for all 34 PDFs, which fits either. Each run appends one row to `cut-log.csv` in the `cut-log` release. Use the recorded read times to bound a cut. From 7 to 13 December 2026 the two-hour schedule produced only 11 scheduled reads, with gaps as long as 17 hours. A failed Sala probe leaves its fields blank and logs a warning so it cannot block the Observatorio capture.

```sh
python3 archiver/archive.py cut-log                          # append to data/archive-staging/cut-log.csv
python3 archiver/archive.py cut-log --publish OWNER/REPO     # append to the cut-log release
gh release download cut-log -R Goberlab/dengue-data-archive -p cut-log.csv
```

It needs only the standard library, so the workflow runs it with the runner's `python3`, about 20 seconds a run.

### Capture requests and alerts

GitHub's schedule is best effort. Two hours is the requested interval between reads. There is no deadline for capture after publication. The daily archive still checks for a new cut and takes a national snapshot every seven days even if the cut stays the same.

After saving the CSV, `cut-log` compares the live `fecha_corte` with the last successful national capture in `archive-state/state-observatorio.json`. It requests a capture when the date advances, even within the same epi-week, or when there is no dated national capture yet. A subset capture, a failed export or a dispatch alone cannot clear the request. A change to `Actualización` alone does not request a capture. Conflicting page labels stay in the CSV and fail the read without a dispatch.

The [cut-log workflow](https://github.com/Goberlab/dengue-data-archive/blob/main/.github/workflows/cut-log.yml) dispatches `archive.yml` with `source=observatorio` and the same pipeline ref when `capture_due=true`. Each request starts a one-hour cooldown in `archive-state/state-cut-log.json`. The next eligible read requests the capture again if the national state still trails the page. The archive workflow serializes Observatorio jobs. To retry sooner, run the Observatorio job by hand.

After uploading the CSV and writing the dispatch decision, the command fails the run on either of these conditions. A red run can still dispatch a capture.

- More than 24 hours have elapsed since the first valid logged read ahead of the last national cut. A later advance does not reset the clock. Without a dated national capture, the clock starts at the first valid read of the current cut.
- The Lima calendar date is more than 10 days past the page's `Actualización`, even if the archive holds that cut. See the outage threshold in [ADR-0002](../docs/adr/0002-case-series-sources.md).

The error lists every condition that fired and its dates. GitHub can only send a failure notification when a run executes.

### Capture retries

The initial Shiny connection and each workbook get up to three attempts, with waits of 5 and 10 seconds. A connection reset, Playwright timeout or Shiny idle timeout retries the affected operation. A stale selection such as a `Pais` sheet retries that workbook. Other validation failures stop the capture immediately. The Shiny waits and retries share a 45-minute budget for a national capture and 20 minutes for the monthly pilot TOTAL check. The jobs allow 60 and 30 minutes respectively, including setup and publication.

### Snapshot times and the cut week

`fetched_at_utc` records when capture started. Use the top-level `completed_at_utc` for Observatorio `available_at`. The archiver stamps completion after validating the last workbook and confirming that the three cut labels still match a fresh GET. If a label changes, the command exits with an error before writing the metadata, advancing state or uploading assets. Rerun the command to capture the new cut in full.

The snapshot summary and national state carry `cut_epi_year`, `cut_epi_week`, `fecha_corte` and `actualizacion` (also exposed as `published_on`). Both dates use ISO format. For example, a cut date of 2 January 2027 belongs to **2026 SE 52**. A legacy state file with only `semana_corte` prompts a fresh capture. A subset capture keeps its cut under `last_subset` and preserves the national heartbeat. For older snapshots, use the verified last-asset upload time as specified in [ADR-0002](../docs/adr/0002-case-series-sources.md).

### Monthly pilot TOTAL check

Run `uv run archiver/archive.py observatorio-total-check` monthly in a checkout with the same Chromium installation as the regular archiver. It stages nine fresh workbooks under `data/archive-staging/observatorio-total-check/`. The command requests the cut epi-year and compares each published surveillance district and onset week through the cut across the three pilot departments. It checks identical keys, one row per cell, complete epi-week coverage and all 116 pilot districts. The JSON result includes counts by department. A mismatch exits nonzero and leaves the exact cell residuals in the staging directory. The check has its own state file. Use `--departments all` to check the 25 canonical departments.

The [monthly workflow](https://github.com/Goberlab/dengue-data-archive/blob/main/.github/workflows/observatorio-total-check.yml) requests the pilot check at 16:17 UTC on the first day of each month. It retains the JSON summary and any residuals in the private run. The workbooks stay in temporary staging. A residual requires investigation and a routine TOTAL download for each department before production ingest.

### Compare the six sentinel districts

Pass the completed national or pilot snapshot metadata to the checker while Metaxénicas still shows that cut. It verifies each chart's full department, province and district label, reads both case classes, and writes the counts for every onset week. The command exits zero on an exact match and one on a count difference. Use both publication dates when reviewing a difference. The December 2026 results are in the [Gate 3 report](../docs/prototypes/observatorio-gate3.md).

```sh
uv run archiver/check_sentinels.py path/to/observatorio_meta.json /tmp/sentinel-comparison.json
```

## Sala PDF backfill

`sala-pdf --years 2020-2026` walks every epi-week of those years, fetches each PDF not already held (four at a time; the server gives about 175 KB/s per download), and adds `sala-pdf_<timestamp>_backfill_manifest.csv` to the snapshot: one row per week, held or missing, with the PDF's own dates, the week it reports, and its `available_at`.

The server's Last-Modified can't date most of these files (see the quirks above), so `available_at` comes from the PDF:

- **Trusted Last-Modified** (`available_at_imputed = False`): no other PDF in the run shares its day and it is not before the PDF's CreationDate. Then it is the publication time.
- **Imputed** (`available_at_imputed = True`): CreationDate (or ModDate when there is none) plus the largest upload lag seen among the trusted PDFs, never before the reported week closes or any printed cut. The largest lag, not a typical one, because an early `available_at` leaks a value nobody had yet.

The calibration (which weeks were trusted, and their lags) is in the snapshot's meta.json under `summary.available_at_calibration`.

## Where snapshots live

Snapshots are GitHub release assets of the private [Goberlab/dengue-data-archive](https://github.com/Goberlab/dengue-data-archive) repo, outside every branch's git history. It is private because the dashboard snapshots include MINSA's individual death records and most sources carry no explicit license (only the datosabiertos file is ODC-BY). It can be made public later; a public upload can't be taken back.

- One release per source per month, tagged `<source>-YYYY-MM` (UTC month of the fetch).
- Each snapshot is a set of assets sharing one timestamp, `<source>_<YYYYMMDDTHHMMSSZ>_<file>`, plus `<source>_<timestamp>_meta.json`. The metadata file records fetch time in UTC and Lima time, the URL, HTTP validators, byte counts and SHA-256 of the uncompressed payload, what the checks saw (cut date or week, districts, rows), and the archiver commit and run. The private workflow sets `ARCHIVER_COMMIT` to the checked-out pipeline commit. Older runs recorded the archive workflow commit instead.
- The `archive-state` release holds one `state-<source>.json` per source: the last fingerprint seen. It's bookkeeping, not data.
- The `cut-log` release holds `cut-log.csv`, rewritten by each cut-log run.

List and fetch:

```sh
R=Goberlab/dengue-data-archive
gh release list -R $R
gh release view observatorio-2026-11 -R $R --json assets --jq '.assets[].name'
gh release download observatorio-2026-11 -R $R -p '*20261123T161922Z*' -D snapshots/
```

## Running it by hand

```sh
uv run archiver/archive.py sala-diaria                     # stage only, into data/archive-staging/
uv run archiver/archive.py observatorio --departments PIURA,TUMBES --force
uv run archiver/archive.py datosabiertos --publish OWNER/REPO   # stage and upload
```

The first Observatorio run needs `uvx playwright@1.64.1 install chromium-headless-shell`. Staging-only runs keep their state in `data/archive-staging/<source>/state-<source>.json`, separate from the published state.

## If GitHub's runners get blocked

On 2026-11-23, runners (US Azure IPs) reached all four sources, provided datosabiertos got a plain browser User-Agent. If that changes, run the same commands with `--publish` from a machine on a Peruvian IP, for example a macOS launchd job that runs `uv run archiver/archive.py <source> --publish <repo>` daily, with `gh` logged in.

## Known risks

- The schedule spends the archive repo's private Actions minutes (the free organization plan includes 2,000 a month). Expect roughly 200 a month for the daily snapshots (four short jobs a day plus a weekly Observatorio capture of about 15 minutes) and 360 for the cut log (twelve runs a day, each billed as one minute).
- CDC Perú can change page layouts without notice. The checks are there to make that a red run instead of a silent gap.
