"""Recent climate fill uses mocked public API responses."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from worker.fill import fill_recent, week_from_open_meteo, week_from_power
from worker.panel import _forecast_weeks
from worker.precip import locate_day


def _weights(path: Path):
    pq.write_table(
        pa.table(
            {
                "ubigeo": ["010101", "200101"],
                "lat": [-6.2, -5.2],
                "lon": [-77.8, -80.6],
                "w_pop_reassigned": [1.0, 1.0],
            }
        ),
        path,
    )


def _daily(start: date):
    days = [(start + timedelta(days=i)).isoformat() for i in range(7)]
    return {
        "time": days,
        "temperature_2m_mean": [20.0] * 7,
        "temperature_2m_max": [24.0] * 7,
        "temperature_2m_min": [16.0] * 7,
        "relative_humidity_2m_mean": [80.0] * 7,
        "precipitation_sum": [1.5] * 7,
    }


def test_open_meteo_week_and_power_fallback(tmp_path):
    weights = tmp_path / "weights.parquet"
    _weights(weights)
    # 2026 SE 51 ends Saturday 2026-12-26.
    start = date(2026, 12, 20)
    daily = _daily(start)

    def meteo(points, begin, end, cache):
        return {"010101": daily}

    def power(ubigeo, lat, lon, begin, end, cache):
        days = [(start + timedelta(days=i)).strftime("%Y%m%d") for i in range(7)]
        return {
            "T2M": {day: 19.0 for day in days},
            "T2M_MAX": {day: 23.0 for day in days},
            "T2M_MIN": {day: 15.0 for day in days},
            "RH2M": {day: 70.0 for day in days},
            "PRECTOTCORR": {day: 2.0 for day in days},
        }

    before = datetime(2026, 12, 28, tzinfo=UTC)
    filled = fill_recent({}, {"010101", "200101"}, weights, tmp_path / "cache", before, fetch_meteo=meteo, fetch_backup=power)
    assert filled["010101", 2026, 51]["tmean"] == 20.0
    assert filled["010101", 2026, 51]["climate_stage"] == "reanalisis"
    assert filled["010101", 2026, 51]["climate_fill_source"] == "open-meteo"
    assert filled["200101", 2026, 51]["climate_fill_source"] == "nasa-power"
    assert filled["200101", 2026, 51]["ptot_era5"] == 14.0
    assert week_from_open_meteo(daily, 2026, 51)["humr"] == 80.0
    assert week_from_power(power("200101", 0, 0, start, start, tmp_path), 2026, 51)["tmean"] == 19.0


def test_existing_era5_is_not_replaced(tmp_path):
    weights = tmp_path / "weights.parquet"
    _weights(weights)
    existing = {
        ("010101", 2026, 51): {
            "tmean": 18.0,
            "climate_stage": "final",
        }
    }

    def meteo(points, begin, end, cache):
        raise AssertionError("final climate must not be refetched for a covered district")

    filled = fill_recent(
        existing,
        {"010101"},
        weights,
        tmp_path / "cache",
        datetime(2026, 12, 28, tzinfo=UTC),
        fetch_meteo=meteo,
        fetch_backup=lambda *args: None,
    )
    assert filled["010101", 2026, 51]["tmean"] == 18.0


def test_forecast_week_accepts_filled_coverage():
    live = {"cut": (2026, 51)}
    roster = {"010101", "200101"}
    rows = {("010101", 2026, 51): {"tmean": 20.0}, ("200101", 2026, 51): {"tmean": 19.0}}
    cases, era5 = _forecast_weeks("2026-W52", live, rows, roster)
    assert cases == "2026-W51"
    assert era5 == "2026-W51"


def test_locate_day_uses_preliminary_when_final_is_absent(tmp_path):
    day = date(2026, 12, 10)
    folder = tmp_path / "prelim" / day.isoformat()
    folder.mkdir(parents=True)
    (folder / "abc.tif").write_bytes(b"tif")
    (folder / "latest.json").write_text(
        '{"sha256":"abc","available_at":"2026-12-14T00:00:00+00:00","stage":"prelim/sat"}'
    )
    path, info = locate_day(tmp_path, day)
    assert path == folder / "abc.tif"
    assert info["stage"] == "prelim/sat"
