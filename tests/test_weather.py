"""Durable one-request-at-a-time checks. These tests do not contact Copernicus."""

import hashlib
import json
from datetime import date
from types import SimpleNamespace

import pytest

from dengue_panel import FeedError
from worker import weather


class Client:
    def __init__(self):
        self.started = 0
        self.busy = False
        self.remote = SimpleNamespace(request_id="one", status="accepted", download=self.download)

    def get_jobs(self, status):
        assert status == ["accepted", "running"]
        return SimpleNamespace(request_ids=["external"] if self.busy else [])

    def submit(self, dataset, request):
        assert dataset == "reanalysis-era5-land"
        assert request["variable"] == weather.VARIABLES
        self.started += 1
        return self.remote

    def get_remote(self, request_id):
        assert request_id == "one"
        return self.remote

    @staticmethod
    def download(path):
        from pathlib import Path

        Path(path).write_bytes(b"netcdf-fixture")


def test_one_job_across_restarts(tmp_path, monkeypatch):
    client = Client()
    today = date(2026, 12, 15)
    assert len(list(weather.work(today))) == 51
    client.busy = True
    assert weather.step(client, tmp_path, today) == "other-job" and not client.started
    client.busy = False
    assert weather.step(client, tmp_path, today) == "submitted"
    assert weather.step(client, tmp_path, today) == "accepted"
    client.remote.status = "running"
    assert weather.step(client, tmp_path, today) == "running"
    client.remote.status = "successful"
    monkeypatch.setattr(weather, "validate_month", lambda p, m, d: None)
    assert weather.step(client, tmp_path, today) == "complete"
    assert client.started == 1
    saved = json.loads((tmp_path / "2026-12-06.json").read_bytes())
    assert saved["sha256"] == hashlib.sha256(b"netcdf-fixture").hexdigest()
    assert weather.next_request(tmp_path, today) == {"month": "2026-11", "days": 30}
    (tmp_path / "2026-12-06.nc").write_bytes(b"damaged")
    with pytest.raises(FeedError, match="Damaged"):
        weather.next_request(tmp_path, today)


def test_ambiguous_submission_never_starts_another(tmp_path):
    c = Client()
    (tmp_path / "pending.json").write_text("{}")
    with pytest.raises(FeedError, match="Ambiguous"):
        weather.step(c, tmp_path, date(2026, 12, 15))
    assert c.started == 0


def test_recorded_failure_does_not_retry_submission(tmp_path):
    c = Client()
    weather.step(c, tmp_path, date(2026, 12, 15))
    c.remote.status = "failed"
    with pytest.raises(FeedError, match="did not complete"):
        weather.step(c, tmp_path, date(2026, 12, 15))
    assert c.started == 1
