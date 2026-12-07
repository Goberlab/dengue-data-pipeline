# As-of replay on the pilot

Build the change-only store, reconstruct H1–H4 frames and run the real-data acceptance checks for [#17](https://github.com/Goberlab/dengue-data-pipeline/issues/17). The [findings](../../docs/prototypes/as-of-replay.md) give the issue weeks, revision counts, coverage and outbreak definition.

## Run from the worktree root

The build needs Python 3.12, Poppler's `pdftotext`, `curl`, and `gh` with read access to Goberlab's private archive. Set `DENGUE_DATA` to the existing read-only data directory. The build verifies 60 SHA-256 pins, including the five #9 Parquet files, the #11 SISCONCODE directory, #24's pilot rainfall and weights, two CHC directory listings and the INEI publications. It downloads missing Observatorio workbooks, Boletín 18 district workbooks and two SUNAT annexes to this worktree. See [the input inventory](source_sha256.json).

```sh
export DENGUE_DATA=/Users/rodrigocastillo/.t3/projects/dengue-data-pipeline/data
uv venv --python 3.12 .venv
uv pip install -r prototypes/as-of-replay/requirements.txt
.venv/bin/python prototypes/as-of-replay/rehearse.py
.venv/bin/python -m pytest -v -p no:cacheprovider prototypes/as-of-replay/test_replay.py
```

All store and frame files go to `data/prototypes/as-of-replay/`. Running the build again reconstructs them from the pins. To rerun the queries, snapshot equivalence checks and event counts against the saved store, run `.venv/bin/python prototypes/as-of-replay/rehearse.py --reuse`. To redraw the report figure, run `uv run prototypes/as-of-replay/charts.py`.

## Read an issue week

```sh
PYTHONPATH=prototypes/as-of-replay .venv/bin/python - <<'PY'
from frames import frame
from sources import OUT
from store import Store, week

store = Store.load(OUT)
examples = frame(store, week(2026, 47), week(2026, 48))
rows = examples.query("feature == 'seasonal_naive' and ubigeo == '200101'")
print(rows[["horizon", "onset", "number", "resolved_snapshot_id", "value_first_available_at"]])
PY
```

A frame row identifies the example's issue week, fit week, horizon, district, role and feature. Dates in `issue_week`, `target`, `onset` and `resolved_cut_week` denote the Sunday starting a MINSA epi-week. Annual population has its own `reference_year`. `number` and `category` hold numeric and text values. An unavailable feature retains its row with a null value. Imputed counts and shares cover non-null feature values within each issue week, fit week, horizon, role and partition. A share with no eligible values stays null.

The strict and closed retrospective files carry their own mode, source and availability fields. Within the retrospective file, filter on `k_lag` to select one sensitivity. Each feature names its `relaxed_gates` beside its `role`. The default retrospective extract relaxes closed cases and the requested case class. The separately tested `chirps_proxy=True` option records its S+7 `proxy_available_at` and keeps the original rainfall publication time.

## Store layout

- `manifest.parquet` has one row per family, source, spatial scope and covered period in a snapshot. For cases the period is an epi-year. Climate uses an epi-week and population a reference year. The manifest includes the raw normalized key count and SHA-256 digest used to verify reconstruction.
- `cases.parquet` and `unlocated_cases.parquet` preserve the sparse reported cells. A retracted fact has null counts. `case_grid.parquet` versions the covered grid, including recorded zeros, split status and parent flags. No case rows move between districts.
- `population.parquet`, `climate.parquet`, `lineage.parquet`, `regime.parquet` and `closure_state.parquet` hold separate fact schemas. A fact's `slice_id` is the zero-based manifest row in that build. Saved frames pin the manifest's SHA-256. `fallback_intervals.json` is empty for these captures.
- `strict_as_of.parquet` and `closed_retrospective.parquet` are modeler extracts. The panel's fact files contain neither horizons nor targets. `findings.json` gives frame audits, snapshot-equivalence totals, revisions and annual event counts by horizon and lag.
