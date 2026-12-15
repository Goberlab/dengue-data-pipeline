"""One pinned read for a job, or an ordered sequence of verified releases."""

from __future__ import annotations

import math
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from . import storage
from .github import FEED_URL, GitHubFeed
from .manifest import FeedError, NotReady, Release, check, digest, issue_cutoff
from .storage import Location


@dataclass(frozen=True)
class Build:
    """A stable local handle. Later syncs never change which files it reads."""

    root: Path
    release: Release
    changed: bool = False
    files_copied: int = 0

    @property
    def pin(self) -> str:
        return self.release.pin

    @property
    def issue_week(self) -> str:
        return self.release.issue_week

    @property
    def tables(self) -> tuple[str, ...]:
        return tuple(sorted({a.table for a in self.release.assets}))

    def require(self, purpose: str) -> Build:
        reason = self.release.reason(purpose, datetime.now(UTC))
        if reason:
            raise NotReady(reason)
        return self

    def paths(self, table: str) -> tuple[Path, ...]:
        """Return exactly the verified files for this table, in manifest order."""
        paths = []
        for asset in self.release.assets:
            if asset.table == table:
                path = asset.path(self.root)
                storage.verify(path, asset.sha256, asset.size)
                paths.append(path)
        check(bool(paths), f"No table {table!r} in build {self.pin}")
        return tuple(paths)

    def batches(
        self, table: str, *, columns: list[str] | None = None, batch_size: int = 65536
    ) -> Iterator[pa.RecordBatch]:
        """Read a bounded number of rows at a time without following LATEST."""
        check(batch_size > 0, "Expected positive batch_size")
        for path in self.paths(table):
            with pq.ParquetFile(path) as f:
                if columns is not None:
                    check(set(columns) <= set(f.schema_arrow.names), "Unknown column")
                yield from f.iter_batches(batch_size=batch_size, columns=columns)

    def table(self, table: str) -> pa.Table:
        """Materialize a small table. Use batches() for larger queries."""
        parts = []
        for path in self.paths(table):
            with pq.ParquetFile(path) as f:
                parts.append(f.read())
        return pa.concat_tables(parts)

    def receipt(self) -> dict:
        """Machine-readable result. File paths are absolute and belong to this pin."""
        now = datetime.now(UTC)
        reasons = {
            purpose: self.release.reason(purpose, now) for purpose in ("training", "forecast")
        }
        cutoff = issue_cutoff(self.issue_week)
        return {
            "status": "verified",
            "schema_version": self.release.schema_version,
            "pin": self.pin,
            "previous": self.release.previous,
            "panel_pin": self.release.panel_pin,
            "issue_week": self.issue_week,
            "changed": self.changed,
            "files_copied": self.files_copied,
            "training_mode": self.release.training_mode,
            "closed_snapshot_id": self.release.closed_snapshot_id,
            "k_lag": self.release.k_lag,
            "forecast_weeks": (
                {
                    "cases": list(self.release.forecast_weeks.cases),
                    "era5": list(self.release.forecast_weeks.era5),
                }
                if self.release.forecast_weeks
                else None
            ),
            "ready_for": [p for p, r in reasons.items() if not r],
            "withheld": {p: r for p, r in reasons.items() if r},
            "forecast_cutoff": cutoff.isoformat(),
            "forecast_expires_at": (cutoff + timedelta(weeks=1)).isoformat(),
            "manifest": str(self.root / "manifests" / f"{self.pin}.json"),
            "tables": {
                name: [str(a.path(self.root)) for a in self.release.assets if a.table == name]
                for name in self.tables
            },
        }


@dataclass(frozen=True)
class DirectoryFeed:
    root: Path

    def head(self, *, optional=False):
        return storage.head(self.root, optional=optional)

    def read(self, pin):
        return Release.read(self.root, pin)

    def install(self, root: Path, pin: str, asset):
        return storage.install(root, asset.path(self.root), asset)


Source = DirectoryFeed | GitHubFeed


def _source(feed: Location, cache: Path) -> Source:
    location = os.fspath(feed or os.environ.get("DENGUE_FEED", FEED_URL))
    if location == FEED_URL:
        return GitHubFeed()
    root = storage.feed_root(location)
    check(root != cache, "Use a separate directory for the consumer cache")
    return DirectoryFeed(root)


def _history(source: Source, pin: str, stop: str) -> list[Release]:
    """Walk immutable manifests back to the consumer's last acknowledged pin."""
    pending = []
    seen = set()
    while pin != stop:
        check(pin not in seen, "Cycle in release history")
        seen.add(pin)
        release = source.read(pin)
        pending.append(release)
        if release.previous is None:
            raise FeedError(
                "Previous pin is outside this feed's history. Check the feed and cache."
            )
        pin = release.previous
    pending.reverse()
    return pending


def _cache(
    source: Source, root: Path, release: Release, *, current: str | None, advance: bool
) -> Build:
    pin = release.pin
    copied = sum(source.install(root, pin, a) for a in release.assets)
    storage.finish(root, release, latest=advance)
    return Build(root, release, advance and current != release.pin, copied)


def sync(
    feed: Location = None,
    *,
    cache: Location = None,
    pin: str | None = None,
    offline: bool = False,
    require: str | None = None,
) -> Build:
    """Verify and cache one version. Named reads never change the default offline pin."""
    root = storage.cache_root(cache)
    if pin is not None:
        digest(pin)
    if offline:
        release = Release.read(root, pin or storage.head(root))
        for asset in release.assets:
            storage.verify(asset.path(root), asset.sha256, asset.size)
        build = Build(root, release)
    else:
        source = _source(feed, root)
        with storage.writing(root):
            current = storage.head(root, optional=True)
            target = pin or source.head()
            if pin is None and current and current != target:
                release = _history(source, target, current)[-1]
            else:
                release = source.read(target)
            if require is not None:
                Build(root, release).require(require)
            build = _cache(source, root, release, current=current, advance=pin is None)
    return build.require(require) if require is not None else build


def follow(
    feed: Location = None, *, cache: Location = None, after: str | None = None, interval: float = 30
) -> Iterator[Build]:
    """First yield the current build, or resume just after an acknowledged pin."""
    check(math.isfinite(interval) and interval > 0, "Polling interval must be positive and finite")
    root = storage.cache_root(cache)
    source = _source(feed, root)
    cursor = digest(after) if after is not None else None
    while True:
        latest = source.head(optional=True)
        if latest is not None and latest != cursor:
            if cursor is None:
                build = sync(feed, cache=root)
                cursor = build.pin
                yield build
            else:
                for release in _history(source, latest, cursor):
                    with storage.writing(root):
                        current = storage.head(root, optional=True)
                        # A second agent may already have synced a later pin. Deliver
                        # this event to the subscriber without regressing that cache.
                        advance = current is None or current == release.previous
                        if not advance and current != release.pin:
                            newer = _history(source, source.head(), current)
                            advance = any(r.pin == release.pin for r in newer)
                        build = _cache(source, root, release, current=current, advance=advance)
                    cursor = release.pin
                    yield build
            continue
        time.sleep(interval)
