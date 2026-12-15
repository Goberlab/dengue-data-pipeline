import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest

from dengue_panel import FeedError, NotReady, follow, storage, sync
from dengue_panel.manifest import issue_cutoff
from dengue_panel.publisher import publish


def change_description(folder, **changes):
    path = folder / "release.json"
    path.write_text(json.dumps({**json.loads(path.read_bytes()), **changes}))


def test_one_call_repeat_revision_and_offline_pin(stage, paths):
    feed, cache = paths
    folder = stage(1, training=True)
    first = publish(folder)
    assert first.changed and not publish(folder).changed
    a = sync(require="training")
    assert a.pin == first.pin and a.changed and a.files_copied == 3
    # The two identical input files share one object. Repeated sync copies nothing.
    assert a.table("forecast_inputs")["cases_total"].to_pylist() == [1]
    assert not sync().changed and sync().files_copied == 0
    publish(stage(2, training=True))
    b = sync()
    assert b.release.previous == a.pin and b.changed and b.files_copied == 1
    assert b.table("forecast_inputs")["cases_total"].to_pylist() == [2]
    assert sync(pin=a.pin).pin == a.pin
    feed.rename(feed.with_name("disconnected"))
    assert sync(offline=True).pin == b.pin
    assert sync(offline=True, pin=a.pin).table("training_inputs").equals(a.table("training_inputs"))
    assert storage.head(cache) == b.pin
    with pytest.raises(FeedError):
        sync()


def test_stream_catches_missed_revisions_and_resumes(stage):
    events = follow()
    a = publish(stage(1))
    assert next(events).pin == a.pin
    b = publish(stage(2))
    c = publish(stage(3))
    assert next(events).pin == b.pin
    assert next(events).pin == c.pin
    assert sync(offline=True).pin == c.pin
    # A second consumer replays from an older checkpoint without rolling back the cache.
    second = follow(after=a.pin)
    assert next(second).pin == b.pin
    assert sync(offline=True).pin == c.pin
    assert next(second).pin == c.pin
    with pytest.raises(FeedError, match="outside"):
        next(follow(after="a" * 64))


def test_resume_with_empty_cache(stage):
    a = publish(stage())
    b = publish(stage(2))
    assert next(follow(after=a.pin)).pin == b.pin
    assert sync(offline=True).pin == b.pin


def test_older_pointer_and_fork_are_rejected(stage, paths):
    feed, _ = paths
    a = publish(stage())
    b = publish(stage(2))
    assert sync().pin == b.pin
    (feed / "LATEST").write_text(a.pin + "\n")
    with pytest.raises(FeedError, match="outside"):
        sync()
    assert sync(offline=True).pin == b.pin


def test_publication_crash_and_interrupted_sync(stage, monkeypatch, paths):
    feed, _ = paths
    a = publish(stage())
    sync()
    second = stage(2)
    commit = storage._commit

    def crash(temp, dest):
        if dest.name == "LATEST":
            raise OSError("interrupted")
        commit(temp, dest)

    with monkeypatch.context() as m:
        m.setattr(storage, "_commit", crash)
        with pytest.raises(OSError):
            publish(second)
    assert storage.head(feed) == a.pin and sync().pin == a.pin
    b = publish(second)
    with monkeypatch.context() as m:
        m.setattr(storage, "_commit", crash)
        with pytest.raises(OSError):
            sync()
    assert sync(offline=True).pin == a.pin
    assert sync().pin == b.pin


def test_invalid_asset_does_not_advance_last_good_cache(stage, paths):
    feed, cache = paths
    a = publish(stage())
    sync()
    b = publish(stage(2))
    path = b.paths("forecast_inputs")[0]
    original = path.read_bytes()
    path.write_bytes(b"x" + original[1:])
    with pytest.raises(FeedError, match="checksum"):
        sync()
    assert storage.head(feed) == b.pin and storage.head(cache) == a.pin
    assert sync(offline=True).pin == a.pin
    path.write_bytes(original)
    received = sync()
    local = received.paths("forecast_inputs")[0]
    local.write_bytes(b"corrupt")
    with pytest.raises(FeedError):
        sync(offline=True)
    with pytest.raises(FeedError):
        received.table("forecast_inputs")
    assert sync().files_copied == 1
    assert local.read_bytes() == original


def test_manifest_and_pin_are_checked_before_use(stage, paths):
    feed, _ = paths
    a = publish(stage())
    assert a.pin == hashlib.sha256(Path(a.receipt()["manifest"]).read_bytes()).hexdigest()
    with pytest.raises(FeedError):
        sync(pin="../LATEST")
    (feed / "manifests" / f"{a.pin}.json").write_text("{}")
    with pytest.raises(FeedError, match="Manifest checksum mismatch"):
        sync()


def test_unsupported_or_unfinished_exports_rejected(stage):
    folder = stage()
    change_description(folder, schema_version=2)
    with pytest.raises(FeedError, match="schema"):
        publish(folder)
    change_description(folder, schema_version=1, files={"../raw.parquet": "a" * 64})
    with pytest.raises(FeedError, match="filename"):
        publish(folder)
    change_description(folder, files={"raw.parquet": "a" * 64})
    with pytest.raises(FeedError, match="Unexpected"):
        publish(folder)
    folder = stage(2)
    path = folder / "forecast_inputs.parquet"
    path.write_bytes(path.read_bytes()[:-5])
    with pytest.raises(FeedError, match="checksum"):
        publish(folder)


def test_named_pull_does_not_touch_default_cache(stage, paths):
    a = publish(stage())
    assert sync(pin=a.pin).pin == a.pin
    assert not (paths[1] / "LATEST").exists()
    assert sync(pin=a.pin, offline=True).pin == a.pin


def test_concurrent_writers_and_readers_converge(stage):
    folder = stage()
    with ThreadPoolExecutor(max_workers=4) as pool:
        builds = list(pool.map(lambda _: publish(folder), range(8)))
        loaded = list(pool.map(lambda _: sync(), range(8)))
    assert len({b.pin for b in builds + loaded}) == 1
    assert sum(b.changed for b in builds) == sum(b.changed for b in loaded) == 1


def test_cli_one_json_object_and_nonzero_for_unready(stage):
    command = ["dengue", "sync"]
    result = subprocess.run(["dengue", "publish", str(stage())], capture_output=True, check=True)
    pin = json.loads(result.stdout)["pin"]
    result = subprocess.run(command, capture_output=True, check=True)
    receipt = json.loads(result.stdout)
    assert not result.stderr and receipt["pin"] == pin and receipt["ready_for"] == []
    assert Path(receipt["tables"]["forecast_inputs"][0]).is_file()
    result = subprocess.run([*command, "--require", "forecast"], capture_output=True, check=False)
    assert result.returncode == 3 and not result.stdout
    assert json.loads(result.stderr)["status"] == "not_ready"
    result = subprocess.run([*command, "--pin", "bad"], capture_output=True, check=False)
    assert result.returncode == 1 and json.loads(result.stderr)["status"] == "error"


def test_readiness_and_real_minsa_boundaries(stage):
    assert issue_cutoff("2025-W53").isoformat() == "2026-01-04T05:00:00+00:00"
    with pytest.raises(FeedError):
        issue_cutoff("2024-W53")
    a = publish(stage(forecast=True, training=True))
    t = issue_cutoff(a.issue_week)
    assert a.release.reason("forecast", t - timedelta(microseconds=1)) is not None
    assert a.release.reason("forecast", t) is None
    assert a.release.reason("forecast", t + timedelta(weeks=1)) is not None
    assert a.release.reason("training", t + timedelta(weeks=1)) is None
    publish(stage(2))
    with pytest.raises(NotReady):
        sync(require="training")
    with pytest.raises(NotReady):
        sync(require="forecast")
