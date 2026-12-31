# Daily live surveillance ingest

The panel still needs a district × epi-week matrix keyed by UBIGEO. On 28 December 2026 the three CDC sources stood at different cuts:

| Source | Address | Cut seen on 28 December 2026 |
|---|---|---|
| Sala Situacional Diaria | [Shiny app](https://app7.dge.gob.pe/maps2/shiny_sala_diaria_web/?enf=dengue). The old `sala_diaria_dengue.html` URL only redirects there. | Daily cut 28-12-2026, 08:00 Lima. Weekly matrix through SE 52, with SE 52 still partial. |
| Metaxénicas | [Shiny app](https://app7.dge.gob.pe/maps2/shiny_metaxenicas_web/) | Fecha de corte 19-12-2026 (SE 50), actualización 23-12-2026. |
| Observatorio | [Shiny app](https://app7.dge.gob.pe/maps2/shiny_observatorio_web/) | Fecha de corte 12-12-2026 (SE 49), actualización 16-12-2026. |

## Spike findings

The Sala Diaria session is automatable with the same identified client and low-frequency Shiny download path already used by the archiver. It is **not** a reliable district × epi-week source for the panel:

- National and department Excel files carry district **names**, never UBIGEO.
- The national weekly matrix lists departments that have cases. On the survey cut it omitted Moquegua and Tacna.
- A department weekly matrix lists only districts that appear in that view. Piura returned 55 district names against 65 districts in the Observatorio roster. Huancavelica returned only CUENCA and SAN ISIDRO, and only SE 33 and SE 50.
- Lima omitted SE 1. Weeks that the matrix drops cannot be filled with zero.
- Confirmed and probable counts are available on the national directorate table, not on the district-week matrix.
- Selecting Moquegua or Tacna and downloading the weekly matrix returned HTTP 500.

Metaxénicas is the weekly CDC backup named on the Sala Diaria page. Its exact address is `https://app7.dge.gob.pe/maps2/shiny_metaxenicas_web/`. After selecting a department and pressing the run control, the tables report confirmed and probable totals and province rows. They still have no UBIGEO. District confirmed/probable series exist only as one named-district chart per query. A national district capture would mean about 1,891 chart queries and is not a stable daily job.

Observatorio remains the only source that publishes a complete UBIGEO × onset-week matrix, including explicit zeros.

Because Sala Diaria cannot pass the panel quality gate, **Observatorio stays the published district source**. The daily job still archives Sala Diaria, tries it first, then Metaxénicas, then Observatorio, and records why each earlier source was rejected. This keeps [ADR-0002](adr/0002-case-series-sources.md): Sala Diaria stays outside the district panel until a capture carries UBIGEO, complete coverage and a stated date basis.

## Huancavelica and Moquegua

These two departments were empty in the published panel. The sources do not show a UBIGEO parse failure.

- Observatorio SE 49 lists 102 Huancavelica districts and 21 Moquegua districts. Every 2026 cell through SE 49 is `Casos = 0`.
- Sala Diaria on 28 December reports 2 Huancavelica cases (CUENCA, SAN ISIDRO) and omits Moquegua.
- Metaxénicas SE 50 reports 3 Huancavelica cases (2 confirmed, 1 probable) and 0 Moquegua cases, with province rows of zero.

The empty panel series came from the live export rule that wrote a covered zero as `cases_status = held` and `cases_total = null`. A covered Observatorio zero is now published as a recorded zero. A missing cell stays null.

## Observatorio download on 29 December 2026

A live Playwright session still opens the Observatorio and the official `Descargar base` control still returns an `.xlsx`. If the job downloads before Shiny finishes loading province options for the chosen department, the workbook contains only the national `Pais` sheet. From late December 2026 the full export adds `Departamento` and `Provincia` sheets beside `Distrito`, and the `Distrito` sheet carries extra climate columns. The capture waits for inputs to hold (including province options, except `LIMA METROPOLITANA`), then reads the `Distrito` matrix with UBIGEO. A national `Pais` export still fails as `formato cambiado` and never feeds district cells.

## Source check on 30 December 2026

The panel page read on the deployed worker only fetched Shiny HTML. Sala returned HTTP 200 and 63,251 bytes, with `#tab-kpi_row` empty, so the daily report held quality. A Playwright session on the same morning still showed Sala cut 29-12-2026 08:00. After the session rendered, `Casos totales` was 211,492, and `tbl_dep.xlsx` listed all 25 departments summing to that total. That workbook path is the daily advance. The HTML shell is not.

Metaxénicas still printed Fecha de corte 19-12-2026 (SE 50). It has no UBIGEO matrix. Observatorio still printed Fecha de corte 12-12-2026 (SE 49), actualización 16-12-2026. The official download URL returned HTTP 404. Neither weekly source can replace the archived Observatorio SE 49 matrix until a capture passes the existing district quality gate. The panel keeps that archived cut and marks it stale. It does not fill missing districts with zero.

## Historical cuts for a nowcast

The live Sala Diaria app has no date control. On 30 December 2026 its HTML contained no date input, no year selector and no history view. A plain GET still printed only the current cut, 29-12-2026 08:00. It cannot replay an earlier daily cut.

Public weekly Sala PDFs do exist. On 30 December 2026 these URLs returned `application/pdf`:

- `https://www.dge.gob.pe/portal/docs/vigilancia/sala/2024/SE01/dengue.pdf` (11,252,636 bytes)
- `https://www.dge.gob.pe/portal/docs/vigilancia/sala/2025/SE52/dengue.pdf` (17,558,841 bytes)
- `https://www.dge.gob.pe/portal/docs/vigilancia/sala/2026/SE49/dengue.pdf` (18,553,764 bytes)

`https://www.dge.gob.pe/portal/docs/vigilancia/sala/2026/SE52/dengue.pdf` returned HTML, not a PDF. The CDC salas page also links year-end national PDFs for SE 46-2026, SE 53-2025 and SE 52-2024. Those weekly PDFs can calibrate a nowcast at national or department grain. They are not a daily district series, and this change does not load them.

## Daily run

The panel worker does not start Chromium. The capture service runs `worker.capture --schedule` and captures at 08:30 and 13:00 America/Lima. On its own daily slot the panel may still read the Sala Diaria page for the cut. The first HTML carries `Corte diario` and leaves `#tab-kpi_row` empty. After the Shiny session renders, that block shows `Casos totales`. Department tables stay empty until the Indicadores tab is opened, so the page read is not a daily advance. It is stored as an attempt and never replaces a `quality_ok: true` capture of the same `fecha_corte`. If the page is empty or the cut selector is missing, the event records HTTP status, byte count and the selector that failed. If the capture service exits, the panel process stays up. The capture image installs the `dengue_panel` package the same way as the worker image, then runs as user `10001`. CI builds that image and runs `python -m worker.capture --help` with the network disabled.

```sh
docker compose run --rm capture
uv run --locked --extra worker python -m worker.capture --archive data/daily-archive
uv run --locked --extra worker python -m worker.daily --live --archive data/daily-archive
uv run --locked --extra worker python -m worker.daily \
  --from-fixtures tests/fixtures/daily \
  --archive data/daily-archive
```

The Sala browser capture waits until the KPI block renders and the printed cut label is stable, so a first HTML shell carrying yesterday's date cannot be stored as a full daily advance.

The capture container stays up and runs those two Lima slots itself. Production already has Dokploy schedules at 08:30 and 13:00. Disable those schedules before starting `--schedule`, or the two launchers will compete. Each run takes the panel volume lock and waits up to 40 minutes, because `panel` can hold that lock through a long refresh. If the lock is still busy, the worker logs `capture-alert` with `reason=lock-busy` and leaves the slot pending. The schedule marker `capture-schedule.json` is written after a capture that took the lock, including a capture that then failed and already logged `capture-alert`. A lock timeout leaves the slot pending, so the blocked capture is retried instead of being dropped. A one-shot run is still `docker compose run --rm capture worker.capture --archive /data/panel/daily-archive`. Each run logs `capture-success`, `capture-partial` or `capture-failed`. The run status follows Sala Diaria. If Sala is ok and Observatorio fails, including `formato cambiado`, the run is `partial` and exits 0. The browser capture applies `evaluate` before it archives Sala Diaria, including the seven-day national-zero rule. A Sala capture that fails that gate is stored with `quality_ok: false` and is not published. A failed Sala run, including a quality hold, retries at most three times, then exits non-zero. After those attempts the worker logs `capture-alert` with `reason=capture-failed`. Two consecutive Sala failures also raise `capture-sala-alert`. A `partial` run does not count toward that alert. If the latest quality Sala cut is more than one Lima day behind, or more than the weekend gap on Monday, the worker logs `capture-alert` with `reason=sala-cut-stale`.

Sala district names are matched to the pinned INEI roster. Names that the roster writes with footnote markers, or that Sala spells differently, resolve through the hand-reviewed alias table `worker/sala_aliases.csv` (version `2026-12-28`). An ambiguous name stays unmatched.

If a department download fails, including HTTP 500 for Moquegua or Tacna, that department is stored as `sin_reporte_dia` with `NULL` values. The national total can still square without it. That square does not turn the missing department into zero. The capture manifest lists `sin_reporte_dia` and `keep_last_confirmed` so the page keeps the last confirmed datum. A published `0` requires an explicit Sala zero.

A production capture writes raw workbooks under `raw-<stamp>/` and parsed `meta.json` files. A stamp directory is never overwritten. Sala Diaria is stored as the daily advance layer. Its quality check covers the cut, a national total above zero, and every department either reported or marked `sin_reporte_dia`. The Sala cumulative count restarts on the first Sunday of each epidemiological year, including 3 January 2027. An explicit national total of 0 is accepted only during the first seven days of that epi year, and only when every department is reported or marked `sin_reporte_dia`. After those seven days a zero national total fails quality again. A missing department stays missing. It does not require district-week cells, because Sala does not feed the model. Observatorio remains the district source for the panel when a `Distrito` export passes quality. The cut age uses the source `Actualización` date. `available_at` is that source date. `captured_at` is when the worker saved the capture. A daily Observatorio record may omit `digest`; the export then hashes the capture identity and does not invent a digest when both the digest and the identity are missing.

Point the panel worker at that archive with `DENGUE_DAILY_CAPTURES` (Compose defaults to `/data/panel/daily-archive`). After a daily run the panel publishes a new pin only when the live datum changed. A capture that fails quality is stored and skipped. Publication uses the next source that passes. If all three sources fail, the worker logs `daily-sources-failed` and keeps the previous pin. The process stays up and retries with backoff.

Optional `forecast_inputs` columns, ignored by older readers:

- `cases_source`: `sala_diaria`, `metaxenicas` or `observatorio`
- `cases_source_label`: for example `Observatorio, corte SE 49`
- `cases_cut_at`, `cases_cut_epi_year`, `cases_cut_epi_week`
- `cases_confirmed`, `cases_probable` when the source carries the class split
- `climate_late_capture`: true when a live reanalysis fill was captured at or after the issue cutoff. The issued week can carry this flag. The stamp stays the real capture time. Older readers can ignore the column.

The dashboard can render `Actualizado al` from `cases_cut_at` and `Fuente` from `cases_source_label`.
