<img src="assets/icon.svg" width="64" height="64" alt="">

# Peru dengue data pipeline

Goberlab prepares district-level dengue counts, population and weather for Piura, Tumbes and Lambayeque. A modeler or agent can retrieve verified Parquet files, follow revisions and reopen the exact files used for an earlier run.

## Read the panel

**Pilot status** · The first two releases are for inspection only. The client checks readiness each time you ask to train or forecast. A successful download alone does not clear a model run.

### 1. Get access once

Ask the Goberlab maintainer for **read** access to [Goberlab/dengue-panel](https://github.com/Goberlab/dengue-panel), the private distribution repository. You do not need Dokploy, the raw archive, a VPN or Copernicus credentials.

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [GitHub CLI](https://cli.github.com/). Sign in to GitHub with the account that has access. From a checkout of this repository, run

```sh
gh auth login --hostname github.com
uv run --locked dengue sync
```

The project pins Python 3.12. For an unattended agent, supply `DENGUE_PANEL_TOKEN` through its secret manager instead of signing in interactively. Use a fine-grained token owned by Goberlab with **Contents read** on `dengue-panel` only. Organization approval may be required. Never put a token in a script, notebook, prompt or Git URL.

### 2. Choose a job

| Task | Command from the checkout |
|---|---|
| Verify the newest release and inspect its contents | `uv run --locked dengue sync` |
| Get inputs and separate labels for training | `uv run --locked dengue sync --require training` |
| Get eligible inputs for the current forecast | `uv run --locked dengue sync --require forecast` |
| Receive updates as JSON lines in the foreground | `uv run --locked dengue sync --watch` |
| Catch up after an interruption | `uv run --locked dengue sync --watch --after "$PIN"` |
| Reopen the exact files from a saved run | `uv run --locked dengue sync --offline --pin "$PIN"` |

The client checks SHA-256 digests and downloads only missing or damaged files. The cache defaults to `data/panel-cache` under the working directory. Set `DENGUE_CACHE` to an absolute, writable directory to share a cache across runs. Keep that directory out of Git.

### 3. Read the receipt

Each successful command prints a JSON object. Save its `pin` with the model. Use only the absolute paths listed under `tables` for that pin. For a watcher, checkpoint each pin **after** handling the event. A correction may keep the same issue week.

- **Exit 0** means verification passed. For an inspection or watch receipt, `ready_for` lists allowed jobs. An empty list means inspect only.
- **Exit 3** means the requested model job is withheld. Read the JSON reason on stderr and skip the run. Never substitute the previous forecast.
- **Exit 1** means access, download or verification failed. Check access and retry. GitHub can return 404 for a private repository your account cannot see. Exit 2 indicates incorrect arguments.

## Python in a model project

Install this checkout once into your Python 3.12 environment with `uv add /absolute/path/to/dengue-data-pipeline`. Copy [the model-side example](examples/model_inputs.py) into your project to use the agreed population rule in one call.

```python
from model_inputs import read_for_model

pin, observations, labels = read_for_model("training")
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
| `forecast_inputs` | Strict observations available before the issue week's cutoff |
| `population` | Eligible projections with reference years and publication dates |

Only the tables included in the selected release are available. Missing counts stay null. A recorded zero needs snapshot coverage. Case counts refer to symptom onset and include reported confirmed and probable cases. MINSA epi-weeks run Sunday through Saturday. The exclusive forecast cutoff is the following Sunday at 00:00 in Lima.

The model project chooses lags, targets and evaluation. Keep `closed_retrospective` results separate from `strict_as_of` results. Training and scoring on historical closed cases cannot establish live performance.

## Operations

The [source archiver](archiver/README.md) preserves original captures privately. The processing worker runs separately from the model. The publisher verifies complete releases before exposing them to consumers. No patient-level records or credentials belong in the client or this repository.

[Agent and publisher guide](docs/local-feed.md) · [Data dictionary](docs/data-dictionary.yaml) · [Glossary](GLOSSARY.md) · [Decisions](docs/adr/)
