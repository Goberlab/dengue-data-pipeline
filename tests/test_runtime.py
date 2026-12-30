"""Lock, Lima schedule and failure handling. No network."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from worker.runtime import LIMA, LockBusy, backoff_seconds, daily_due, lima_now, volume_lock


def test_capture_slots_follow_lima_clock():
    from worker.capture import capture_slot_due

    before = datetime(2026, 12, 30, 13, 20, tzinfo=UTC)  # 08:20 Lima
    assert capture_slot_due(before, last_run=None) is False
    morning = datetime(2026, 12, 30, 13, 40, tzinfo=UTC)  # 08:40 Lima
    assert capture_slot_due(morning, last_run=None) is True
    assert capture_slot_due(morning, last_run=morning) is False
    afternoon = datetime(2026, 12, 30, 18, 5, tzinfo=UTC)  # 13:05 Lima
    assert capture_slot_due(afternoon, last_run=morning) is True


def test_lima_clock_ignores_container_utc():
    utc = datetime(2026, 12, 28, 14, 0, tzinfo=UTC)
    local = lima_now(utc)
    assert local.tzinfo == LIMA
    assert local.hour == 9
    assert daily_due(utc, last_run=None) is True
    before = datetime(2026, 12, 28, 13, 59, tzinfo=UTC)
    assert daily_due(before, last_run=None) is False
    ran = datetime(2026, 12, 28, 14, 5, tzinfo=UTC)
    assert daily_due(utc + timedelta(hours=1), last_run=ran) is False


def test_volume_lock_blocks_overlap_and_releases(tmp_path):
    with volume_lock(tmp_path, timeout=1):
        with pytest.raises(LockBusy):
            with volume_lock(tmp_path, timeout=0.3):
                pass
    with volume_lock(tmp_path, timeout=1):
        assert (tmp_path / ".dengue-runtime.lock").is_file()


def test_stale_lock_marker_does_not_wedge_the_next_run(tmp_path):
    marker = tmp_path / ".dengue-runtime.lock"
    marker.write_text("stale\n")
    old = datetime.now(UTC) - timedelta(hours=3)
    Path(marker).touch()
    import os

    os.utime(marker, (old.timestamp(), old.timestamp()))
    with volume_lock(tmp_path, timeout=0.5, stale_after=timedelta(hours=2)):
        assert marker.is_file()


def test_backoff_caps_and_grows():
    assert backoff_seconds(1) == 60
    assert backoff_seconds(2) == 120
    assert backoff_seconds(8) == 900
