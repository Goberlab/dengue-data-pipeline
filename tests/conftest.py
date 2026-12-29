"""Small synthetic as-of exports. No source records in git."""

import hashlib
import json
from datetime import timedelta

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from dengue_panel.manifest import issue_cutoff
from dengue_panel.validation import SCHEMAS


@pytest.fixture(autouse=True)
def isolated_working_directory(tmp_path, monkeypatch):
    """Even tests that unset feed settings must never write in the operator's checkout."""
    monkeypatch.chdir(tmp_path)
    for name in ("DENGUE_FEED", "DENGUE_CACHE", "DENGUE_PANEL_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def paths(tmp_path, monkeypatch):
    feed = tmp_path / "feed"
    cache = tmp_path / "cache"
    monkeypatch.setenv("DENGUE_FEED", str(feed))
    monkeypatch.setenv("DENGUE_CACHE", str(cache))
    return feed, cache


@pytest.fixture
def stage(tmp_path, paths):
    def make(n=1, *, issue="2026-W48", training=False, forecast=False, transform=None):
        directory = tmp_path / f"staging-{n}"
        directory.mkdir(exist_ok=True)
        end = issue_cutoff(issue)
        prior = end - timedelta(days=1)
        key = {
            "ubigeo": "200101",
            "issue_epi_year": int(issue[:4]),
            "issue_epi_week": int(issue[-2:]),
        }
        frame = dict(
            **key,
            epi_year=2025,
            epi_week=53,
            cases_total=n,
            cases_status="recorded",
            cases_resolved_snapshot_id="example-snapshot",
            cases_resolved_available_at=prior,
            era5_resolved_available_at=prior,
            tmean=24.0,
            tmin=19.5,
            tmax=29.0,
            humr=70.0,
            ptot_era5=1.4,
        )
        tables = {
            "population": [
                dict(
                    **key,
                    reference_year=2025,
                    population=1000,
                    population_release_id="example",
                    available_at=prior,
                )
            ],
            "forecast_inputs": [frame],
        }
        if training:
            tables["training_inputs"] = [frame.copy()]
            tables["training_labels"] = [
                {
                    "ubigeo": "200101",
                    "fit_epi_year": key["issue_epi_year"],
                    "fit_epi_week": key["issue_epi_week"],
                    "epi_year": 2026,
                    "epi_week": 1,
                    "cases_total": 4,
                    "label_status": "available",
                    "resolved_snapshot_id": "example-snapshot",
                    "resolved_available_at": prior,
                }
            ]
        if forecast:
            for name in ("population", "forecast_inputs"):
                row = tables[name][0]
                tables[name] = [dict(row, ubigeo=str(200101 + i)) for i in range(116)]
        if transform:
            transform(tables)
        files = {}
        for name, rows in tables.items():
            schema = dict(SCHEMAS[name.split("--")[0]])
            if any("climate_stage" in row for row in rows):
                schema["climate_stage"] = pa.string()
            if any("climate_late_capture" in row for row in rows):
                schema["climate_late_capture"] = pa.bool_()
            path = directory / f"{name}.parquet"
            pq.write_table(
                pa.Table.from_pylist(rows, schema=pa.schema(schema)), path, compression="zstd"
            )
            files[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        data = {
            "schema_version": 1,
            "issue_week": issue,
            "panel_pin": f"{n:064x}",
            "training_mode": "strict_as_of" if training else None,
            "forecast_ready": forecast,
            "files": files,
        }
        if forecast:
            data["forecast_weeks"] = {"cases": ["2025-W53"], "era5": ["2025-W53"]}
        (directory / "release.json").write_text(json.dumps(data))
        return directory

    return make
