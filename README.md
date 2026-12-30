<img src="assets/icon.svg" width="64" height="64" alt="">

# Peru dengue data pipeline

Goberlab prepares district-level dengue counts for all 25 departments of Peru, with INEI district population and ERA5-Land weather for the national roster. A modeler or agent can retrieve verified Parquet files, follow revisions and reopen the exact files used for an earlier run.

## Read the panel

**Check the receipt for each job.** A verified release may be for inspection only. Historical training and live forecasts have separate readiness checks. Use client 0.2.0 or later for historical training.

### 1. Get access once

Ask the Goberlab maintainer for **read** access to [Goberlab/dengue-panel](https://github.com/Goberlab/dengue-panel), the private distribution repository. You do not need Dokploy, the raw archive, a VPN or Copernicus credentials.

**Fastest option for a model project.** [Download the Python 3.12 client kit](https://github.com/Goberlab/dengue-panel/releases/download/client-v0.2.0/dengue-panel-client.zip). Unzip it, follow `QUICKSTART.md` and run `dengue sync`. The kit includes the wheel, a population example and checksums. It contains no data or credentials.

**From source.** Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [GitHub CLI](https://cli.github.com/). Sign in with the account that has access. From a new directory, run

```sh
gh auth login --hostname github.com
git clone https://github.com/Goberlab/dengue-data-pipeline.git
cd dengue-data-pipeline
uv run --locked dengue sync
```

The project pins Python 3.12. If you already have the checkout, run only the last command there. For an unattended agent, supply `DENGUE_PANEL_TOKEN` through its secret manager instead of signing in interactively. Use a fine-grained token owned by Goberlab with **Contents read** on `dengue-panel` only. Organization approval may be required. Never put a token in a script, notebook, prompt or Git URL.

### 2. Choose a job

| Task | Command from the checkout |
|---|---|
| Verify the newest release and inspect its contents | `uv run --locked dengue sync` |
| Train on the closed historical pilot | `uv run --locked dengue sync --require training --replay-mode closed_retrospective` |
| Get eligible inputs for the current national forecast | `uv run --locked dengue sync --require forecast` |
| Receive updates as JSON lines in the foreground | `uv run --locked dengue sync --watch` |
| Catch up after an interruption | `uv run --locked dengue sync --watch --after "$PIN"` |
| Reopen the exact files from a saved run | `uv run --locked dengue sync --offline --pin "$PIN"` |

With the installed kit, omit `uv run --locked`. A watcher delivers the current release first, then later changes. Use `--after` to resume strictly after your last processed pin. Reads default to `strict_as_of`. Historical training requires the explicit opt-in above. A watcher that sees `training_mode="closed_retrospective"` should request that mode with `--pin` and the event's pin before training.

The client checks SHA-256 digests and downloads only missing or damaged files. The cache defaults to `data/panel-cache` under the working directory. Set `DENGUE_CACHE` to an absolute, writable directory to share a cache across runs. Keep that directory out of Git.

### 3. Read the receipt

Each successful command prints a JSON object. Save its `pin` with the model. Use only the absolute paths listed under `tables` for that pin. For a watcher, checkpoint each pin **after** handling the event. A correction may keep the same issue week.

- **Exit 0** means verification passed. For an inspection or watch receipt, `ready_for` lists allowed jobs. An empty list means inspect only.
- **Exit 3** means the requested model job is withheld. Read the JSON reason on stderr and skip the run. Never substitute the previous forecast.
- **Exit 1** means access, download or verification failed. Check access and retry. GitHub can return 404 for a private repository your account cannot see. Exit 2 indicates incorrect arguments.

## Python in a model project

Install this checkout once into your Python 3.12 environment with `uv add /absolute/path/to/dengue-data-pipeline`. Copy [the model-side example](examples/model_inputs.py) into your project to use the agreed population rule in one call.

```python
from model_inputs import labels_for_fit, read_for_model

pin, observations, labels = read_for_model("training", replay_mode="closed_retrospective")
fold_labels = labels_for_fit(labels, 2024, 27)
```

For a weekly prediction use `read_for_model("forecast")`. It returns a pin, observations and `None` for labels. Both calls raise `dengue_panel.NotReady` when a job is withheld. The example retains every input row and flags an older population projection with its reference year, publication time and age.

For direct inspection or bounded reads, use the package itself.

```python
from dengue_panel import sync

build = sync()
print(build.pin, build.tables, build.receipt()["ready_for"])
for batch in build.batches("population", batch_size=8192):
    print(batch.num_rows)
```

| Table | What the modeler gets |
|---|---|
| `training_inputs` | Historical inputs by issue week, UBIGEO and observation epi-week |
| `training_labels` | Eligible counts and label status at the fit week, kept separate from inputs |
| `forecast_inputs` | Live observations for the declared issue week. A late reanalysis capture is marked `climate_late_capture` |
| `population` | Eligible projections with reference years and publication dates |

Only the tables included in the selected release are available. Missing counts stay null. A recorded zero needs snapshot coverage. Case counts refer to symptom onset and include reported confirmed and probable cases. Live 2026 counts cover the national Observatorio roster. INEI `Población Total` projections cover the national district roster for 2018–2026. ERA5-Land weather uses national population weights; CHIRPS v3 precipitation is attached as `ptot_chirps` when a complete epi-week is available. A national release can go out with population and cases once population covers 99% of districts. Missing climate stays null until the matching ERA5-Land weeks exist. Recent weeks that ERA5-Land has not yet covered are filled from Open-Meteo archive, with NASA POWER as fallback, and marked `climate_stage = reanalisis`. After a 429 that exhausts retries, that run stays on NASA POWER. That fill keeps the real capture time. On the live issue, a capture after the cutoff may still fill a completed observation week, including the issued week; the row sets `climate_late_capture = true` and keeps the real capture time. Training and closed-retrospective artifacts keep the strict `available_at < cutoff` rule. CHIRPS preliminary rain is published until the final week arrives. A district without a boundary polygon or a year before its creation stays null. MINSA epi-weeks run Sunday through Saturday. The exclusive forecast cutoff is the following Sunday at 00:00 in Lima.

### Avoid leaks when training

The pilot has 157 issue weeks in 2023–2025 and **one fit week, 2026 SE 2**. It uses the closed 22 October 2026 case release and a declared weather timing assumption. Keep this retrospective evaluation separate from strict live results.

- For a walk-forward fold, filter labels to target weeks no later than the fold's fit week minus `k_lag` (one epi-week). The example above retains labels through 2024 SE 26. Join by UBIGEO and the actual target epi-week for the chosen horizon. Fit only on matching earlier examples. Reserve later outcomes for evaluation.
- A late-2025 target that falls in 2026 has no closed label here. Leave it out of the scored set. Never turn that gap into a zero.
- Select observations by MINSA epi-week, including across year boundaries. Training inputs end one epi-week before issue. Forecast rows can include the issue week itself. For the first model use weather lags 2–21. Lag 1 can miss the live cutoff. The historical proxy is stored alongside the actual capture time.
- Save the receipt or the Arrow table's schema metadata. They identify the build, replay mode, case snapshot, lag and timing exceptions.

## Operations

The [source archiver](archiver/README.md) preserves original captures privately. The [server workers](docs/worker.md) collect weather, verify prepared data and publish releases. On startup the panel worker installs the national population and climate reference onto its volume, rebuilding a truncated GHS-POP cache by itself. The [daily ingest](docs/daily-ingest.md) uses a separate Playwright capture service that stays up and captures at 08:30 and 13:00 America/Lima. Disable the older Dokploy schedules at those hours before starting that service. A failed capture retries at most three times and then logs `capture-alert`. Sala Diaria is archived as the daily advance layer, with national and department totals. The panel page read cannot supply those totals. A page-only Sala read does not replace a quality-passing capture of the same cut. Observatorio remains the district source for the panel. A capture run is `partial` when Sala succeeds and Observatorio fails, and that run exits 0. The panel checks for updates hourly and publishes `forecast_ready` national live releases by default. A published issue is republished when the climate rules change or when a completed week still has omitted climate rows that the current fill can take. Filled climate rows stay on the panel volume if a later publish fails, and the next attempt reuses them. The previous pin stays in the feed. To ask for a re-export without touching the volume, set `DENGUE_FORCE_ISSUE=2026-W51` or start the panel with `--force-issue 2026-W51`. If that issue already has a published pin whose climate fingerprint matches the current inputs, the worker logs `force-skipped: fingerprint unchanged` and keeps the pin. A restart with the variable still set does not publish again. Set `DENGUE_SHADOW_MODE=1` to hold forecasts back. If archive access is interrupted, the worker cannot advance the surveillance issue week. A stale live Observatorio page does not block a previously archived national capture. A covered live zero is published as `0`. A missing cell stays null. No patient-level records or credentials belong in the client or this repository.

[Agent and publisher guide](docs/local-feed.md) · [Daily ingest](docs/daily-ingest.md) · [National sources](docs/national-sources.md) · [Data dictionary](docs/data-dictionary.yaml) · [Glossary](GLOSSARY.md) · [Decisions](docs/adr/)
