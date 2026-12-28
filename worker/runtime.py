"""Shared process helpers: Lima clock, volume lock, backoff and error events."""

from __future__ import annotations

import fcntl
import json
import os
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .weather import event

LIMA = ZoneInfo("America/Lima")
LOCK_NAME = ".dengue-runtime.lock"
STALE_AFTER = timedelta(hours=2)
DEFAULT_DAILY_AT = "09:00"


def lima_now(now: datetime | None = None) -> datetime:
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    return instant.astimezone(LIMA)


def daily_at() -> tuple[int, int]:
    raw = os.environ.get("DENGUE_DAILY_AT", DEFAULT_DAILY_AT)
    hour, minute = raw.split(":", 1)
    return int(hour), int(minute)


def daily_due(now: datetime | None = None, last_run: datetime | None = None) -> bool:
    """True once today's Lima schedule has passed and that slot has not run."""
    local = lima_now(now)
    hour, minute = daily_at()
    slot = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if local < slot:
        return False
    if last_run is None:
        return True
    return lima_now(last_run) < slot


def backoff_seconds(failures: int, *, base: int = 60, cap: int = 900) -> int:
    return min(cap, base * (2 ** max(0, failures - 1)))


class LockBusy(RuntimeError):
    """Another writer holds the volume lock."""


@contextmanager
def volume_lock(root: Path, *, timeout: float = 30, stale_after: timedelta = STALE_AFTER):
    """Exclusive lock on the panel volume. A stale marker can be replaced after timeout."""
    root.mkdir(parents=True, exist_ok=True)
    path = root / LOCK_NAME
    deadline = time.monotonic() + timeout
    handle = path.open("a+b")
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if _stale(path, stale_after) and time.monotonic() >= deadline:
                    event("runtime-lock-stale", path=str(path))
                    try:
                        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        pass
                if time.monotonic() >= deadline:
                    raise LockBusy(f"Volume lock busy: {path}")
                time.sleep(0.2)
        handle.seek(0)
        handle.truncate()
        payload = {
            "pid": os.getpid(),
            "acquired_at": datetime.now(UTC).isoformat(),
        }
        handle.write(json.dumps(payload).encode() + b"\n")
        handle.flush()
        os.fsync(handle.fileno())
        yield path
    finally:
        try:
            fcntl.flock(handle, fcntl.LOCK_UN)
        finally:
            handle.close()


def _stale(path: Path, stale_after: timedelta) -> bool:
    try:
        age = datetime.now(UTC) - datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except OSError:
        return False
    return age > stale_after
