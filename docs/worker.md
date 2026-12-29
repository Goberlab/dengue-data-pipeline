# Running the national live feed

The modeler needs only [the client instructions](../README.md#read-the-panel). This page is for operators of the private worker.

## What runs

| Service | Work | Storage and credentials |
|---|---|---|
| [GitHub Actions archiver](../archiver/README.md) | Preserve surveillance snapshots and detect changed cuts. Check for a missing capture or an update more than ten days old. | The private source archive. Keep access separate from model access. |
| `worker` | Submit one ERA5-Land request at a time. National Peru months land in `weather/national`; the pilot queue remains for the training checkpoint. Check returned hours, variables, grid and file checksum. Resume from the saved request ID. Check hourly for work once caught up. | Named volume `weather`. Only `DENGUE_CDS_KEY`. |
| `chirps` | Twice daily, capture preliminary and final CHIRPS v3 satellite rainfall separately, starting with November 2026. Preserve each revision and its retrieval time. | Named volume `chirps`. Public reads only. |
| `panel` | Check hourly for the latest verified release and eligible national source observations. Publish corrected exports, then read the published pin back. Retry held runs after 15 minutes. | Named volume `panel`, read-only access to `weather` and `chirps`, and two distinct GitHub credentials. Optional `DENGUE_SHADOW_MODE=1`. |

The services run as an unprivileged user with no published ports. They run continuously under Docker. Do not add a second schedule or launch downloads on the workstation while the server owns the shared Copernicus queue. CHIRPS capture preserves observations for later analysis. The first training window uses ERA5-Land temperature, humidity and precipitation.

## Deploy

Use the existing private Dokploy project. [Compose](../compose.yaml) defines the services. Build from a reviewed, immutable Git commit. For a Dokploy raw Compose deployment, replace each local build context with the public repository URL followed by `#` and the full commit SHA. An operator may pin the weather service separately while updating the panel. Enable Compose environment interpolation. Keep values in the private project environment. Never put a secret into the Compose definition, image, client or release.

- `DENGUE_CDS_KEY` is the Copernicus credential for the single submitter.
- `DENGUE_PANEL_TOKEN` needs **Contents read and write** only on `Goberlab/dengue-panel`. It reads verified checkpoints and publishes private release assets. Consumer tokens need read only.
- `DENGUE_ARCHIVE_TOKEN` needs **Contents read** only on `Goberlab/dengue-data-archive`. If the key is absent or repository access is denied, the worker stays at the last published issue week. It can still prepare historical training data and deliver a reviewed correction without changing open-year values.
- `DENGUE_SHADOW_MODE=1` keeps `forecast_ready` false. Leave it unset for national live releases.
- `DENGUE_DAILY_CAPTURES` defaults to `/data/panel/daily-archive`.
- `DENGUE_DAILY_AT` defaults to `09:00` in `America/Lima`.

Redeploy the Compose stack after a reviewed pipeline commit. Keep the existing Compose project name and the `weather`, `panel` and `chirps` volumes. Do not recreate those volumes. Confirm `DENGUE_PANEL_TOKEN`, `DENGUE_ARCHIVE_TOKEN` and, if operators need a hold, `DENGUE_SHADOW_MODE`. After the new container starts, look for `national-reference-ready` or `national-reference-current`, then `live-checked` and `published` in the panel logs, then run `dengue sync --require forecast` from a consumer machine.

Measured peaks on 28 December 2026 after the blocked float32 rebuild: GHS-POP mosaic construction peaked at 217 MB RSS; `worker.weights` peaked at 846 MB RSS. Scratch files stay on the `panel` volume: RAR 12 MB, GeoPackage 29 MB, float32 mosaic 34 MB, weights under 1 MB. The weather service stays at 2 GB. The panel service is 4 GB. A silent restart during the first mosaic write left a truncated cache file; later retries then failed in a few seconds with `RasterioIOError`. The worker now discards that leftover and rebuilds it.

Check the repository owner and the exact repository selection when creating each fine-grained GitHub token. An organization owner can [approve pending token requests](https://docs.github.com/en/organizations/managing-programmatic-access-to-your-organization/managing-requests-for-personal-access-tokens-in-your-organization). If a key returns 404, first check permissions with a read of the private release list. Recreate only the affected service after rotating its secrets.

Retain the same Compose project name and volume names. Do not use fresh volumes on redeploy. Back up the named volumes to a separately managed private destination, then restore to an isolated directory and verify control hashes before relying on the backup. The source archive and release history serve different purposes. The live weather volume contains captures that may have no other copy.

## Identify a working update

Look for `DENGUE_EVENT` lines in the service logs.

- `weather-submitted` should precede `weather-completed` for one request. The next request starts after completion. A file counts only after its companion JSON contains the SHA-256 and actual availability time.
- `chirps-captured` names the stage and observation date. Each stage has separate content-addressed files. A later final version cannot overwrite the preliminary file.
- `remote-read` means the worker received and reopened a release offline. `training-backfill` gives the pilot weather coverage. `archive-access-pending` means the worker cannot advance surveillance. `publication-held` means inspect the source, credentials and validation before retrying.
- `published` names a pin the server has read back. From a different machine run `uv run --locked dengue sync` with an empty cache. Match that pin, run again, confirm `files_copied` is zero and reopen the first pin with `--offline`. Check the `ready_for` list separately.

The clock is the MINSA calendar. The forecast cutoff is Sunday at 00:00 Lima after the issue week. Late inputs are excluded at that cutoff, including values arriving exactly at the boundary. Updates to a prior onset week get a new pin. A repeated matrix with an unchanged cut retains its original availability time.

## Training and live acceptance

The [coverage decision](../worker/closed-coverage.json) permits recorded zeros only inside the checked 2022–2025 pilot coverage for closed total counts. The job verifies the exact source, scope, date and checksum. The national 2025 one-case discrepancy is documented. Class splits and live counts are outside this clearance. Open-year inputs without reviewed zero evidence stay null. Closed 2023–2025 counts outside the pilot are written only when the pinned line list has a positive count; absent rows stay null.

The worker uses a pinned aggregate checkpoint for reproducible history. The checkpoint contains validated district aggregates, projection editions, method weights, two previously captured months of district-level hourly weather and the Piura delay companion for the 116 pilot districts. National live releases keep that checkpoint unchanged for closed-retrospective training. Live population comes from the pinned INEI 2018–2026 workbook ([sources](national-sources.md)). Live weather uses cached national GHS-POP weights and the national ERA5-Land queue when those files are present; otherwise the pilot weather path remains. A national release can publish once population covers at least 99% of the roster. Missing climate weeks stay null until ERA5-Land arrives. Recent null weeks are filled from Open-Meteo archive, then NASA POWER, and marked `reanalisis`. Open-Meteo requests several district coordinates in one call, pauses to stay under the free location budget, and retries HTTP 429 with exponential backoff that honours `Retry-After` as seconds or an HTTP date, capped at 120 seconds. If a 429 exhausts those retries, the rest of that run skips Open-Meteo and fills from NASA POWER, logging `climate-fill-open-meteo-circuit`. Daily values are cached per district and date under `/data/panel/climate-fill`; a later export requests only missing dates. The fill log reports how many district-weeks came from Open-Meteo and how many from NASA POWER. A filled week keeps that capture time as `era5_resolved_available_at`. On the live issue, a capture at or after the cutoff may still fill a week whose dates precede the issued week; that row sets `climate_late_capture = true` and keeps the real stamp. A late capture of the issued week itself stays out. Training and closed-retrospective artifacts keep the strict cutoff rule. When the ERA5-Land week arrives it replaces that fill. CHIRPS preliminary totals are published for weeks the final product does not yet cover. CHIRPS district totals are written to `ptot_chirps` when seven UTC days are archived. A district created after a reference year, or missing from the IDE polygon file, stays null. Missing historical cells stay null. [Reference preparation](../worker/reference.py) and [checkpoint preparation](../worker/checkpoint.py) document the build. The checkpoint digest is pinned in code. Replacing any file requires a new review and pin.

On startup the panel worker checks `/data/panel/national`. If the directory is missing or a pinned hash differs, it downloads the INEI workbook and `Distrito.rar`, extracts the GeoPackage with `unar` or `bsdtar`, rebuilds population and weights, and installs `national/` atomically. GHS-POP is opened with `/vsicurl/` and written as a float32 Peru mosaic in row blocks. Each cache file is written to `.part` and renamed with `os.replace`. A mosaic is reused only when its SHA-256, size and a rasterio open all succeed. A truncated leftover is deleted and rebuilt. Orphan `.part` files are removed at startup. A failed rebuild logs `national-reference-failed` with the exception message, GDAL text and traceback, then retries on the next loop. Operators can still rebuild by hand:

```sh
uv run --locked --extra worker python -m worker.population --download
uv run --locked --extra worker python -m worker.weights
```

Training covers all 157 issue weeks in 2023–2025. Each issue includes 21 observation weeks, allowing a 20-week weather history. Prefer weather lags 2–21 because the live capture of lag 1 can miss the cutoff. The first complete window starts in August 2022. The final issue uses weather through 2025 SE 52. Weather for 2025 SE 53 requires January 2026 hours and continues in the queue without blocking that fit. Only complete seven-day Lima weeks are eligible. The publisher holds training while a required district-week is missing.

Training requires an explicit `closed_retrospective` request with a 0.2.0 or newer client. The closed case snapshot is dated 22 October 2026. Inputs are limited by the example week minus one epi-week. The fit week is 2026 SE 2, which admits the final 2025 labels. The historical weather proxy assumes six days after the observation week's exclusive cutoff. It never changes the stored capture date. The helper's [replay decision](adr/0003-revisions-availability-and-replay.md) and the receipt distinguish this mode from strict reads. These examples cannot establish live forecast skill.

A release can authorize training while withholding forecasts. By default the worker now publishes `forecast_ready: true` national live inputs, including `forecast_weeks` for the latest archived Observatorio cut and the latest complete ERA5-Land week. Training remains the 116-district `closed_retrospective` grid. Set `DENGUE_SHADOW_MODE=1` to keep publishing inspection-only or training-only releases.

The worker reads archived Observatorio captures, unless `DENGUE_DAILY_CAPTURES` points at a daily archive. It then tries Sala Diaria, then Metaxénicas, then Observatorio, and publishes only a capture that passes the district quality gate. It does not invent a newer `available_at`. A covered live zero is written as `cases_total = 0` with status `recorded`. See [daily ingest](daily-ingest.md). Each department export must carry the official `semana_corte`. `last_week_with_tipo` is the last week whose `Tipo caso` is filled in that department and case class, so a low-incidence department may report an earlier week or none when the cut week has no typed case. A typed week after the cut, a malformed week, or a `semana_corte` that differs from the capture cut holds publication. Confirmed and probable sheets still have to list the same districts and every onset week through the cut; a missing cell stays missing and is never filled with zero. If CDC leaves `Actualización` unchanged for more than ten days, `cut-log` still fails so operators get the outage alert. That red cut-log run does not stall the panel worker: a previously archived national capture whose `completed_at_utc` is before the issue cutoff remains eligible, and the worker emits `observatorio-archive-stale` with the capture's own dates. If no complete national capture exists in the last three months, publication stays held.

## Recover safely

- **Copernicus.** If the process stops after submission, keep `pending.json`. A restart resumes its request ID. A marker without an ID means the submit result is ambiguous. Inspect the account's job list and reconcile the exact request before clearing anything. A `HOLD` marker stops work after an authentication, throttling or integrity failure. Address the cause and preserve the evidence before restarting.
- **GitHub.** A failed draft leaves the previous release current. Re-run the same build after correcting the problem. Never delete a published release or change its files. Publish kits and checkpoints as prereleases with `--latest=false`. The reader also detects non-panel tags and finds the latest published panel by publication time. New releases may reuse older assets. If a second writer moved the head, rebase the export on the new verified parent.
- **Consumer.** Use a saved pin and verified cache to reproduce an older result. Pinning an expired forecast supplies evidence for an audit. It cannot make the forecast fresh again.
