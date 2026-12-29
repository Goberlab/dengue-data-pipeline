"""Recent climate fill uses mocked public API responses."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from dengue_panel import FeedError
from dengue_panel.manifest import issue_cutoff
from dengue_panel.publisher import publish
from worker import fill
from worker.fill import fetch_open_meteo, fill_recent, week_from_open_meteo, week_from_power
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
    filled = fill_recent(
        {},
        {"010101", "200101"},
        weights,
        tmp_path / "cache",
        before,
        fetch_meteo=meteo,
        fetch_backup=power,
        captured_at=datetime(2026, 12, 26, 12, tzinfo=UTC),
    )
    assert filled["010101", 2026, 51]["tmean"] == 20.0
    assert filled["010101", 2026, 51]["climate_stage"] == "reanalisis"
    assert filled["010101", 2026, 51]["climate_fill_source"] == "open-meteo"
    assert filled["200101", 2026, 51]["climate_fill_source"] == "nasa-power"
    assert filled["200101", 2026, 51]["ptot_era5"] == 14.0
    assert filled["010101", 2026, 51]["era5_resolved_available_at"] < before
    assert filled["010101", 2026, 51]["climate_late_capture"] is False
    assert week_from_open_meteo(daily, 2026, 51)["humr"] == 80.0
    assert week_from_power(power("200101", 0, 0, start, start, tmp_path), 2026, 51)["tmean"] == 19.0


def test_filled_rows_are_reused_after_a_failed_publish(tmp_path):
    weights = tmp_path / "weights.parquet"
    _weights(weights)
    cache = tmp_path / "cache"
    calls = {"n": 0}

    def meteo(points, begin, end, cache_path):
        calls["n"] += 1
        days = []
        day = begin
        while day <= end:
            days.append(day.isoformat())
            day += timedelta(days=1)
        daily = {
            "time": days,
            "temperature_2m_mean": [20.0] * len(days),
            "temperature_2m_max": [24.0] * len(days),
            "temperature_2m_min": [16.0] * len(days),
            "relative_humidity_2m_mean": [80.0] * len(days),
            "precipitation_sum": [1.5] * len(days),
        }
        return {ubigeo: daily for ubigeo, _, _ in points}

    before = datetime(2026, 12, 28, tzinfo=UTC)
    first = fill_recent(
        {},
        {"010101"},
        weights,
        cache,
        before,
        fetch_meteo=meteo,
        fetch_backup=lambda *args: None,
        captured_at=datetime(2026, 12, 27, 12, tzinfo=UTC),
    )
    filled_keys = [key for key in first if key[0] == "010101"]
    assert filled_keys
    sample = filled_keys[0]
    assert first[sample]["climate_stage"] == "reanalisis"
    assert (cache / "filled-rows.json").is_file()
    assert calls["n"] == 1

    def boom(*args, **kwargs):
        raise AssertionError("cached fill rows must not be requested again")

    second = fill_recent(
        {},
        {"010101"},
        weights,
        cache,
        before,
        fetch_meteo=boom,
        fetch_backup=boom,
        captured_at=datetime(2026, 12, 29, 12, tzinfo=UTC),
    )
    row = second[sample]
    assert row["tmean"] == first[sample]["tmean"]
    assert row["climate_late_capture"] == first[sample]["climate_late_capture"]
    assert row["era5_resolved_available_at"] == first[sample]["era5_resolved_available_at"]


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
        captured_at=datetime(2026, 12, 26, 12, tzinfo=UTC),
    )
    assert filled["010101", 2026, 51]["tmean"] == 18.0


def test_late_fill_of_the_issued_week_enters_live_marked(tmp_path):
    weights = tmp_path / "weights.parquet"
    _weights(weights)
    start = date(2026, 12, 20)
    daily = _daily(start)
    gate = issue_cutoff("2026-W51")
    captured = datetime(2026, 12, 29, 20, 23, tzinfo=UTC)

    def meteo(points, begin, end, cache):
        return {"010101": daily}

    filled = fill_recent(
        {},
        {"010101"},
        weights,
        tmp_path / "cache",
        gate,
        fetch_meteo=meteo,
        fetch_backup=lambda *args: None,
        captured_at=captured,
    )
    row = filled["010101", 2026, 51]
    assert row["tmean"] == 20.0
    assert row["climate_late_capture"] is True
    assert row["era5_resolved_available_at"] == captured


def test_late_fill_of_a_closed_week_keeps_the_real_stamp(tmp_path):
    weights = tmp_path / "weights.parquet"
    _weights(weights)
    # 2026 SE 50 ends Saturday 2026-12-19, before issue week 2026-W51 starts.
    start = date(2026, 12, 13)
    daily = _daily(start)
    gate = issue_cutoff("2026-W51")
    captured = datetime(2026, 12, 29, 20, 23, tzinfo=UTC)

    def meteo(points, begin, end, cache):
        return {"010101": daily}

    filled = fill_recent(
        {},
        {"010101"},
        weights,
        tmp_path / "cache",
        gate,
        fetch_meteo=meteo,
        fetch_backup=lambda *args: None,
        captured_at=captured,
    )
    row = filled["010101", 2026, 50]
    assert row["tmean"] == 20.0
    assert row["climate_late_capture"] is True
    assert row["era5_resolved_available_at"] == captured
    assert ("010101", 2026, 51) not in filled


def test_filled_row_after_issue_cutoff_fails_publication(stage):
    original = publish(stage())
    late = issue_cutoff("2026-W48")

    def stamp_late(tables):
        tables["forecast_inputs"][0]["era5_resolved_available_at"] = late
        tables["forecast_inputs"][0]["climate_stage"] = "reanalisis"

    with pytest.raises(FeedError, match="Invalid value"):
        publish(stage(2, transform=stamp_late))
    assert original.pin


def test_live_late_capture_of_a_closed_week_publishes(stage):
    late = issue_cutoff("2026-W48") + timedelta(days=2)

    def mark_late(tables):
        row = tables["forecast_inputs"][0]
        # Fixture observation week is 2025-W53, closed before issue 2026-W48 starts.
        row["climate_stage"] = "reanalisis"
        row["climate_late_capture"] = True
        row["era5_resolved_available_at"] = late

    published = publish(stage(transform=mark_late))
    assert published.pin


def test_live_late_capture_of_the_issued_week_publishes(stage):
    late = issue_cutoff("2026-W48") + timedelta(days=2)

    def mark_issued_week(tables):
        row = tables["forecast_inputs"][0]
        row["epi_year"] = 2026
        row["epi_week"] = 48
        row["climate_stage"] = "reanalisis"
        row["climate_late_capture"] = True
        row["era5_resolved_available_at"] = late

    published = publish(stage(transform=mark_issued_week))
    assert published.pin


def test_live_late_capture_of_a_future_week_fails(stage):
    late = issue_cutoff("2026-W48") + timedelta(days=2)

    def mark_future_week(tables):
        row = tables["forecast_inputs"][0]
        row["epi_year"] = 2026
        row["epi_week"] = 49
        row["climate_stage"] = "reanalisis"
        row["climate_late_capture"] = True
        row["era5_resolved_available_at"] = late

    with pytest.raises(FeedError, match="Invalid value"):
        publish(stage(transform=mark_future_week))


def test_climate_fill_event_lists_skipped_weeks(tmp_path, monkeypatch):
    weights = tmp_path / "weights.parquet"
    _weights(weights)
    events = []
    monkeypatch.setattr("worker.fill.event", lambda state, **details: events.append((state, details)))

    def meteo(points, begin, end, cache):
        return {}

    def power(ubigeo, lat, lon, begin, end, cache):
        days = [(date(2026, 12, 20) + timedelta(days=i)).strftime("%Y%m%d") for i in range(7)]
        return {
            "T2M": {day: 22.0 for day in days},
            "T2M_MAX": {day: 21.0 for day in days},
            "T2M_MIN": {day: 15.0 for day in days},
            "RH2M": {day: 70.0 for day in days},
            "PRECTOTCORR": {day: 2.0 for day in days},
        }

    fill_recent(
        {},
        {"010101"},
        weights,
        tmp_path / "cache",
        issue_cutoff("2026-W51"),
        fetch_meteo=meteo,
        fetch_backup=power,
        captured_at=datetime(2026, 12, 29, 20, 23, tzinfo=UTC),
    )
    detail = next(item[1] for item in events if item[0] == "climate-fill")
    assert detail["skipped_late_weeks"] == []
    assert {
        "epi_year": 2026,
        "epi_week": 51,
        "start": "2026-12-20",
        "end": "2026-12-26",
    } in detail["skipped_range_weeks"]


def test_training_inputs_reject_late_capture(stage):
    late = issue_cutoff("2026-W48") + timedelta(days=2)

    def mark_training(tables):
        row = tables["training_inputs"][0]
        row["climate_stage"] = "reanalisis"
        row["climate_late_capture"] = True
        row["era5_resolved_available_at"] = late

    with pytest.raises(FeedError, match="Invalid value"):
        publish(stage(training=True, transform=mark_training))


def test_filled_row_before_issue_cutoff_publishes(stage):
    def fill_week(tables):
        row = tables["forecast_inputs"][0]
        row["cases_total"] = None
        row["cases_status"] = "not_covered"
        row["cases_resolved_snapshot_id"] = None
        row["cases_resolved_available_at"] = None
        row["climate_stage"] = "reanalisis"
        row["era5_resolved_available_at"] = issue_cutoff("2026-W48") - timedelta(hours=1)

    published = publish(stage(transform=fill_week))
    assert published.pin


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


def test_open_meteo_retries_retry_after(monkeypatch):
    sleeps = []
    calls = {"n": 0}

    class _Headers(dict):
        def get(self, key, default=None):
            return super().get(key, default)

    def fake_urlopen(request, timeout=0):
        calls["n"] += 1
        if calls["n"] == 1:
            raise HTTPError(
                request.full_url,
                429,
                "Too Many Requests",
                _Headers({"Retry-After": "7"}),
                None,
            )

        class _Response:
            def read(self):
                return b'{"ok": true}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        return _Response()

    monkeypatch.setattr(fill.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(fill.time, "sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(fill.PACER, "wait", lambda locations: None)
    assert fill._get("https://example.test", locations=2) == {"ok": True}
    assert calls["n"] == 2
    assert sleeps == [7]


def test_retry_after_honours_http_date_and_caps_wait(monkeypatch):
    now = datetime(2026, 12, 29, 21, 5, tzinfo=UTC)

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(fill, "datetime", _Clock)
    assert fill._retry_after_seconds("7", 0) == 7
    assert fill._retry_after_seconds("Tue, 29 Dec 2026 21:05:30 GMT", 0) == 30
    assert fill._retry_after_seconds("999", 0) == fill.MAX_SLEEP
    assert fill._retry_after_seconds("Tue, 29 Dec 2026 22:05:00 GMT", 0) == fill.MAX_SLEEP


def test_open_meteo_circuit_falls_back_to_power_for_the_rest_of_the_run(tmp_path, monkeypatch, capsys):
    weights = tmp_path / "weights.parquet"
    _weights(weights)
    calls = {"meteo": 0}

    def always_429(request, timeout=0):
        calls["meteo"] += 1
        raise HTTPError(request.full_url, 429, "Too Many Requests", {"Retry-After": "1"}, None)

    def power(ubigeo, lat, lon, begin, end, cache):
        days = [(date(2026, 12, 13) + timedelta(days=i)).strftime("%Y%m%d") for i in range(7)]
        return {
            "T2M": {day: 19.0 for day in days},
            "T2M_MAX": {day: 23.0 for day in days},
            "T2M_MIN": {day: 15.0 for day in days},
            "RH2M": {day: 70.0 for day in days},
            "PRECTOTCORR": {day: 2.0 for day in days},
        }

    monkeypatch.setattr(fill, "BATCH", 1)
    monkeypatch.setattr(fill, "RETRIES", 2)
    monkeypatch.setattr(fill.urllib.request, "urlopen", always_429)
    monkeypatch.setattr(fill.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(fill.PACER, "wait", lambda locations: None)
    filled = fill_recent(
        {},
        {"010101", "200101"},
        weights,
        tmp_path / "cache",
        issue_cutoff("2026-W51"),
        fetch_backup=power,
        captured_at=datetime(2026, 12, 26, 12, tzinfo=UTC),
    )
    assert calls["meteo"] == 2
    assert filled["010101", 2026, 50]["climate_fill_source"] == "nasa-power"
    assert filled["200101", 2026, 50]["climate_fill_source"] == "nasa-power"
    log = capsys.readouterr().out
    assert "climate-fill-open-meteo-circuit" in log
    assert '"source": "nasa-power"' in log
    assert '"nasa_power":' in log


def test_open_meteo_requests_only_missing_dates(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    start = date(2026, 12, 20)
    end = date(2026, 12, 26)
    for day in (start + timedelta(days=i) for i in range(6)):
        path = cache / "open-meteo" / "010101" / f"{day.isoformat()}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "captured_at": "2026-12-26T12:00:00+00:00",
                    "temperature_2m_mean": 20.0,
                    "temperature_2m_max": 24.0,
                    "temperature_2m_min": 16.0,
                    "precipitation_sum": 1.5,
                    "relative_humidity_2m_mean": 80.0,
                }
            )
        )
    seen = {}

    def fake_get(url, locations=1, meteo=False):
        seen["url"] = url
        seen["locations"] = locations
        return {
            "daily": {
                "time": ["2026-12-26"],
                "temperature_2m_mean": [21.0],
                "temperature_2m_max": [25.0],
                "temperature_2m_min": [17.0],
                "precipitation_sum": [0.4],
                "relative_humidity_2m_mean": [77.0],
            }
        }

    fill.CIRCUIT.reset()
    monkeypatch.setattr(fill, "_get", fake_get)
    monkeypatch.setattr(fill.time, "sleep", lambda seconds: None)
    found = fetch_open_meteo([("010101", -6.2, -77.8)], start, end, cache)
    assert "start_date=2026-12-26" in seen["url"]
    assert "end_date=2026-12-26" in seen["url"]
    assert found["010101"]["temperature_2m_mean"][-1] == 21.0
    assert (cache / "open-meteo" / "010101" / "2026-12-26.json").is_file()


def test_open_meteo_batches_coordinates(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    start = date(2026, 12, 20)
    end = date(2026, 12, 20)
    seen = {}

    def fake_get(url, locations=1, meteo=False):
        seen["url"] = url
        seen["locations"] = locations
        daily = {
            "time": ["2026-12-20"],
            "temperature_2m_mean": [20.0],
            "temperature_2m_max": [24.0],
            "temperature_2m_min": [16.0],
            "precipitation_sum": [1.5],
            "relative_humidity_2m_mean": [80.0],
        }
        return [{"daily": daily}, {"daily": daily}]

    fill.CIRCUIT.reset()
    monkeypatch.setattr(fill, "_get", fake_get)
    monkeypatch.setattr(fill.time, "sleep", lambda seconds: None)
    fetch_open_meteo(
        [("010101", -6.2, -77.8), ("200101", -5.2, -80.6)],
        start,
        end,
        cache,
    )
    assert seen["locations"] == 2
    assert "latitude=-6.2000%2C-5.2000" in seen["url"] or "latitude=-6.2000,-5.2000" in seen["url"]
