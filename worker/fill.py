"""Fill recent null climate weeks from public reanalysis APIs.

Open-Meteo archive (ERA5) is the first fill. NASA POWER is the fallback.
Daily values are cached per district and date on the panel volume. A fill
keeps the capture time of those cached days. On the live issue, a capture at
or after the cutoff may still fill a completed observation week, including the
issued week; that row keeps the real stamp and sets climate_late_capture.
"""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

import pyarrow.parquet as pq

from dengue_panel.manifest import cutoff

from .archive import weeks
from .weather import event

UA = "Goberlab-dengue-data-pipeline/1"
# Bump when a live fill may keep a week the previous rule omitted.
CLIMATE_RULES = "live-late-fill-v2"
OPEN_METEO = "https://archive-api.open-meteo.com/v1/archive"
POWER = "https://power.larc.nasa.gov/api/temporal/daily/point"
BATCH = 40
# Free Open-Meteo limits are 600 calls/minute. Each coordinate can count as a
# call, so stay under 400 locations per minute and honour Retry-After.
LOCATIONS_PER_MINUTE = 400
PAUSE = 0.35
RETRIES = 6
TIMEOUT = 45
RECENT_DAYS = 70
MAX_SLEEP = 120


def centroids_from_weights(path: Path) -> dict[str, tuple[float, float]]:
    table = pq.read_table(path, columns=["ubigeo", "lat", "lon", "w_pop_reassigned"])
    sums: dict[str, list[float]] = {}
    for ubigeo, lat, lon, weight in zip(
        table["ubigeo"].to_pylist(),
        table["lat"].to_pylist(),
        table["lon"].to_pylist(),
        table["w_pop_reassigned"].to_pylist(),
        strict=True,
    ):
        if weight is None or weight <= 0 or lat is None or lon is None:
            continue
        slot = sums.setdefault(ubigeo, [0.0, 0.0, 0.0])
        slot[0] += float(lat) * float(weight)
        slot[1] += float(lon) * float(weight)
        slot[2] += float(weight)
    return {
        ubigeo: (vals[0] / vals[2], vals[1] / vals[2])
        for ubigeo, vals in sums.items()
        if vals[2] > 0
    }


class _Pacer:
    def __init__(self):
        self.started = time.monotonic()
        self.locations = 0

    def wait(self, locations: int) -> None:
        self.locations += locations
        elapsed = time.monotonic() - self.started
        budget = self.locations / LOCATIONS_PER_MINUTE * 60
        if budget > elapsed:
            time.sleep(budget - elapsed)
        if elapsed >= 60:
            self.started = time.monotonic()
            self.locations = 0


PACER = _Pacer()


class _OpenMeteoCircuit:
    def __init__(self):
        self.open = False

    def reset(self) -> None:
        self.open = False

    def trip(self) -> None:
        if self.open:
            return
        self.open = True
        event("climate-fill-open-meteo-circuit", source="nasa-power")


CIRCUIT = _OpenMeteoCircuit()


def _retry_after_seconds(header: str | None, attempt: int) -> float:
    if header:
        try:
            return min(MAX_SLEEP, max(PAUSE, float(header)))
        except ValueError:
            try:
                when = parsedate_to_datetime(header)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=UTC)
                delay = (when - datetime.now(UTC)).total_seconds()
                return min(MAX_SLEEP, max(PAUSE, delay))
            except (TypeError, ValueError, OverflowError):
                pass
    return min(MAX_SLEEP, PAUSE * (2 ** (attempt + 3)))


def _get(url: str, *, locations: int = 1, meteo: bool = False) -> dict | list:
    if meteo and CIRCUIT.open:
        raise RuntimeError("open-meteo circuit open")
    last = None
    saw_429 = False
    for attempt in range(RETRIES):
        PACER.wait(locations)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code == 429:
                saw_429 = True
            if exc.code not in {429, 500, 502, 503, 504}:
                raise RuntimeError(f"climate fill HTTP {exc.code}") from exc
            time.sleep(_retry_after_seconds(exc.headers.get("Retry-After"), attempt))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last = exc
            time.sleep(_retry_after_seconds(None, attempt))
    if meteo and saw_429:
        CIRCUIT.trip()
    raise RuntimeError(f"climate fill request failed: {last}")


def _day_path(root: Path, source: str, ubigeo: str, day: date) -> Path:
    return root / source / ubigeo / f"{day.isoformat()}.json"


def _window_path(root: Path, source: str, ubigeo: str, start: date, end: date) -> Path:
    return root / source / ubigeo / f"{start.isoformat()}_{end.isoformat()}.json"


def _read_json(path: Path):
    if path.is_file():
        return json.loads(path.read_text())
    return None


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(payload))
    tmp.replace(path)


def _stamp_of(payload, path: Path) -> datetime:
    raw = payload.get("captured_at") if isinstance(payload, dict) else None
    if raw:
        when = datetime.fromisoformat(raw)
        return when if when.tzinfo else when.replace(tzinfo=UTC)
    return datetime.fromtimestamp(path.stat().st_mtime, UTC)


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def _missing_span(have: set[date], start: date, end: date) -> tuple[date, date] | None:
    missing = [day for day in _days(start, end) if day not in have]
    if not missing:
        return None
    return missing[0], missing[-1]


def _legacy_open_meteo(cache: Path, ubigeo: str, day: date):
    folder = cache / "open-meteo" / ubigeo
    if not folder.is_dir():
        return None
    for path in folder.glob("*_*.json"):
        payload = _read_json(path)
        if not isinstance(payload, dict):
            continue
        times = payload.get("time") or []
        if day.isoformat() not in times:
            continue
        index = times.index(day.isoformat())
        values = {
            key: (payload.get(key) or [None] * len(times))[index]
            for key in (
                "temperature_2m_mean",
                "temperature_2m_max",
                "temperature_2m_min",
                "precipitation_sum",
                "relative_humidity_2m_mean",
            )
        }
        return {"captured_at": _stamp_of(payload, path).isoformat(), **values}
    return None


def _legacy_power(cache: Path, ubigeo: str, day: date):
    folder = cache / "power" / ubigeo
    if not folder.is_dir():
        return None
    key = day.strftime("%Y%m%d")
    for path in folder.glob("*_*.json"):
        payload = _read_json(path)
        if not isinstance(payload, dict):
            continue
        values = {}
        for name in ("T2M", "T2M_MAX", "T2M_MIN", "RH2M", "PRECTOTCORR"):
            series = payload.get(name) or {}
            if key not in series:
                values = None
                break
            values[name] = series[key]
        if values is None:
            continue
        return {"captured_at": _stamp_of(payload, path).isoformat(), **values}
    return None


def _read_open_meteo_day(cache: Path, ubigeo: str, day: date):
    path = _day_path(cache, "open-meteo", ubigeo, day)
    payload = _read_json(path)
    if payload is not None:
        return payload, path
    legacy = _legacy_open_meteo(cache, ubigeo, day)
    if legacy is None:
        return None, path
    _write_json(path, legacy)
    return legacy, path


def _read_power_day(cache: Path, ubigeo: str, day: date):
    path = _day_path(cache, "power", ubigeo, day)
    payload = _read_json(path)
    if payload is not None:
        return payload, path
    legacy = _legacy_power(cache, ubigeo, day)
    if legacy is None:
        return None, path
    _write_json(path, legacy)
    return legacy, path


def _open_meteo_daily(cache: Path, ubigeo: str, start: date, end: date) -> tuple[dict, datetime | None]:
    daily = {
        "time": [],
        "temperature_2m_mean": [],
        "temperature_2m_max": [],
        "temperature_2m_min": [],
        "precipitation_sum": [],
        "relative_humidity_2m_mean": [],
    }
    stamps = []
    for day in _days(start, end):
        payload, path = _read_open_meteo_day(cache, ubigeo, day)
        if payload is None:
            return {}, None
        daily["time"].append(day.isoformat())
        for key, values in daily.items():
            if key == "time":
                continue
            values.append(payload.get(key))
        stamps.append(_stamp_of(payload, path))
    return daily, max(stamps) if stamps else None


def _power_params(cache: Path, ubigeo: str, start: date, end: date) -> tuple[dict, datetime | None]:
    params = {name: {} for name in ("T2M", "T2M_MAX", "T2M_MIN", "RH2M", "PRECTOTCORR")}
    stamps = []
    for day in _days(start, end):
        payload, path = _read_power_day(cache, ubigeo, day)
        if payload is None:
            return {}, None
        key = day.strftime("%Y%m%d")
        for name, series in params.items():
            series[key] = payload.get(name)
        stamps.append(_stamp_of(payload, path))
    return params, max(stamps) if stamps else None


def fetch_open_meteo(points: list[tuple[str, float, float]], start: date, end: date, cache: Path) -> dict:
    found = {}
    missing = []
    for ubigeo, lat, lon in points:
        have = {
            day
            for day in _days(start, end)
            if _read_open_meteo_day(cache, ubigeo, day)[0] is not None
        }
        span = _missing_span(have, start, end)
        if span is None:
            daily, _stamp = _open_meteo_daily(cache, ubigeo, start, end)
            found[ubigeo] = daily
        else:
            missing.append((ubigeo, lat, lon, span[0], span[1]))
    captured_at = datetime.now(UTC).isoformat()
    for offset in range(0, len(missing), BATCH):
        if CIRCUIT.open:
            break
        chunk = missing[offset : offset + BATCH]
        begin = min(item[3] for item in chunk)
        stop = max(item[4] for item in chunk)
        query = urllib.parse.urlencode(
            {
                "latitude": ",".join(f"{lat:.4f}" for _, lat, _, _, _ in chunk),
                "longitude": ",".join(f"{lon:.4f}" for _, _, lon, _, _ in chunk),
                "start_date": begin.isoformat(),
                "end_date": stop.isoformat(),
                "daily": "temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum,relative_humidity_2m_mean",
                "timezone": "America/Lima",
            }
        )
        try:
            payload = _get(f"{OPEN_METEO}?{query}", locations=len(chunk), meteo=True)
        except RuntimeError:
            if CIRCUIT.open:
                break
            raise
        rows = payload if isinstance(payload, list) else [payload]
        for (ubigeo, _, _, _, _), row in zip(chunk, rows, strict=True):
            daily = row.get("daily") or {}
            times = daily.get("time") or []
            for index, stamp in enumerate(times):
                day = date.fromisoformat(stamp)
                record = {"captured_at": captured_at}
                for key in (
                    "temperature_2m_mean",
                    "temperature_2m_max",
                    "temperature_2m_min",
                    "precipitation_sum",
                    "relative_humidity_2m_mean",
                ):
                    values = daily.get(key) or []
                    record[key] = values[index] if index < len(values) else None
                _write_json(_day_path(cache, "open-meteo", ubigeo, day), record)
            assembled, _stamp = _open_meteo_daily(cache, ubigeo, start, end)
            found[ubigeo] = assembled
        time.sleep(PAUSE)
    for ubigeo, _, _ in points:
        if ubigeo not in found:
            daily, _stamp = _open_meteo_daily(cache, ubigeo, start, end)
            found[ubigeo] = daily
    return found


def fetch_power(ubigeo: str, lat: float, lon: float, start: date, end: date, cache: Path) -> dict | None:
    have = {
        day for day in _days(start, end) if _read_power_day(cache, ubigeo, day)[0] is not None
    }
    span = _missing_span(have, start, end)
    if span is not None:
        query = urllib.parse.urlencode(
            {
                "parameters": "T2M,T2M_MAX,T2M_MIN,RH2M,PRECTOTCORR",
                "community": "AG",
                "longitude": f"{lon:.4f}",
                "latitude": f"{lat:.4f}",
                "start": span[0].strftime("%Y%m%d"),
                "end": span[1].strftime("%Y%m%d"),
                "format": "JSON",
            }
        )
        try:
            payload = _get(f"{POWER}?{query}")
        except RuntimeError:
            params, _stamp = _power_params(cache, ubigeo, start, end)
            return params or None
        series = ((payload or {}).get("properties") or {}).get("parameter") or {}
        captured_at = datetime.now(UTC).isoformat()
        days = set()
        for name in ("T2M", "T2M_MAX", "T2M_MIN", "RH2M", "PRECTOTCORR"):
            days.update((series.get(name) or {}).keys())
        for key in days:
            day = datetime.strptime(key, "%Y%m%d").date()
            _write_json(
                _day_path(cache, "power", ubigeo, day),
                {
                    "captured_at": captured_at,
                    "T2M": (series.get("T2M") or {}).get(key),
                    "T2M_MAX": (series.get("T2M_MAX") or {}).get(key),
                    "T2M_MIN": (series.get("T2M_MIN") or {}).get(key),
                    "RH2M": (series.get("RH2M") or {}).get(key),
                    "PRECTOTCORR": (series.get("PRECTOTCORR") or {}).get(key),
                },
            )
        time.sleep(PAUSE)
    params, _stamp = _power_params(cache, ubigeo, start, end)
    return params or None


def _week_labels(weeks_seen: set[tuple[int, int]]) -> list[dict]:
    labels = []
    for year, week in sorted(weeks_seen):
        start, end = _week_bounds(year, week)
        labels.append(
            {
                "epi_year": year,
                "epi_week": week,
                "start": start.isoformat(),
                "end": end.isoformat(),
            }
        )
    return labels


def _week_bounds(year: int, week: int) -> tuple[date, date]:
    stop = cutoff(year, week).date()
    start = stop - timedelta(days=7)
    return start, stop - timedelta(days=1)


def _mean(values):
    nums = [float(v) for v in values if v is not None]
    if len(nums) != 7:
        return None
    return sum(nums) / 7


def _sum(values):
    nums = [float(v) for v in values if v is not None]
    if len(nums) != 7:
        return None
    return max(0.0, sum(nums))


def week_from_open_meteo(daily: dict, year: int, week: int) -> dict | None:
    start, _end = _week_bounds(year, week)
    days = [start + timedelta(days=i) for i in range(7)]
    index = {day: i for i, day in enumerate(daily.get("time") or [])}
    if any(day.isoformat() not in index for day in days):
        return None
    pick = lambda key: [daily.get(key, [None] * len(index))[index[day.isoformat()]] for day in days]
    tmean = _mean(pick("temperature_2m_mean"))
    tmax = _mean(pick("temperature_2m_max"))
    tmin = _mean(pick("temperature_2m_min"))
    humr = _mean(pick("relative_humidity_2m_mean"))
    rain = _sum(pick("precipitation_sum"))
    if None in (tmean, tmax, tmin, humr, rain):
        return None
    return {"tmean": tmean, "tmax": tmax, "tmin": tmin, "humr": humr, "ptot_era5": rain}


def week_from_power(params: dict, year: int, week: int) -> dict | None:
    start, _end = _week_bounds(year, week)
    days = [(start + timedelta(days=i)).strftime("%Y%m%d") for i in range(7)]

    def series(name):
        values = params.get(name) or {}
        out = []
        for day in days:
            value = values.get(day)
            if value is None or float(value) <= -900:
                return None
            out.append(float(value))
        return out

    tmean, tmax, tmin, humr, rain = (series(name) for name in ("T2M", "T2M_MAX", "T2M_MIN", "RH2M", "PRECTOTCORR"))
    if None in (tmean, tmax, tmin, humr, rain):
        return None
    return {
        "tmean": sum(tmean) / 7,
        "tmax": sum(tmax) / 7,
        "tmin": sum(tmin) / 7,
        "humr": sum(humr) / 7,
        "ptot_era5": max(0.0, sum(rain)),
    }


def _usable(measures: dict) -> bool:
    tmean, tmin, tmax, humr, rain = (
        measures["tmean"],
        measures["tmin"],
        measures["tmax"],
        measures["humr"],
        measures["ptot_era5"],
    )
    return (
        tmin <= tmean <= tmax
        and 0 <= humr <= 100
        and rain >= 0
        and all(math.isfinite(value) for value in (tmean, tmin, tmax, humr, rain))
    )


def _week_stamp(cache: Path, source: str, ubigeo: str, year: int, week: int) -> datetime | None:
    start, end = _week_bounds(year, week)
    stamps = []
    reader = _read_open_meteo_day if source == "open-meteo" else _read_power_day
    for day in _days(start, end):
        payload, path = reader(cache, ubigeo, day)
        if payload is None:
            return None
        stamps.append(_stamp_of(payload, path))
    return max(stamps) if stamps else None


def _rows_path(cache: Path) -> Path:
    return cache / "filled-rows.json"


def _restore_filled_rows(filled: dict, cache: Path, before: datetime) -> dict:
    """Reuse week rows already written for this climate-rule fingerprint."""
    path = _rows_path(cache)
    if not path.is_file():
        return filled
    payload = json.loads(path.read_text())
    if payload.get("rules") != CLIMATE_RULES:
        return filled
    restored = dict(filled)
    for key, row in (payload.get("rows") or {}).items():
        ubigeo, year, week = key.split("|")
        slot = (ubigeo, int(year), int(week))
        if slot in restored:
            continue
        stamp = datetime.fromisoformat(row["era5_resolved_available_at"])
        late = stamp >= before
        if late and cutoff(int(year), int(week)) > before:
            continue
        restored[slot] = {
            **row,
            "era5_resolved_available_at": stamp,
            "climate_late_capture": late,
        }
    return restored


def _store_filled_rows(filled: dict, cache: Path) -> None:
    rows = {}
    for (ubigeo, year, week), row in filled.items():
        if row.get("climate_stage") != "reanalisis":
            continue
        stamp = row["era5_resolved_available_at"]
        rows[f"{ubigeo}|{year}|{week}"] = {
            **row,
            "era5_resolved_available_at": stamp.isoformat() if isinstance(stamp, datetime) else stamp,
        }
    cache.mkdir(parents=True, exist_ok=True)
    path = _rows_path(cache)
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps({"rules": CLIMATE_RULES, "rows": rows}, sort_keys=True) + "\n")
    tmp.replace(path)


def fill_recent(
    climate_rows: dict,
    roster: set[str],
    weights_path: Path | None,
    cache: Path,
    before: datetime,
    *,
    fetch_meteo=fetch_open_meteo,
    fetch_backup=fetch_power,
    captured_at: datetime | None = None,
) -> dict:
    """Return climate rows with recent null weeks filled. Existing values stay.

    ``before`` is the issue cutoff. A capture before that instant is a normal
    fill. On this live export, a later capture may still fill any observation
    week whose cutoff is at or before ``before``, including the issued week.
    That row keeps the real capture time and sets ``climate_late_capture``.
    A week whose cutoff is after ``before`` is never requested.
    """
    if weights_path is None or not weights_path.is_file() or not roster:
        return climate_rows
    try:
        centroids = centroids_from_weights(weights_path)
    except Exception as exc:  # noqa: BLE001 - a missing weight table leaves climate unchanged
        event("climate-fill-centroids-failed", error=type(exc).__name__)
        return climate_rows
    CIRCUIT.reset()
    filled = dict(climate_rows)
    filled = _restore_filled_rows(filled, cache, before)
    horizon = before.date() - timedelta(days=RECENT_DAYS)
    needed = []
    for year in range(2026, before.year + 1):
        for week in range(1, weeks(year) + 1):
            stop = cutoff(year, week)
            if stop > before or stop.date() < horizon:
                continue
            for ubigeo in roster:
                if (ubigeo, year, week) not in filled and ubigeo in centroids:
                    needed.append((ubigeo, year, week))
    if not needed:
        return filled
    start = min(_week_bounds(year, week)[0] for _, year, week in needed)
    end = max(_week_bounds(year, week)[1] for _, year, week in needed)
    points = [(ubigeo, *centroids[ubigeo]) for ubigeo in sorted({u for u, _, _ in needed})]
    meteo = {}
    try:
        meteo = fetch_meteo(points, start, end, cache)
    except Exception as exc:  # noqa: BLE001 - leave the week null if the public API fails
        event("climate-fill-open-meteo-failed", error=type(exc).__name__, message=str(exc))
    fallback_stamp = captured_at or datetime.now(UTC)
    filled_n = 0
    late_n = 0
    skipped_late = 0
    skipped_range = 0
    skipped_late_weeks = set()
    skipped_range_weeks = set()
    sources = {"open-meteo": 0, "nasa-power": 0}
    for ubigeo, year, week in needed:
        measures = week_from_open_meteo(meteo.get(ubigeo) or {}, year, week)
        source = "open-meteo"
        stamp = _week_stamp(cache, "open-meteo", ubigeo, year, week) or fallback_stamp
        if measures is None and ubigeo in centroids:
            lat, lon = centroids[ubigeo]
            backup = fetch_backup(ubigeo, lat, lon, start, end, cache)
            measures = week_from_power(backup or {}, year, week)
            source = "nasa-power"
            stamp = _week_stamp(cache, "power", ubigeo, year, week) or fallback_stamp
        if measures is None:
            continue
        if not _usable(measures):
            skipped_range += 1
            skipped_range_weeks.add((year, week))
            continue
        late = stamp >= before
        if late and cutoff(year, week) > before:
            skipped_late += 1
            skipped_late_weeks.add((year, week))
            continue
        filled[ubigeo, year, week] = {
            **measures,
            "era5_resolved_available_at": stamp,
            "era5_source_hashes": [],
            "climate_stage": "reanalisis",
            "climate_fill_source": source,
            "climate_late_capture": late,
        }
        filled_n += 1
        late_n += int(late)
        sources[source] += 1
    event(
        "climate-fill",
        requested=len(needed),
        filled=filled_n,
        late_capture=late_n,
        open_meteo=sources["open-meteo"],
        nasa_power=sources["nasa-power"],
        skipped_late=skipped_late,
        skipped_range=skipped_range,
        skipped_late_weeks=_week_labels(skipped_late_weeks),
        skipped_range_weeks=_week_labels(skipped_range_weeks),
        start=start.isoformat(),
        end=end.isoformat(),
    )
    _store_filled_rows(filled, cache)
    return filled
