"""National live export, mixed coverage and forecast-ready chaining."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC as UTC_TZ
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

pytest.importorskip("python_calamine")

from dengue_panel import FeedError, NotReady, sync
from dengue_panel.manifest import issue_cutoff
from dengue_panel.publisher import publish
from dengue_panel.validation import INPUT, LABEL, POPULATION, UTC
from worker import archive, panel
from worker.archive import CLASSES, NATIONAL_DEPARTMENTS, latest_capture, read_capture
from worker.history import CLOSED_AT, CLOSED_ID

PILOT = [f"{prefix}{n:04d}" for prefix in ("14", "20", "24") for n in range(101, 140)][:116]
NATIONAL = PILOT + [
    f"{code}0101"
    for name, code in NATIONAL_DEPARTMENTS.items()
    if code not in {"14", "20", "24"}
]


def _issue():
    return panel.issue_at(datetime.now(UTC_TZ))


def _stamp():
    return issue_cutoff(_issue()) - timedelta(days=1)


def _weather():
    return {
        "tmean": 24.0,
        "tmin": 19.5,
        "tmax": 29.0,
        "humr": 70.0,
        "ptot_era5": 1.4,
        "era5_resolved_available_at": _stamp(),
        "era5_source_hashes": ["a" * 64],
    }


def _write(folder, name, rows, schema):
    path = folder / name
    pq.write_table(pa.Table.from_pylist(rows, schema=pa.schema(schema)), path, compression="zstd")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish_base(tmp_path, *, training=False, forecast=False, districts=None):
    folder = tmp_path / "base-staging"
    folder.mkdir()
    issue = _issue()
    year, week = int(issue[:4]), int(issue[-2:])
    districts = districts or PILOT
    population = [
        {
            "issue_epi_year": year,
            "issue_epi_week": week,
            "ubigeo": ubigeo,
            "reference_year": 2025,
            "population": 1000,
            "population_release_id": "pilot",
            "available_at": _stamp(),
        }
        for ubigeo in districts
    ]
    forecast_rows = []
    for ubigeo in districts:
        forecast_rows.append(
            {
                "issue_epi_year": year,
                "issue_epi_week": week,
                "ubigeo": ubigeo,
                "epi_year": 2025,
                "epi_week": 53,
                "cases_total": 2,
                "cases_status": "recorded",
                "cases_resolved_snapshot_id": CLOSED_ID,
                "cases_resolved_available_at": CLOSED_AT,
                "cases_coverage_review": "b" * 64,
                **_weather(),
            }
        )
        forecast_rows.append(
            {
                "issue_epi_year": year,
                "issue_epi_week": week,
                "ubigeo": ubigeo,
                "epi_year": 2026,
                "epi_week": max(week - 1, 1),
                "cases_total": 3,
                "cases_status": "recorded",
                "cases_resolved_snapshot_id": "live-old",
                "cases_resolved_available_at": _stamp(),
                **_weather(),
            }
        )
    files = {
        "population.parquet": _write(folder, "population.parquet", population, POPULATION),
        "forecast_inputs.parquet": _write(
            folder,
            "forecast_inputs.parquet",
            forecast_rows,
            dict(INPUT, era5_source_hashes=pa.list_(pa.string()), cases_coverage_review=pa.string()),
        ),
    }
    meta = {
        "schema_version": 1,
        "issue_week": issue,
        "panel_pin": "1" * 64,
        "training_mode": None,
        "forecast_ready": forecast,
        "files": files,
    }
    if forecast:
        lookback = f"{year}-W{max(week - 1, 1):02d}"
        meta["forecast_weeks"] = {"cases": [lookback], "era5": [lookback]}
    if training:
        history_pop = [
            dict(row, issue_epi_year=2025, issue_epi_week=52, available_at=issue_cutoff("2025-W52") - timedelta(hours=12))
            for row in population
        ]
        labels = [
            {
                "ubigeo": ubigeo,
                "fit_epi_year": 2026,
                "fit_epi_week": 2,
                "epi_year": 2025,
                "epi_week": 52,
                "cases_total": 4,
                "label_status": "available",
                "resolved_snapshot_id": CLOSED_ID,
                "resolved_available_at": CLOSED_AT,
            }
            for ubigeo in districts
        ]
        inputs = []
        for ubigeo in districts:
            row = dict(forecast_rows[0], ubigeo=ubigeo, issue_epi_year=2025, issue_epi_week=52)
            row["epi_year"], row["epi_week"] = 2025, 51
            row["era5_proxy_first_available_at"] = issue_cutoff("2025-W52") - timedelta(hours=12)
            inputs.append(row)
        files["population--history.parquet"] = _write(
            folder, "population--history.parquet", history_pop, POPULATION
        )
        files["training_labels.parquet"] = _write(folder, "training_labels.parquet", labels, LABEL)
        files["training_inputs.parquet"] = _write(
            folder,
            "training_inputs.parquet",
            inputs,
            dict(INPUT, era5_proxy_first_available_at=UTC),
        )
        meta.update(
            schema_version=2,
            training_mode="closed_retrospective",
            closed_snapshot_id=CLOSED_ID,
            k_lag=1,
            files=files,
        )
    (folder / "release.json").write_text(json.dumps(meta))
    return publish(folder)


def live_capture(*, zeros=False, cut=None, actualizacion="2026-12-16", bump=0):
    values = {}
    issue = _issue()
    year, cut = int(issue[:4]), cut or int(issue[-2:])
    for ubigeo in NATIONAL:
        for week in range(1, cut + 1):
            confirmed = 0 if zeros and ubigeo.startswith("01") else 1 + bump
            values[ubigeo, year, week] = (confirmed, 0 if confirmed == 0 else 1)
    return {
        "cut": (year, cut),
        "values": values,
        "available_at": _stamp(),
        "id": "20261216T120000Z",
        "digest": "c" * 64,
        "actualizacion": actualizacion,
        "fecha_corte": "2026-12-12",
    }


def climate_rows(roster, issue_week=None):
    issue_week = issue_week or _issue()
    year, week = int(issue_week[:4]), int(issue_week[-2:])
    rows = {}
    for y in range(2023, year + 1):
        last = week if y == year else archive.weeks(y)
        for w in range(1, last + 1):
            for ubigeo in roster:
                rows[ubigeo, y, w] = _weather()
    return rows


@pytest.fixture
def worker_mocks(monkeypatch):
    checkpoint = SimpleNamespace(
        info={"roster": PILOT},
        reviewed=lambda roster: (
            {
                (u, y, w): 1
                for u in roster
                for y in (2023, 2024, 2025)
                for w in range(1, archive.weeks(y) + 1)
            },
            {},
        ),
    )
    monkeypatch.setattr(panel.history, "approved", lambda: True)
    monkeypatch.setattr(panel.history, "retain_training", lambda base, folder: {
        a.name: a.sha256
        for a in base.release.assets
        if a.table != "forecast_inputs" and a.name != "population.parquet"
    } | _copy_training(base, folder))
    monkeypatch.setattr(panel, "observations", lambda checkpoint, climate, gate, roster: (climate_rows(roster), {"wx": "stamp"}))
    monkeypatch.setattr(panel, "national_observations", lambda weights, climate, gate, roster: (climate_rows(roster), {"wx": "stamp"}))
    catalog = {
        ubigeo: [
            {
                "ubigeo": ubigeo,
                "reference_year": 2026,
                "population": 2000,
                "population_release_id": "inei-proyecciones-2018-2026",
                "available_at": _stamp(),
                "area_level": "district",
            }
        ]
        for ubigeo in NATIONAL
    }
    monkeypatch.setattr(panel, "locate_population", lambda root: Path("national-population"))
    monkeypatch.setattr(panel, "load_districts", lambda path: catalog)
    monkeypatch.setattr(panel, "locate_weights", lambda root, name: None)
    monkeypatch.setattr(panel, "national_closed_positives", lambda archive, roster: {("010101", 2024, 10): 5})
    monkeypatch.setattr(panel, "latest_capture", lambda archive, gate: live_capture())
    return checkpoint


def _copy_training(base, folder):
    files = {}
    for asset in base.release.assets:
        if asset.table == "forecast_inputs" or asset.name == "population.parquet":
            continue
        target = folder / asset.name
        target.write_bytes(asset.path(base.root).read_bytes())
        files[asset.name] = asset.sha256
    return files


def _national_sheets(
    tmp_path,
    monkeypatch,
    *,
    year=2026,
    last=31,
    typed=None,
    semana=None,
    omit_district=None,
):
    """Build a national Observatorio capture. typed/semana override one export."""
    files = []
    sheets = {}
    typed = typed or {}
    semana = semana or {}

    def add(department, klass, districts):
        asset = f"{department}_{klass}.xlsx"
        files.append(
            {
                "department": department,
                "case_class": klass,
                "asset": asset,
                "sha256": "d" * 64,
                "semana_corte": semana.get((department, klass), last),
                "last_week_with_tipo": typed.get((department, klass), f"{year}-SE{last:02d}"),
            }
        )
        rows = [["UBIGEO", "Ano", "Semana", "Casos"]]
        skip = omit_district.get((department, klass)) if omit_district else None
        for ubigeo in districts:
            if ubigeo == skip:
                continue
            for week in range(1, last + 1):
                rows.append([ubigeo, year, week, 1])
            rows.append([ubigeo, year, last + 1, 0])
        sheets[asset] = rows

    for name, code in NATIONAL_DEPARTMENTS.items():
        districts = ["150101", "150122"] if name == "LIMA" else [f"{code}0101"]
        for klass in CLASSES:
            add(name, klass, districts)
    for klass in CLASSES:
        add("LIMA REGION", klass, ["150122"])
        add("LIMA METROPOLITANA", klass, ["150101"])

    class Sheet:
        def __init__(self, rows):
            self.rows = rows

        def to_python(self):
            return self.rows

    class Book:
        def __init__(self, rows):
            self.rows = rows

        def get_sheet_by_name(self, name):
            assert name == "Distrito"
            return Sheet(self.rows)

    def get(tag, asset, expected=None):
        path = tmp_path / asset
        path.write_bytes(b"xlsx")
        return path

    monkeypatch.setattr(
        archive.CalamineWorkbook,
        "from_filelike",
        lambda data: Book(sheets[Path(data.name).name]),
    )
    meta = {
        "summary": {
            "slider_years": [2018, year],
            "semana_corte": last,
            "cut_epi_year": year,
            "cut_epi_week": last,
        },
        "files": files,
    }
    return SimpleNamespace(get=get), meta


def test_read_capture_covers_canonical_departments_and_lima_subsets(tmp_path, monkeypatch):
    year, last = 2026, 1
    files = []
    sheets = {}

    def add(department, klass, districts):
        asset = f"{department}_{klass}.xlsx"
        files.append(
            {
                "department": department,
                "case_class": klass,
                "asset": asset,
                "sha256": "d" * 64,
                "semana_corte": last,
                "last_week_with_tipo": f"{year}-SE{last}",
            }
        )
        rows = [["UBIGEO", "Ano", "Semana", "Casos"]]
        for ubigeo in districts:
            rows.append([ubigeo, year, last, 1])
            rows.append([ubigeo, year, last + 1, 0])
        sheets[asset] = rows

    for name, code in NATIONAL_DEPARTMENTS.items():
        districts = ["150101", "150122"] if name == "LIMA" else [f"{code}0101"]
        for klass in CLASSES:
            add(name, klass, districts)
    for klass in CLASSES:
        add("LIMA REGION", klass, ["150122"])
        add("LIMA METROPOLITANA", klass, ["150101"])

    class Sheet:
        def __init__(self, rows):
            self.rows = rows

        def to_python(self):
            return self.rows

    class Book:
        def __init__(self, rows):
            self.rows = rows

        def get_sheet_by_name(self, name):
            assert name == "Distrito"
            return Sheet(self.rows)

    def get(tag, asset, expected=None):
        path = tmp_path / asset
        path.write_bytes(b"xlsx")
        return path

    monkeypatch.setattr(
        archive.CalamineWorkbook,
        "from_filelike",
        lambda data: Book(sheets[Path(data.name).name]),
    )
    meta = {
        "summary": {"slider_years": [2018, 2026], "semana_corte": last, "cut_epi_year": 2026, "cut_epi_week": last},
        "files": files,
    }
    values = read_capture(SimpleNamespace(get=get), "tag", meta)
    districts = {ubigeo for ubigeo, _, _ in values}
    assert {code[:2] for code in districts} == set(NATIONAL_DEPARTMENTS.values())
    assert values["150101", 2026, 1] == (1, 1)
    assert ("150101", 2026, 2) not in values


def test_read_capture_allows_lagging_or_blank_last_week_with_tipo(tmp_path, monkeypatch):
    archive_api, meta = _national_sheets(
        tmp_path,
        monkeypatch,
        last=31,
        typed={
            ("PUNO", "CONFIRMADO"): "2026-SE30",
            ("TACNA", "PROBABLE"): None,
            ("HUANCAVELICA", "CONFIRMADO"): "",
            ("MOQUEGUA", "PROBABLE"): "2025-SE52",
        },
    )
    values = read_capture(archive_api, "tag", meta)
    assert values["210101", 2026, 31] == (1, 1)
    assert values["230101", 2026, 31] == (1, 1)
    assert values["090101", 2026, 31] == (1, 1)
    assert values["180101", 2026, 31] == (1, 1)


@pytest.mark.parametrize(
    "typed, semana",
    [
        ({("PUNO", "CONFIRMADO"): "2026-SE32"}, None),
        ({("TACNA", "PROBABLE"): "2027-SE01"}, None),
        ({("PUNO", "CONFIRMADO"): "2026-SE99"}, None),
        ({("PUNO", "CONFIRMADO"): "SE30"}, None),
        (None, {("MOQUEGUA", "CONFIRMADO"): 30}),
    ],
)
def test_read_capture_rejects_cut_disagreement(tmp_path, monkeypatch, typed, semana):
    archive_api, meta = _national_sheets(
        tmp_path, monkeypatch, last=31, typed=typed, semana=semana
    )
    with pytest.raises(FeedError, match="Source cut disagreement"):
        read_capture(archive_api, "tag", meta)


def test_read_capture_keeps_matching_class_districts(tmp_path, monkeypatch):
    archive_api, meta = _national_sheets(
        tmp_path,
        monkeypatch,
        last=31,
        omit_district={("PUNO", "PROBABLE"): "210101"},
    )
    with pytest.raises(FeedError, match="National district roster mismatch"):
        read_capture(archive_api, "tag", meta)


def test_latest_capture_uses_archived_cut_when_publication_is_stale(monkeypatch):
    before = issue_cutoff("2026-W52")

    def captures(before):
        yield (
            "tag",
            {
                "summary": {
                    "slider_years": [2018, 2026],
                    "semana_corte": 49,
                    "actualizacion": "2026-12-16",
                    "fecha_corte": "2026-12-12",
                },
                "stamp": "archived",
            },
            before - timedelta(days=12),
        )

    monkeypatch.setattr(archive, "read_capture", lambda *a: {("200101", 2026, 49): (1, 0)})
    result = latest_capture(SimpleNamespace(captures=captures), before)
    assert result["id"] == "archived"
    assert result["cut"] == (2026, 49)
    assert result["actualizacion"] == "2026-12-16"
    assert result["available_at"] == before - timedelta(days=12)


def test_national_export_promote_and_forecast_sync(tmp_path, paths, worker_mocks, monkeypatch):
    base = publish_base(tmp_path, training=True)
    staging = tmp_path / "national"
    staging.mkdir()
    panel.export(staging, base, archive=object(), checkpoint=worker_mocks, climate=tmp_path, issue_week=_issue())
    promoted = panel.promote(staging, base, upload=False)
    pin = publish(staging).pin
    assert promoted == pin
    receipt_build = sync(require="forecast")
    assert receipt_build.pin == pin
    receipt = receipt_build.receipt()
    assert "forecast" in receipt["ready_for"]
    inputs = receipt_build.table("forecast_inputs")
    districts = set(inputs["ubigeo"].to_pylist())
    assert set(NATIONAL) <= districts
    assert {code[:2] for code in districts} == set(NATIONAL_DEPARTMENTS.values())
    amazon = inputs.filter(pc.equal(inputs["ubigeo"], "010101")).to_pylist()
    live = [row for row in amazon if row["epi_year"] == 2026]
    assert live and all(row["cases_total"] == 2 and row["cases_status"] == "recorded" for row in live)
    assert all(row["tmean"] is None and row["ptot_era5"] is None for row in amazon)
    assert all(row.get("ptot_chirps") is None for row in amazon)
    closed = next(row for row in amazon if row["epi_year"] == 2024 and row["epi_week"] == 10)
    assert closed["cases_total"] == 5 and closed["cases_status"] == "recorded"
    missing = next(row for row in amazon if row["epi_year"] == 2024 and row["epi_week"] == 11)
    assert missing["cases_total"] is None and missing["cases_status"] == "not_covered"
    pilot = inputs.filter(pc.equal(inputs["ubigeo"], PILOT[0])).to_pylist()
    assert any(row["tmean"] == 24.0 for row in pilot)
    population = receipt_build.table("population").to_pylist()
    issue_year, issue_week = int(_issue()[:4]), int(_issue()[-2:])
    current = [
        row
        for row in population
        if row["issue_epi_year"] == issue_year and row["issue_epi_week"] == issue_week
    ]
    amazon_pop = next(row for row in current if row["ubigeo"] == "010101")
    pilot_pop = next(row for row in current if row["ubigeo"] == PILOT[0])
    assert amazon_pop["population"] == 2000
    assert amazon_pop["population_release_id"] == "inei-proyecciones-2018-2026"
    assert pilot_pop["population"] == 2000
    command = subprocess.run(
        ["dengue", "sync", "--require", "forecast"], capture_output=True, check=False
    )
    assert command.returncode == 0
    cli = json.loads(command.stdout)
    assert "forecast" in cli["ready_for"]


def test_national_climate_fills_non_pilot_districts(tmp_path, paths, worker_mocks, monkeypatch):
    publish_base(tmp_path)
    base = sync()
    weights = tmp_path / "weights_era5_land.parquet"
    weights.write_bytes(b"weights")
    (tmp_path / "national").mkdir()
    monkeypatch.setattr(panel, "locate_weights", lambda root, name: weights if "era5" in name else None)
    staging = tmp_path / "climate"
    staging.mkdir()
    panel.export(
        staging,
        base,
        archive=object(),
        checkpoint=worker_mocks,
        climate=tmp_path,
        issue_week=_issue(),
        national_weights=weights,
    )
    panel.promote(staging, base, upload=False)
    publish(staging)
    amazon = [
        row
        for row in sync().table("forecast_inputs").to_pylist()
        if row["ubigeo"] == "010101" and row["tmean"] is not None
    ]
    assert amazon and all(row["tmean"] == 24.0 for row in amazon)


def test_held_live_zeros_stay_null(tmp_path, paths, worker_mocks, monkeypatch):
    publish_base(tmp_path)
    base = sync()
    monkeypatch.setattr(panel, "latest_capture", lambda archive, gate: live_capture(zeros=True))
    staging = tmp_path / "zeros"
    staging.mkdir()
    panel.export(staging, base, archive=object(), checkpoint=worker_mocks, climate=tmp_path, issue_week=_issue())
    panel.promote(staging, base, upload=False)
    publish(staging)
    rows = [
        row
        for row in sync().table("forecast_inputs").to_pylist()
        if row["ubigeo"] == "010101" and row["epi_year"] == 2026
    ]
    assert rows and all(row["cases_total"] == 0 and row["cases_status"] == "recorded" for row in rows)


def test_andean_departments_publish_recorded_zeros(tmp_path, paths, worker_mocks, monkeypatch):
    publish_base(tmp_path)
    base = sync()

    def capture(archive, gate):
        live = live_capture()
        values = dict(live["values"])
        for key in list(values):
            if key[0].startswith(("09", "18")):
                values[key] = (0, 0)
        live["values"] = values
        live["source"] = "observatorio"
        return live

    monkeypatch.setattr(panel, "latest_capture", capture)
    staging = tmp_path / "andean"
    staging.mkdir()
    panel.export(staging, base, archive=object(), checkpoint=worker_mocks, climate=tmp_path, issue_week=_issue())
    panel.promote(staging, base, upload=False)
    publish(staging)
    rows = [
        row
        for row in sync().table("forecast_inputs").to_pylist()
        if row["ubigeo"] in {"090101", "180101"} and row["epi_year"] == 2026
    ]
    assert rows and all(row["cases_total"] == 0 and row["cases_status"] == "recorded" for row in rows)
    missing = [
        row
        for row in sync().table("forecast_inputs").to_pylist()
        if row["ubigeo"] == "010101" and row["epi_year"] == 2024 and row["epi_week"] == 11
    ]
    assert missing and missing[0]["cases_total"] is None and missing[0]["cases_status"] == "not_covered"


def test_second_forecast_ready_release_chains(tmp_path, paths, worker_mocks, monkeypatch):
    first_base = publish_base(tmp_path)
    staging = tmp_path / "first"
    staging.mkdir()
    panel.export(staging, first_base, archive=object(), checkpoint=worker_mocks, climate=tmp_path, issue_week=_issue())
    panel.promote(staging, first_base, upload=False)
    first_pin = publish(staging).pin
    ready = sync(require="forecast")
    assert ready.pin == first_pin and ready.release.forecast_ready
    later = tmp_path / "second"
    later.mkdir()
    monkeypatch.setattr(panel, "latest_capture", lambda archive, gate: live_capture(bump=1))
    panel.export(later, ready, archive=object(), checkpoint=worker_mocks, climate=tmp_path, issue_week=_issue())
    panel.promote(later, ready, upload=False)
    second_pin = publish(later).pin
    chained = sync(require="forecast")
    assert chained.pin == second_pin
    assert chained.release.previous == first_pin
    assert chained.release.forecast_ready
    assert chained.issue_week == _issue()


def test_shadow_mode_holds_forecast_and_refuses_to_replace_ready_release(
    tmp_path, paths, worker_mocks, monkeypatch
):
    monkeypatch.setenv("DENGUE_SHADOW_MODE", "1")
    base = publish_base(tmp_path)
    staging = tmp_path / "shadow"
    staging.mkdir()
    panel.export(staging, base, archive=object(), checkpoint=worker_mocks, climate=tmp_path, issue_week=_issue())
    meta = json.loads((staging / "release.json").read_bytes())
    assert meta["forecast_ready"] is False
    panel.promote(staging, base, upload=False)
    publish(staging)
    with pytest.raises(NotReady):
        sync(require="forecast")
    ready_src = tmp_path / "ready-src"
    ready_src.mkdir()
    ready_base = publish_base(ready_src, forecast=True, districts=PILOT)
    with pytest.raises(Exception, match="shadow"):
        panel.export(
            tmp_path / "ready-base",
            ready_base,
            archive=object(),
            checkpoint=worker_mocks,
            climate=tmp_path,
            issue_week=_issue(),
        )


def test_closed_retrospective_training_reads_survive_national_live_export(
    tmp_path, paths, worker_mocks
):
    base = publish_base(tmp_path, training=True)
    staging = tmp_path / "with-history"
    staging.mkdir()
    panel.export(staging, base, archive=object(), checkpoint=worker_mocks, climate=tmp_path, issue_week=_issue())
    panel.promote(staging, base, upload=False)
    publish(staging)
    with pytest.raises(NotReady, match="explicit"):
        sync(require="training")
    trained = sync(require="training", replay_mode="closed_retrospective")
    assert "training" in trained.receipt()["ready_for"]
    assert trained.table("training_labels")["cases_total"].to_pylist()[0] == 4
    forecast = sync(require="forecast")
    assert "forecast" in forecast.receipt()["ready_for"]
    assert trained.table("training_labels")["label_status"].to_pylist()[0] == "available"


def test_stale_archive_capture_emits_warning_without_new_timestamp(
    tmp_path, paths, worker_mocks, monkeypatch, capsys
):
    base = publish_base(tmp_path)
    monkeypatch.setattr(
        panel,
        "latest_capture",
        lambda archive, gate: live_capture(actualizacion="2026-12-01"),
    )
    staging = tmp_path / "stale"
    staging.mkdir()
    panel.export(staging, base, archive=object(), checkpoint=worker_mocks, climate=tmp_path, issue_week=_issue())
    events = [json.loads(line.split(" ", 1)[1]) for line in capsys.readouterr().out.splitlines() if line.startswith("DENGUE_EVENT")]
    stale = next(event for event in events if event["state"] == "observatorio-archive-stale")
    assert stale["actualizacion"] == "2026-12-01"
    assert stale["available_at"] == "2026-12-01"
    assert stale["captured_at"] == _stamp().isoformat()
    meta = json.loads((staging / "release.json").read_bytes())
    assert meta["forecast_ready"] is True


def test_republish_without_fingerprint_reaches_published(
    tmp_path, paths, worker_mocks, monkeypatch, capsys
):
    from dengue_panel.manifest import issue_cutoff
    from worker.daily_archive import archive_capture
    from worker.fill import CLIMATE_RULES

    issue = _issue()
    year, week = int(issue[:4]), int(issue[-2:])
    publish_base(tmp_path, forecast=True, districts=NATIONAL)
    # The published pin has no climate fingerprint. The issued week is omitted.
    forecast = tmp_path / "base-staging" / "forecast_inputs.parquet"
    table = pq.read_table(forecast)
    rows = table.to_pylist()
    sample = dict(rows[-1])
    for ubigeo in NATIONAL:
        omitted = dict(sample, ubigeo=ubigeo, epi_year=year, epi_week=week)
        for field in ("tmean", "tmin", "tmax", "humr", "ptot_era5", "era5_resolved_available_at"):
            omitted[field] = None
        omitted["era5_source_hashes"] = []
        rows.append(omitted)
    pq.write_table(
        pa.Table.from_pylist(rows, schema=table.schema), forecast, compression="zstd"
    )
    meta = json.loads((tmp_path / "base-staging" / "release.json").read_text())
    meta["files"]["forecast_inputs.parquet"] = hashlib.sha256(forecast.read_bytes()).hexdigest()
    (tmp_path / "base-staging" / "release.json").write_text(json.dumps(meta))
    previous = publish(tmp_path / "base-staging")

    daily = tmp_path / "daily"
    capture = live_capture(cut=49, actualizacion="2026-12-01")
    capture.update(
        source="observatorio",
        quality_ok=True,
        has_case_class=True,
        fecha_corte="2026-12-12",
        available_at=_stamp().isoformat(),
        captured_at=_stamp().isoformat(),
        roster=NATIONAL,
    )
    capture.pop("digest", None)
    archive_capture(daily, "observatorio", "2026-12-12", "20261216T120000Z", capture)
    monkeypatch.setenv("DENGUE_PANEL_TOKEN", "test")
    monkeypatch.setenv("DENGUE_ARCHIVE_TOKEN", "test")
    monkeypatch.setenv("DENGUE_DAILY_CAPTURES", str(daily))
    monkeypatch.setenv("DENGUE_STATE", str(tmp_path / "panel-state"))
    (tmp_path / "panel-state").mkdir()
    api = SimpleNamespace(repo="archive", api=lambda *a, **k: [], verify_private=lambda: None)
    monkeypatch.setattr(panel, "GitHub", lambda *a, **k: api)
    monkeypatch.setattr(panel, "Checkpoint", lambda *a, **k: worker_mocks)
    monkeypatch.setattr(panel, "Archive", lambda *a, **k: object())
    monkeypatch.setattr(panel.history, "complete", lambda *a, **k: False)

    def filled(rows, roster, weights, cache, before, **kwargs):
        panel.event("climate-fill", filled=len(rows), late_capture=0, skipped_late=0)
        return rows

    monkeypatch.setattr(panel, "fill_recent", filled)
    monkeypatch.setattr(panel, "promote", lambda staging, base, upload=True: publish(staging).pin)
    monkeypatch.setattr(
        panel,
        "sync",
        lambda *a, **k: sync(offline=k.get("offline", False), cache=k.get("cache"), pin=k.get("pin")),
    )

    panel.refresh(tmp_path / "panel-state", tmp_path, datetime.now(UTC_TZ))
    events = [
        json.loads(line.split(" ", 1)[1])
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("DENGUE_EVENT")
    ]
    states = [item["state"] for item in events]
    assert "republish" in states
    assert states.index("climate-fill") < states.index("live-checked") < states.index("published")
    published = next(item for item in events if item["state"] == "published")
    assert published["pin"] != previous.pin
    assert published["issue"] == issue
    assert (tmp_path / "panel-state" / "climate-fingerprint.json").is_file()
    fingerprint = json.loads((tmp_path / "panel-state" / "climate-fingerprint.json").read_text())
    assert fingerprint["rules"] == CLIMATE_RULES
    assert issue_cutoff(issue)


def test_daily_observatorio_without_digest_still_exports(tmp_path, paths, worker_mocks, monkeypatch):
    base = publish_base(tmp_path)
    capture = live_capture(actualizacion="2026-12-16")
    capture.pop("digest")
    capture["available_at"] = _stamp().isoformat()
    capture["source"] = "observatorio"
    monkeypatch.setattr(panel, "latest_capture", lambda archive, gate: capture)
    staging = tmp_path / "no-digest"
    staging.mkdir()
    panel.export(
        staging, base, archive=object(), checkpoint=worker_mocks, climate=tmp_path, issue_week=_issue()
    )
    meta = json.loads((staging / "release.json").read_bytes())
    assert meta["forecast_ready"] is True


def test_publication_held_records_message_and_module(capsys):
    try:
        "2026-12-16".isoformat()
    except AttributeError as exc:
        panel.publication_held(exc)
    held = json.loads(capsys.readouterr().out.split(" ", 1)[1])
    assert held["state"] == "publication-held"
    assert held["error"] == "AttributeError"
    assert held["module"] == "builtins"
    assert "isoformat" in held["message"]
