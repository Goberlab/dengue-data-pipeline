"""Read the private archive and deliver weekly pilot observations in shadow."""

from __future__ import annotations

import hashlib
import os
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from dengue_panel import Build, storage, sync
from dengue_panel.github import ARCHIVE_REPO, FEED_URL, GitHub, distribute
from dengue_panel.manifest import check, cutoff, issue_cutoff, json_bytes
from dengue_panel.publisher import publish
from dengue_panel.validation import INPUT, POPULATION, WEATHER

from .archive import CLOSED_YEAR, WEIGHTS, Archive, latest_capture, weeks
from .climate import observations
from .weather import event, sha

HISTORY_START = 2023
FIRST_LIVE = CLOSED_YEAR + 1
# This pilot uses 2026 projections and a closed 2025 baseline. A later closure
# needs a reviewed rollover before it can replace either source.
VERSION = "pilot-shadow-v1"


def issue_at(instant: datetime) -> str:
    for year in (instant.year, instant.year - 1):
        for number in range(weeks(year), 0, -1):
            if cutoff(year, number) <= instant:
                return f"{year}-W{number:02}"
    raise ValueError("No eligible MINSA issue week")


def export(folder: Path, base: Build, archive: Archive, climate: Path, issue_week: str):
    """Stitch a new issue from reviewed input formats. Never mark a shadow export ready."""
    check(
        not base.release.forecast_ready and base.release.training_mode is None,
        "Do not replace an approved build with a shadow export",
    )
    check(base.issue_week <= issue_week, "Refusing a previous issue")
    gate = issue_cutoff(issue_week)
    year, week = int(issue_week[:4]), int(issue_week[-2:])
    check(year in (2026, 2027), "Review pilot calendar rollover before extending the feed")
    s = {"issue_epi_year": year, "issue_epi_week": week}
    candidates = [
        dict(row, **s)
        for row in base.table("population").to_pylist()
        if row["issue_epi_year"] == int(base.issue_week[:4])
        and row["issue_epi_week"] == int(base.issue_week[-2:])
        and row["available_at"] < gate
    ]
    roster = {p["ubigeo"] for p in candidates}
    check(len(roster) == 116, "Incomplete projection roster")
    live = latest_capture(archive, gate, roster)
    climate_rows, climate_stamps = observations(archive, climate, gate, roster)
    baseline = {}
    for b in base.batches("forecast_inputs"):
        for r in b.to_pylist():
            if r["epi_year"] <= CLOSED_YEAR:
                key = (r["ubigeo"], r["epi_year"], r["epi_week"])
                check(key not in baseline, "Duplicate historical observation")
                baseline[key] = {k: v for k, v in r.items() if k.startswith("cases_")}
    files = {}

    def save(name, rows, schema):
        path = folder / (name + ".parquet")
        pq.write_table(
            pa.Table.from_pylist(rows, schema=pa.schema(schema)), path, compression="zstd"
        )
        files[path.name] = sha(path)

    save("population", candidates, POPULATION)
    count = 0
    for y in range(HISTORY_START, year + 1):
        batch = []
        for w in range(1, (week if y == year else weeks(y)) + 1):
            for u in sorted(roster):
                k = u, y, w
                if y < FIRST_LIVE:
                    check(k in baseline, "Historical input gap")
                    case = baseline[k]
                else:
                    pair = live["values"].get(k)
                    # No inferred zeros until the initial coverage reviews clear.
                    total = sum(pair) if pair is not None else None
                    case = {
                        "cases_total": total if total else None,
                        "cases_status": (
                            "not_covered" if pair is None else "recorded" if total else "held"
                        ),
                        "cases_resolved_snapshot_id": live["id"] if pair is not None else None,
                        "cases_resolved_available_at": live["available_at"]
                        if pair is not None
                        else None,
                    }
                wx = climate_rows.get(k)
                count += int(wx is not None)
                batch.append(
                    {
                        **s,
                        "ubigeo": u,
                        "epi_year": y,
                        "epi_week": w,
                        **case,
                        **(wx or dict.fromkeys(WEATHER)),
                    }
                )
        save(f"forecast_inputs--{y}", batch, dict(INPUT, era5_source_hashes=pa.list_(pa.string())))
    evidence = {
        "version": VERSION,
        "issue_week": issue_week,
        "observatorio": live["digest"],
        "weights": WEIGHTS,
        "weather": climate_stamps,
        "exports": files,
    }
    panel_pin = hashlib.sha256(json_bytes(evidence)).hexdigest()
    metadata = {
        "schema_version": 1,
        "panel_pin": panel_pin,
        "issue_week": issue_week,
        "files": files,
        "forecast_ready": False,
        "training_mode": None,
    }
    (folder / "release.json").write_bytes(json_bytes(metadata))
    event(
        "shadow-checked",
        issue=issue_week,
        cut=live["cut"],
        weather_rows=count,
        districts=len(roster),
        available_at=live["available_at"].isoformat(),
    )
    return panel_pin


def promote(staging: Path, base: Build, *, upload=True):
    """A failed push leaves the consumer cache on the last published pin."""
    with tempfile.TemporaryDirectory(dir=staging) as tmp:
        target = Path(tmp)
        with storage.writing(target):
            storage.finish(target, base.release, latest=True)
        result = publish(staging, feed=target)
        check(result.release.previous == base.pin or result.pin == base.pin, "Unexpected parent")
        if upload and result.pin != base.pin:
            distribute(target, result.pin)
        return result.pin


def refresh(root: Path, climate: Path, now: datetime):
    check(bool(os.environ.get("DENGUE_PANEL_TOKEN")), "Missing worker distribution credential")
    cache = root / "cache"
    base = sync(FEED_URL, cache=cache)
    offline = sync(offline=True, cache=cache, pin=base.pin)
    check(offline.pin == base.pin, "Offline verification failed")
    if base.changed:
        event(
            "remote-read",
            pin=base.pin,
            issue=base.issue_week,
            files=base.files_copied,
            offline=True,
            ready_for=base.receipt()["ready_for"],
        )
    credential = os.environ.get("DENGUE_ARCHIVE_TOKEN")
    if not credential:
        event("archive-access-pending", pin=base.pin)
        return
    issue = issue_at(now)
    check(base.issue_week <= issue, "Feed ahead of the current issue")
    if base.issue_week == issue:
        event("up-to-date", issue=issue, pin=base.pin)
        return
    archive = Archive(root / "archive", GitHub(ARCHIVE_REPO, credential))
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staging = Path(tmp)
        export(staging, base, archive, climate, issue)
        pin = promote(staging, base)
    installed = sync(FEED_URL, cache=cache)
    check(installed.pin == pin, "New release not visible to independent fetch")
    event("published", issue=issue, pin=pin, ready_for=installed.receipt()["ready_for"])


def main():
    root = Path(os.environ.get("DENGUE_STATE", "/data/panel"))
    climate = Path(os.environ.get("DENGUE_WEATHER", "/data/weather"))
    root.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            with storage.writing(root):
                refresh(root, climate, datetime.now(UTC))
            interval = 3600
        except Exception as exc:  # noqa: BLE001 - provider exceptions can include signed URLs
            event("publication-held", error=type(exc).__name__)
            interval = 900
        time.sleep(interval)


if __name__ == "__main__":
    main()
