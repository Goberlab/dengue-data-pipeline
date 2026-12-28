"""Single, resumable ERA5-Land submitter. The archive and consumer never need the CDS key."""

from __future__ import annotations

import calendar
import fcntl
import hashlib
import json
import os
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from dengue_panel.manifest import check, json_bytes
from dengue_panel.storage import write

DATASET = "reanalysis-era5-land"
SEEDED = {"2023-03", "2024-07"}  # pilot-inputs-2026-12, verified independently on read
START = date(2022, 8, 1)
VARIABLES = ["2m_temperature", "2m_dewpoint_temperature", "total_precipitation"]
PILOT_AREA = [-3.2, -81.5, -7.4, -78.8]
# North, west, south, east. Covers every Peruvian district on the 0.1° ERA5-Land grid.
NATIONAL_AREA = [0.0, -81.6, -18.5, -68.6]
NATIONAL_START = date(2023, 1, 1)


def event(state, **details):
    print("DENGUE_EVENT", json.dumps(dict(state=state, **details)), flush=True)


def work(today: date, start: date = START, seeded: set[str] | None = None):
    """Weekly refresh, then the training window, then the remaining months."""
    # A completed Sunday to Saturday week plus an extra UTC day for Lima rain.
    last = today - timedelta(days=7)
    last -= timedelta(days=last.isoweekday() % 7)
    skip = SEEDED if seeded is None else seeded
    months = {}
    for y in range(start.year, last.year + 1):
        for m in range(1, 13):
            begin = date(y, m, 1)
            month = begin.strftime("%Y-%m")
            if not start <= begin <= last or month in skip:
                continue
            through = min(last, date(y, m, calendar.monthrange(y, m)[1]))
            months[month] = through.day
    # Give the newest completed week priority over the historical queue.
    newest = sorted(months, reverse=True)[:2]
    for month in dict.fromkeys([*newest, *months]):
        yield month, months[month]


def request(month, days, area=None):
    return {
        "variable": VARIABLES,
        "year": month[:4],
        "month": month[-2:],
        "day": [f"{i:02}" for i in range(1, days + 1)],
        "time": [f"{h:02}:00" for h in range(24)],
        "data_format": "netcdf",
        "download_format": "unarchived",
        "area": list(PILOT_AREA if area is None else area),
    }


def grid_axes(area):
    import numpy as np

    north, west, south, east = area
    lats = np.round(np.arange(north, south - 0.01, -0.1), 10)
    lons = np.round(np.arange(west, east + 0.01, 0.1), 10)
    return lats, lons


def validate_month(path: Path, month: str, days: int, area=None):
    import netCDF4
    import numpy as np

    first = datetime.fromisoformat(month + "-01T00:00:00+00:00")
    times = int(first.timestamp()) + np.arange(days * 24, dtype=np.int64) * 3600
    expected = [area] if area is not None else [PILOT_AREA, NATIONAL_AREA]
    with netCDF4.Dataset(path) as ds:
        check(
            ds["valid_time"].units == "seconds since 1970-01-01"
            and np.array_equal(ds["valid_time"][:], times),
            "Missing or duplicated weather hours",
        )
        matched = None
        for candidate in expected:
            lats, lons = grid_axes(candidate)
            if np.allclose(ds["latitude"][:], lats) and np.allclose(ds["longitude"][:], lons):
                matched = (len(lats), len(lons))
                break
        check(matched is not None, "Grid mismatch")
        for name, unit in (("t2m", "K"), ("d2m", "K"), ("tp", "m")):
            var = ds[name]
            check(
                var.shape == (len(times), *matched) and var.units == unit, "Invalid weather variables"
            )
            values = var[:].filled(np.nan)
            check(np.isfinite(values).any(axis=(1, 2)).all(), "Weather hour has no values")


def sha(path: Path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def next_request(root: Path, today: date, start: date = START, seeded: set[str] | None = None):
    for month, days in work(today, start=start, seeded=seeded):
        path = root / f"{month}-{days:02}.json"
        if not path.exists():
            return {"month": month, "days": days}
        meta = json.loads(path.read_bytes())
        check(
            meta["month"] == month
            and meta["days"] == days
            and sha(path.with_suffix(".nc")) == meta["sha256"],
            "Damaged climate archive",
        )


def step(client, root: Path, today: date, *, area=None, start: date = START, seeded=None):
    """Keep a durable marker across submission and a job ID across restarts."""
    state = root / "pending.json"
    area = PILOT_AREA if area is None else area
    if state.exists():
        item = json.loads(state.read_bytes())
        check("id" in item, "Ambiguous submission. Inspect CDS before resuming.")
    else:
        item = next_request(root, today, start=start, seeded=seeded)
        if not item:
            return "current"
        if client.get_jobs(status=["accepted", "running"]).request_ids:
            return "other-job"
        month, days = item["month"], item["days"]
        item["request"] = request(month, days, area=area)
        write(root, state, json_bytes(item))
        remote = client.submit(DATASET, item["request"])
        item["id"] = remote.request_id
        write(root, state, json_bytes(item))
        event("weather-submitted", month=month, days=days)
        return "submitted"
    month, days = item["month"], item["days"]
    target = root / f"{month}-{days:02}.nc"
    control = target.with_suffix(".json")
    if control.exists() and target.exists():
        record = json.loads(control.read_bytes())
        check(
            sha(target) == record["sha256"] and record["id"] == item["id"],
            "Weather object conflict",
        )
        state.unlink()
        return "complete"
    remote = client.get_remote(item["id"])
    status = remote.status
    if status in ("running", "accepted"):
        return status
    check(status == "successful", f"CDS request did not complete ({status})")
    if not target.exists():
        part = target.with_suffix(".nc.part")
        part.unlink(missing_ok=True)
        remote.download(str(part))
        validate_month(part, month, days, area=area)
        with part.open("r+b") as f:
            os.fsync(f.fileno())
        os.replace(part, target)
    validate_month(target, month, days, area=area)
    item["available_at"] = datetime.now(UTC).isoformat()
    item["sha256"] = sha(target)
    write(root, control, json_bytes(item))
    state.unlink()
    event(
        "weather-completed",
        month=month,
        days=days,
        bytes=target.stat().st_size,
        sha256=item["sha256"],
        hours=days * 24,
    )
    return "complete"


def main():
    from ecmwf.datastores import Client

    root = Path(os.environ.get("DENGUE_WEATHER", "/data/weather"))
    root.mkdir(exist_ok=True, parents=True)
    with (root / ".submitter").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        (root / ".dengue-incoming").unlink(missing_ok=True)
        key = os.environ.get("DENGUE_CDS_KEY")
        check(bool(key), "Missing DENGUE_CDS_KEY")
        client = Client(
            url="https://cds.climate.copernicus.eu/api",
            key=key,
            progress=False,
            maximum_tries=1,
            timeout=120,
            log_callback=lambda *a, **kw: None,
        )
        previous = None
        while True:
            if (root / "HOLD").exists():
                if previous != "held":
                    event("weather-held", error="Operator review required")
                if "--once" in sys.argv:
                    return 1
                previous = "held"
                time.sleep(300)
                continue
            try:
                national = root / "national"
                national.mkdir(exist_ok=True)
                # One CDS request at a time. National live coverage takes priority
                # over the remaining pilot queue used by the training checkpoint.
                state = step(
                    client,
                    national,
                    datetime.now(UTC).date(),
                    area=NATIONAL_AREA,
                    start=NATIONAL_START,
                    seeded=set(),
                )
                if state == "current":
                    state = step(client, root, datetime.now(UTC).date())
            except Exception as exc:  # noqa: BLE001 - never log a provider's signed download URL
                # The submit marker prevents an ambiguous POST from ever being repeated.
                code = getattr(getattr(exc, "response", None), "status_code", None)
                event("weather-held", error=type(exc).__name__, http_status=code)
                if code in (401, 403, 429) or type(exc).__name__ == "FeedError":
                    write(
                        root,
                        root / "HOLD",
                        json_bytes({"error": type(exc).__name__, "status": code}),
                    )
                    continue
                state = "retry"
            if state != previous:
                event("weather-queue", status=state)
                previous = state
            if "--once" in sys.argv:
                return 0
            time.sleep({"current": 3600, "retry": 300, "complete": 10}.get(state, 60))


if __name__ == "__main__":
    raise SystemExit(main())
