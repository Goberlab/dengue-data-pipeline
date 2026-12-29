# Read a verified dengue release

Each release contains prepared Parquet frames for the national live roster, with INEI district population and national climate weights. The publisher can release new observations and revisions to older epi-weeks. Your agent can check once at the beginning of a job or follow changes in a foreground process. It never needs the source archive, a browser or weather credentials.

## Quick start for the modeler

Use Python 3.12. In the pipeline checkout, `uv run --locked` installs the locked environment as needed. In a separate model project, install the local package once with `uv add /absolute/path/to/dengue-data-pipeline` or install the wheel from the pipeline owner. The reader defaults to `github://Goberlab/dengue-panel`. Use `gh auth login` or a read-only `DENGUE_PANEL_TOKEN` supplied by a secret manager. The client also recognizes `GH_TOKEN` and `GITHUB_TOKEN` in that order. A GitHub Actions token for another repository does not grant access here. For an offline mirror, set `DENGUE_FEED` to a local publisher directory. Set `DENGUE_CACHE` to a different writable directory. Its default is `data/panel-cache` relative to the working directory.

| Job | CLI from the pipeline checkout | Python after `from dengue_panel import sync` |
|---|---|---|
| Inspect the latest release | `uv run --locked dengue sync` | `sync()` |
| Get a training build | `uv run --locked dengue sync --require training --replay-mode closed_retrospective` | `sync(require="training", replay_mode="closed_retrospective")` |
| Get current forecast inputs | `uv run --locked dengue sync --require forecast` | `sync(require="forecast")` |
| Reproduce a saved run offline | `uv run --locked dengue sync --offline --pin "$PIN"` | `sync(offline=True, pin=pin)` |

Save the returned `pin` with the job. Read every table in that job from the same build. A newer release can arrive mid-run without changing these files. A named read leaves the default offline version in place. Use `sync(pin=pin)` once to cache a historical version you have never read. Offline replay requires its manifest and all its files.

The [model-side example](../examples/model_inputs.py) adds the latest eligible projection and keeps its actual reference year, age, release and prior-year flag. Copy it into the model project for a one-call pilot read.

```python
from model_inputs import labels_for_fit, read_for_model

pin, observations, labels = read_for_model("training", replay_mode="closed_retrospective")
fold_labels = labels_for_fit(labels, 2024, 27)
```

For a forecast call `read_for_model("forecast")`. The return value for labels is then `None`. The example materializes the bounded pilot in memory. For larger reads use `build.batches("training_inputs", batch_size=8192)`. The modeler chooses window lengths, target joins, horizons, retraining and model evaluation. Preserve nulls. A projection for an older reference year remains separate from the same-year value.

## Use the historical pilot

The historical build exposes 2023–2025 inputs under `closed_retrospective`, with the 22 October 2026 case snapshot and the explicitly marked ERA5 timing proxy. The labels are for one fit at 2026 SE 2. For every earlier validation fold, limit training labels to target weeks through **fold fit week minus one epi-week**. `labels_for_fit` applies that limit. Join examples by district and the target epi-week after applying the horizon. Exclude future examples from the fit, and keep strict and retrospective scores separate. An end-of-2025 example whose target falls in 2026 has no closed label.

Use client 0.2.0 or later. The default read is strict. A watcher reports which training mode exists but withholds retrospective paths until the caller opts in with `--require training --replay-mode closed_retrospective --pin "$PIN"`. For Python use `sync(require="training", replay_mode="closed_retrospective", pin=pin)`. Supply the same options with `offline=True` for cached training. Arrow metadata records the pin and the applicable timing exceptions.

Select inputs by observation epi-week. Forecast rows can extend to the issue week. Training rows end at the previous epi-week. A 20-week weather window at lags 2–21 avoids relying on the last few hours before the cutoff to obtain lag 1.

## Instructions for agents

1. Request the job with `--require`. On success, parse the one JSON line on stdout. Use the paths listed in `tables`. Never glob the cache. The cache holds multiple versions.
2. Save `pin`, `panel_pin`, `issue_week` and `training_mode` with the job result. The delivery pin covers this exact export. The panel pin identifies the upstream build. Never pool strict and closed retrospective scores.
3. On exit 3 the job is withheld. Read `reason` from stderr. Skip the job and report the reason. On exit 1 the feed failed or is unavailable. Check the local paths and retry. Exit 2 means invalid arguments. Python raises `NotReady` for a withheld job, `FeedError` for an integrity failure and `OSError` for filesystem failures.
4. An inspection receipt has `status="verified"` when its bytes match. Check `ready_for` before using those bytes. An empty list withholds both jobs. An old build remains readable for audit. Forecast eligibility expires at the next Sunday 00:00 Lima boundary. Recheck the pin at execution time for a queued forecast.

## Follow changes

```sh
uv run --locked dengue sync --watch
uv run --locked dengue sync --watch --after "$LAST_PROCESSED_PIN"
```

The first form emits the current release and every subsequent release, including corrections within an issue week. The second resumes **after** a saved checkpoint and replays intervening releases in publication order. Each line is a complete receipt. No output means no change. The default polling interval is 30 seconds. For weekly releases, use a longer interval such as `--interval 900` to conserve API requests. Stop with Ctrl+C. No scheduler or background service is installed.

```python
from dengue_panel import follow

for build in follow(after=last_processed_pin):
    receipt = build.receipt()
    # Handle the release, then persist build.pin as this consumer's checkpoint.
```

Give each job its own checkpoint. Persist it only after completing the work or deliberately skipping a withheld release. A crash before acknowledgment can replay a pin. Use the pin as the idempotency key. The `changed` flag describes movement of the local cache, which another agent may already have updated. Deduplicate by pin. A missing checkpoint in the publisher's history, missing object or checksum failure stops the run. Repair the cause and resume from the last completed pin.

## Stage and publish locally

Only the pipeline owner needs this section. The publisher takes the **output** of the as-of frame helper. It does not capture raw sources, fill gaps or grant production approval. The owner must first check snapshot coverage, reviewed baselines, the district roster and any live-source holds. Keep the source archive and distribution repository separate. Give consumers read-only access to distribution. Never put patient-level material, raw captures, secrets or signed URLs in a release.

1. Write a complete set of resolved Parquet files to an independent staging directory under `data/`. Use the logical name as the filename stem. Split a table into parts with a suffix such as `forecast_inputs--2026.parquet`. Export all stamps needed for the analysis.
2. Write `release.json` **last** in staging. Its `files` map names every file of this release, including unchanged files. Only declared files are copied. Each value is the lowercase SHA-256 of the completed file. The snippet below creates an inspection-only descriptor from producer-supplied variables.
3. Run `uv run --locked dengue publish data/staging` or call `dengue_panel.publisher.publish("data/staging")` when the build finishes. Configure a different destination with `--feed` or `DENGUE_FEED`.

```python
import hashlib
import json
from pathlib import Path

directory = Path("data/staging")
files = {}
for name in ("population.parquet", "forecast_inputs.parquet"):
    with (directory / name).open("rb") as file:
        files[name] = hashlib.file_digest(file, "sha256").hexdigest()

description = dict(schema_version=1, panel_pin=panel_manifest_sha256, issue_week=issue_week,
                   training_mode=None, forecast_ready=False, files=files)
(directory / "release.json").write_text(json.dumps(description), encoding="utf-8")
```

Use a MINSA week such as `2026-W48` for `issue_week`. The publisher checks the declared hashes, schemas, district-week keys, completeness and timing before making the new manifest current. Set approval fields only when the **upstream** checks have passed.

| Export | Contents |
|---|---|
| `population` | Eligible projections by issue week, UBIGEO and reference year. One resolved release per key. Preserve a covered blank as null. |
| `forecast_inputs` | Strict, as-of observations for the declared issue week. One row per UBIGEO and observation epi-week. Optional columns `cases_source`, `cases_source_label`, `cases_cut_at`, `cases_cut_epi_year`, `cases_cut_epi_week`, `cases_confirmed`, `cases_probable`, `climate_stage`, `rain_stage` and `climate_late_capture` may be present. `climate_stage` and `rain_stage` are `final`, `preliminar` or `reanalisis`. Older readers can ignore `climate_late_capture`. On a live `forecast_inputs` release, `climate_late_capture = true` marks a `reanalisis` fill whose real `era5_resolved_available_at` is at or after the issue cutoff. The observation week cutoff must be at or before the issue cutoff, so the issued week can enter and a later week cannot. Training inputs and closed-retrospective releases keep `era5_resolved_available_at < issue cutoff`. |
| `training_inputs` | Historical observations stacked by issue week. Same keys and measurements as forecast inputs. |
| `training_labels` | Separate counts and label statuses by fit week, UBIGEO and onset week. The modeler joins the requested targets. |
| `closure_state`, `piura_delay` | Optional diagnostic companions. Their meaning and content checks stay with the producer. |

See [the minimum Arrow fields](../src/dengue_panel/validation.py) and [the panel dictionary](data-dictionary.yaml). Preserve additional provenance columns. Every release needs population and at least one input table. Each part of a table must have the same schema. The delivery layer packages a resolved query against a pinned panel. It cannot replace [the versioned store or its as-of logic](adr/0005-panel-is-a-versioned-store-read-through-one-helper.md).

- For approved training, include both training tables. Set `training_mode` to `strict_as_of` or `closed_retrospective`. For the latter, use delivery schema version 2, include `closed_snapshot_id` and `k_lag` and provide the full pilot grid. The 2023–2025 release uses lag 1. Supply `era5_proxy_first_available_at` alongside the actual weather timestamp. Both example and fit weeks must precede 2026 SE 47. The example week limits case inputs. The fit week limits labels. The upstream helper records all relaxed gates.
- For approved forecasts, set `forecast_ready` to true and include `forecast_weeks`, an object with two nonempty lists named `cases` and `era5`. List the exact MINSA observation weeks requested by the model. The publisher checks that every district has a row in each requested case week, and that every weather-covered district has ERA5-Land in each requested weather week. Forecast releases require population for at least 99% of districts. The documented INEI gap `120307` stays null. Climate may arrive later: missing ERA5-Land weeks stay null, and the requested forecast weather week must still cover the weather-bearing districts. Once national weather is present in that requested week it must cover at least 95% of districts. A documented missing polygon or a year before district creation stays null. Held live zeros stay null. The publisher cannot infer the model's desired lookback or certify the official roster. Set `DENGUE_SHADOW_MODE=1` on the worker to keep approval false.
- Keep the local feed and cache on filesystems with atomic rename and working file locks. Each object is addressed by content. The writer commits the manifest before changing `LATEST`. Interrupted writes leave the previous release available. Keep all published manifests and referenced files for replay. Repair or republish a corrected release without editing existing manifests.
- SHA-256 detects corruption. Local permissions or the private GitHub repository determine who may publish. The remote publisher uses a draft tagged by the delivery pin, reuses unchanged assets by ID and announces a release only after its manifest is complete. Never delete an earlier asset referenced by a later release. The reader contacts GitHub over HTTPS. Only GitHub receives the access token. The client never invokes a model automatically.
