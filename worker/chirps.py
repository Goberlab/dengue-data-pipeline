"""Archive new CHIRPS v3 prelim/sat and final/sat bytes separately from the ERA5 feed."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path

from dengue_panel.manifest import FeedError, check, json_bytes
from dengue_panel.storage import verify, write, writing

from .weather import event

BASE = "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily"
START = date(2026, 11, 1)
LABELS = {"prelim": "prelim", "final": "sat"}


def listing(stage, year, html):
    pattern = (
        rf'href="(chirps-v3\.0\.{LABELS[stage]}\.({year}\.\d{{2}}\.\d{{2}})\.tif)"'
        r'.*?class="date">([^<]+)'
    )
    rows = re.findall(pattern, html)
    check(rows or year == datetime.now(UTC).year, "Unrecognized CHIRPS directory listing")
    for name, day, version in sorted(rows, reverse=True):
        observed = date.fromisoformat(day.replace(".", "-"))
        if observed >= START:
            yield observed, name, version.strip()


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Goberlab-dengue-data-pipeline/1"})
    return urllib.request.urlopen(req, timeout=90)


def save(root, stage, day, url, version):
    folder = root / stage / day.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    meta = folder / "latest.json"
    if meta.exists():
        previous = json.loads(meta.read_bytes())
        if previous["listing_version"] == version:
            verify(folder / (previous["sha256"] + ".tif"), previous["sha256"], previous["size"])
            return False
    tmp = folder / "capture.part"
    h = hashlib.sha256()
    with get(url) as response, tmp.open("wb") as out:
        size = int(response.headers.get("Content-Length", "0"))
        check(0 < size < 128 * 1024**2, "Unexpected CHIRPS size")
        while b := response.read(1024 * 1024):
            if not out.tell():
                check(b[:4] in (b"II*\x00", b"MM\x00*"), "Invalid TIFF header")
            check(out.tell() + len(b) <= size, "Oversized CHIRPS response")
            h.update(b)
            out.write(b)
        check(out.tell() == size, "Truncated CHIRPS response")
        modified = response.headers.get("Last-Modified")
        etag = response.headers.get("ETag")
        out.flush()
        os.fsync(out.fileno())
    stamp = datetime.now(UTC)
    capture = {
        "observation_date": day.isoformat(),
        "stage": stage + "/sat",
        "url": url,
        "listing_version": version,
        "available_at": stamp.isoformat(),
        "last_modified": modified,
        "etag": etag,
        "sha256": h.hexdigest(),
        "size": size,
    }
    os.replace(tmp, folder / (capture["sha256"] + ".tif"))
    write(root, folder / f"{stamp:%Y%m%dT%H%M%S%fZ}.json", json_bytes(capture))
    write(root, meta, json_bytes(capture))
    event("chirps-captured", stage=stage, date=day.isoformat(), bytes=size)
    return True


def collect(root: Path, stage: str, today: date):
    n = 0
    with writing(root):
        for year in range(today.year, START.year - 1, -1):
            folder = f"{BASE}/{stage}/sat/{year}/"
            try:
                with get(folder) as response:
                    html = response.read(2_000_000).decode()
            except urllib.error.HTTPError as exc:
                if exc.code == 404 and year == today.year:
                    continue
                raise
            for day, name, version in listing(stage, year, html):
                if day >= today:
                    continue
                if save(root, stage, day, folder + name, version):
                    n += 1
                    time.sleep(3)
    return n


def main():
    root = Path(os.environ.get("DENGUE_CHIRPS", "/data/chirps"))
    while True:
        for stage in LABELS:
            try:
                count = collect(root, stage, datetime.now(UTC).date())
                event("chirps-checked", stage=stage, new_days=count)
            except (ValueError, RuntimeError, OSError, FeedError) as exc:
                event("chirps-held", stage=stage, error=type(exc).__name__)
        time.sleep(12 * 3600)


if __name__ == "__main__":
    main()
