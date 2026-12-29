"""Fill recent null climate weeks from public reanalysis APIs.

Open-Meteo archive (ERA5) is the first fill. NASA POWER is the fallback.
Responses are cached on the panel volume so a repeated export does not refetch.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow.parquet as pq

from dengue_panel.manifest import cutoff

from .archive import weeks
from .weather import event

UA = "Goberlab-dengue-data-pipeline/1"
OPEN_METEO = "https://archive-api.open-meteo.com/v1/archive"
POWER = "https://power.larc.nasa.gov/api/temporal/daily/point"
BATCH = 40
PAUSE = 0.35
RETRIES = 4
TIMEOUT = 45
RECENT_DAYS = 70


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


def _get(url: str) -> dict | list:
    last = None
    for attempt in range(RETRIES):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                return json.loads(response.read().decode())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last = exc
            time.sleep(PAUSE * (2**attempt))
    raise RuntimeError(f"climate fill request failed: {last}")


def _cache_path(root: Path, source: str, ubigeo: str, start: date, end: date) -> Path:
    return root / source / ubigeo / f"{start.isoformat()}_{end.isoformat()}.json"


def _read_cache(path: Path):
    if path.is_file():
        return json.loads(path.read_text())
    return None


def _write_cache(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(payload))
    tmp.replace(path)


def fetch_open_meteo(points: list[tuple[str, float, float]], start: date, end: date, cache: Path) -> dict:
    found = {}
    missing = []
    for ubigeo, lat, lon in points:
        cached = _read_cache(_cache_path(cache, "open-meteo", ubigeo, start, end))
        if cached is not None:
            found[ubigeo] = cached
        else:
            missing.append((ubigeo, lat, lon))
    for offset in range(0, len(missing), BATCH):
        chunk = missing[offset : offset + BATCH]
        query = urllib.parse.urlencode(
            {
                "latitude": ",".join(f"{lat:.4f}" for _, lat, _ in chunk),
                "longitude": ",".join(f"{lon:.4f}" for _, _, lon in chunk),
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "daily": "temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum,relative_humidity_2m_mean",
                "timezone": "America/Lima",
            }
        )
        payload = _get(f"{OPEN_METEO}?{query}")
        rows = payload if isinstance(payload, list) else [payload]
        for (ubigeo, _, _), row in zip(chunk, rows, strict=True):
            daily = row.get("daily") or {}
            _write_cache(_cache_path(cache, "open-meteo", ubigeo, start, end), daily)
            found[ubigeo] = daily
        time.sleep(PAUSE)
    return found


def fetch_power(ubigeo: str, lat: float, lon: float, start: date, end: date, cache: Path) -> dict | None:
    path = _cache_path(cache, "power", ubigeo, start, end)
    cached = _read_cache(path)
    if cached is not None:
        return cached
    query = urllib.parse.urlencode(
        {
            "parameters": "T2M,T2M_MAX,T2M_MIN,RH2M,PRECTOTCORR",
            "community": "AG",
            "longitude": f"{lon:.4f}",
            "latitude": f"{lat:.4f}",
            "start": start.strftime("%Y%m%d"),
            "end": end.strftime("%Y%m%d"),
            "format": "JSON",
        }
    )
    try:
        payload = _get(f"{POWER}?{query}")
    except RuntimeError:
        return None
    params = ((payload or {}).get("properties") or {}).get("parameter") or {}
    _write_cache(path, params)
    time.sleep(PAUSE)
    return params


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
    start, end = _week_bounds(year, week)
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


def fill_recent(
    climate_rows: dict,
    roster: set[str],
    weights_path: Path | None,
    cache: Path,
    before: datetime,
    *,
    fetch_meteo=fetch_open_meteo,
    fetch_backup=fetch_power,
) -> dict:
    """Return climate rows with recent null weeks filled. Existing values stay."""
    if weights_path is None or not weights_path.is_file() or not roster:
        return climate_rows
    try:
        centroids = centroids_from_weights(weights_path)
    except Exception as exc:  # noqa: BLE001 - a missing weight table leaves climate unchanged
        event("climate-fill-centroids-failed", error=type(exc).__name__)
        return climate_rows
    filled = dict(climate_rows)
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
    stamp = datetime.now(UTC)
    filled_n = 0
    for ubigeo, year, week in needed:
        measures = week_from_open_meteo(meteo.get(ubigeo) or {}, year, week)
        source = "open-meteo"
        if measures is None and ubigeo in centroids:
            lat, lon = centroids[ubigeo]
            backup = fetch_backup(ubigeo, lat, lon, start, end, cache)
            measures = week_from_power(backup or {}, year, week)
            source = "nasa-power"
        if measures is None:
            continue
        filled[ubigeo, year, week] = {
            **measures,
            "era5_resolved_available_at": stamp,
            "era5_source_hashes": [],
            "climate_stage": "reanalisis",
            "climate_fill_source": source,
        }
        filled_n += 1
    event("climate-fill", requested=len(needed), filled=filled_n, start=start.isoformat(), end=end.isoformat())
    return filled
