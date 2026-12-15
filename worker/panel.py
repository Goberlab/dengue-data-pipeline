"""Read the private archive and deliver weekly pilot observations in shadow."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from dengue_panel import Build, storage, sync
from dengue_panel.github import ARCHIVE_REPO, FEED_URL, AccessDenied, GitHub, distribute
from dengue_panel.manifest import FeedError, check, cutoff, issue_cutoff, json_bytes
from dengue_panel.publisher import publish
from dengue_panel.validation import INPUT, POPULATION, WEATHER

from . import retrospective as history
from .archive import CLOSED_YEAR, WEIGHTS, Archive, latest_capture, weeks
from .checkpoint import CHECKPOINT_SHA, Checkpoint
from .climate import observations
from .history import CLOSED_AT, CLOSED_ID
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


def export(
    folder: Path,
    base: Build,
    archive: Archive | None,
    checkpoint: Checkpoint,
    climate: Path,
    issue_week: str,
    *,
    training_weather=None,
):
    """Stitch a new issue from reviewed input formats. Never mark a shadow export ready."""
    check(
        not base.release.forecast_ready,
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
    live = latest_capture(archive, gate, roster) if archive else None
    retained = {}
    if live is None:
        check(issue_week == base.issue_week, "Archive required to advance the issue")
        for batch in base.batches("forecast_inputs"):
            for row in batch.to_pylist():
                if row["epi_year"] >= FIRST_LIVE:
                    retained[row["ubigeo"], row["epi_year"], row["epi_week"]] = row
    climate_rows, climate_stamps = observations(checkpoint, climate, gate, roster)
    check(history.approved() and CLOSED_AT < gate, "Reviewed closed baseline unavailable")
    reviewed = checkpoint.reviewed(roster)
    review_hash = sha(history.REVIEW)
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
                    case = {
                        "cases_total": history.cell(reviewed[0], roster, k),
                        "cases_status": "recorded",
                        "cases_resolved_snapshot_id": CLOSED_ID,
                        "cases_resolved_available_at": CLOSED_AT,
                        "cases_coverage_review": review_hash,
                    }
                elif live is None:
                    check(k in retained, "Missing previously published open-year cell")
                    batch.append(retained[k])
                    continue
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
        save(
            f"forecast_inputs--{y}",
            batch,
            dict(
                INPUT, era5_source_hashes=pa.list_(pa.string()), cases_coverage_review=pa.string()
            ),
        )
    evidence = {
        "version": VERSION,
        "issue_week": issue_week,
        "observatorio": live["digest"] if live else {"unchanged_from": base.pin},
        "historical_checkpoint": CHECKPOINT_SHA,
        "weights": WEIGHTS,
        "weather": climate_stamps,
        "closed_review": review_hash,
        "closed_sources": [r[-1] for r in history.FILES],
        "exports": files,
    }
    if base.release.training_mode:
        files.update(history.retain_training(base, folder))
        evidence["history_from"] = base.release.panel_pin
    elif training_weather is not None:
        files.update(history.write_frames(folder, checkpoint, roster, training_weather, reviewed))
    panel_pin = hashlib.sha256(json_bytes(evidence)).hexdigest()
    metadata = {
        "schema_version": 1,
        "panel_pin": panel_pin,
        "issue_week": issue_week,
        "files": files,
        "forecast_ready": False,
        "training_mode": None,
    }
    if "training_labels.parquet" in files:
        metadata.update(
            schema_version=2,
            training_mode="closed_retrospective",
            k_lag=history.LAG,
            closed_snapshot_id=history.CLOSED_ID,
        )
    (folder / "release.json").write_bytes(json_bytes(metadata))
    event(
        "shadow-checked",
        issue=issue_week,
        cut=live["cut"] if live else None,
        weather_rows=count,
        districts=len(roster),
        available_at=live["available_at"].isoformat() if live else None,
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
    # The caller holds the single publisher lock. A process killed mid-export
    # can leave an unpublished directory, but never a partially installed pin.
    for stale in root.glob(".panel-stage-*"):
        if stale.is_dir() and not stale.is_symlink():
            shutil.rmtree(stale)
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
    checkpoint = Checkpoint(root / "checkpoint", GitHub())
    archive = None
    if credential:
        try:
            source = GitHub(ARCHIVE_REPO, credential)
            candidate = Archive(root / "archive", source)
            # Repository metadata can be visible without Contents read access.
            source.api("releases?per_page=1")
            archive = candidate
        except AccessDenied as exc:
            event("archive-access-denied", http_status=exc.status, pin=base.pin)
    if archive is None:
        event("archive-access-pending", pin=base.pin)
    issue = issue_at(now) if archive else base.issue_week
    check(base.issue_week <= issue, "Feed ahead of the current issue")
    training_weather = None
    if base.release.training_mode is None and history.approved():
        roster = set(base.table("population")["ubigeo"].to_pylist())
        # Backfills after the current cutoff can only enter retrospective history.
        # The strict input branch independently selects captures before its cutoff.
        captured, _ = observations(checkpoint, climate, now, roster)
        if history.complete(captured, roster):
            training_weather = captured
        else:
            event("training-backfill", weather_rows=len(captured), districts=len(roster))
    reviewed = "cases_coverage_review" in next(base.batches("forecast_inputs")).schema.names
    if base.issue_week == issue and training_weather is None and reviewed:
        event("up-to-date", issue=issue, pin=base.pin)
        return
    with tempfile.TemporaryDirectory(dir=root, prefix=".panel-stage-") as tmp:
        staging = Path(tmp)
        export(
            staging, base, archive, checkpoint, climate, issue, training_weather=training_weather
        )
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
            match = re.search(r"HTTP (\d{3})", str(exc)) if isinstance(exc, FeedError) else None
            stack = traceback.extract_tb(exc.__traceback__)
            event(
                "publication-held",
                error=type(exc).__name__,
                http_status=int(match[1]) if match else None,
                operation=stack[-2].name if len(stack) > 1 else stack[-1].name,
                line=stack[-2].lineno if len(stack) > 1 else stack[-1].lineno,
            )
            interval = 900
        time.sleep(interval)


if __name__ == "__main__":
    main()
