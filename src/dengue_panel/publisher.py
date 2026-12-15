"""Publish prepared as-of frame exports locally. Source validation stays upstream."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from . import storage
from .client import Build
from .manifest import Asset, FeedError, ForecastWeeks, Release, check, digest, read_json, table_name
from .storage import Location
from .validation import validate_frames

EXPORT_KEYS = {
    "schema_version",
    "issue_week",
    "panel_pin",
    "training_mode",
    "forecast_ready",
    "files",
}


def _inspect(folder: Path, files: dict) -> tuple[Asset, ...]:
    check(isinstance(files, dict) and files, "Expected a file list with SHA-256 digests")
    assets = []
    schemas = {}
    for name, expected in sorted(files.items()):
        table = table_name(name)
        digest(expected)
        path = folder / name
        size = path.stat().st_size
        storage.verify(path, expected, size)
        try:
            with pq.ParquetFile(path) as parquet:
                schema = parquet.schema_arrow
                rows = parquet.metadata.num_rows
        except (pa.ArrowException, OSError) as exc:
            raise FeedError(f"Invalid Parquet export {name}") from exc
        check(len(schema.names) == len(set(schema.names)), "Duplicate export columns")
        check(
            schemas.setdefault(table, schema).equals(schema),
            f"Inconsistent schemas across partitions of {table}",
        )
        assets.append(Asset(name, expected, size, rows))
    return tuple(assets)


def publish(staging: str | Path, *, feed: Location = None) -> Build:
    """Validate a complete local staging directory, then publish its manifest last."""
    folder = Path(staging).expanduser().resolve()
    root = storage.feed_root(feed)
    check(folder != root, "Use a separate staging directory")
    with storage.writing(root):
        raw = (folder / "release.json").read_bytes()
        description = read_json(raw)
        weeks = (
            ForecastWeeks.parse(description.pop("forecast_weeks"))
            if "forecast_weeks" in description
            else None
        )
        required = EXPORT_KEYS
        if description.get("training_mode") == "closed_retrospective":
            required = required | {"closed_snapshot_id", "k_lag"}
        check(set(description) == required, "Unexpected or missing release.json fields")
        assets = _inspect(folder, description.pop("files"))
        current = storage.head(root, optional=True)
        release = Release(**description, assets=assets, previous=current, forecast_weeks=weeks)
        if current:
            previous = Release.read(root, current)
            check(release.issue_week >= previous.issue_week, "Cannot publish an older issue week")
            if replace(release, previous=previous.previous) == previous:
                release = previous
        copied = sum(storage.install(root, folder / a.name, a) for a in assets)
        validate_frames(release, root)
        check(
            (folder / "release.json").read_bytes() == raw, "Staged release changed while publishing"
        )
        storage.finish(root, release, latest=True)
        return Build(root, release, release.pin != current, copied)
