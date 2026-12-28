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

## Daily run

The panel worker schedules the job itself. Dokploy does not need a separate cron. The clock is `America/Lima` through `zoneinfo`, not the container UTC clock. Default slot: 09:00 Lima (`DENGUE_DAILY_AT`).

```sh
uv run --locked --extra worker python -m worker.daily --live --archive data/daily-archive
uv run --locked --extra worker python -m worker.daily \
  --from-fixtures tests/fixtures/daily \
  --archive data/daily-archive
```

A production capture reads each public Shiny page, records the printed cut, and writes `sala-diaria-YYYY-MM-DD/<stamp>/meta.json`, `metaxenicas-YYYY-MM-DD/<stamp>/meta.json` and `observatorio-YYYY-MM-DD/<stamp>/meta.json`. A stamp directory is never overwritten. Later revisions of the same cut get a new stamp. Each meta records source, cut and digest. District matrices still come from a quality-passing UBIGEO export; until then Observatorio archive captures remain the published district source.

Point the panel worker at that archive with `DENGUE_DAILY_CAPTURES` (Compose defaults to `/data/panel/daily-archive`). After a daily run the panel publishes a new pin only when the live datum changed. A capture that fails quality is stored and skipped. Publication uses the next source that passes. If all three sources fail, the worker logs `daily-sources-failed` and keeps the previous pin. The process stays up and retries with backoff.

Optional `forecast_inputs` columns, ignored by older readers:

- `cases_source`: `sala_diaria`, `metaxenicas` or `observatorio`
- `cases_source_label`: for example `Observatorio, corte SE 49`
- `cases_cut_at`, `cases_cut_epi_year`, `cases_cut_epi_week`
- `cases_confirmed`, `cases_probable` when the source carries the class split

The dashboard can render `Actualizado al` from `cases_cut_at` and `Fuente` from `cases_source_label`.
