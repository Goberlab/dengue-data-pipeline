"""Republish a live issue when climate coverage or rules changed."""

from types import SimpleNamespace

from worker.fill import CLIMATE_RULES
from worker.panel import (
    climate_fingerprint,
    climate_needs_republish,
    fingerprint_unchanged,
    force_republish,
    write_climate_fingerprint,
)


class _Batch:
    def __init__(self, rows):
        self._rows = rows
        self.schema = SimpleNamespace(names=list(rows[0]))

    def to_pylist(self):
        return self._rows


class _Base:
    def __init__(self, rows, pin="old-pin"):
        self.pin = pin
        self._rows = rows

    def batches(self, table, columns=None):
        assert table == "forecast_inputs"
        rows = self._rows
        if columns:
            rows = [{key: row.get(key) for key in columns} for row in rows]
        yield _Batch(rows)


def _row(week, tmean, late=False):
    return {
        "epi_year": 2026,
        "epi_week": week,
        "tmean": tmean,
        "climate_late_capture": late,
    }


def test_omitted_issue_week_needs_republish_until_current_rules_ran(tmp_path):
    base = _Base([_row(50, 24.0), _row(51, None)])
    fingerprint = climate_fingerprint(base, "2026-W51")
    assert fingerprint["weeks"]["2026-W51"]["null_tmean"] == 1
    assert fingerprint["weeks"]["2026-W51"]["skipped_late"] == 1
    assert "2026-W51" in fingerprint["omitted_weeks"]
    assert climate_needs_republish(tmp_path, base, "2026-W51") is True
    write_climate_fingerprint(tmp_path, base, "2026-W51", base.pin)
    assert climate_needs_republish(tmp_path, base, "2026-W51") is False


def test_rule_change_republishes_even_when_rows_are_filled(tmp_path):
    base = _Base([_row(51, 23.5, late=True)])
    fingerprint = climate_fingerprint(base, "2026-W51")
    assert fingerprint["weeks"]["2026-W51"]["late_capture"] == 1
    assert fingerprint["omitted_weeks"] == []
    (tmp_path / "climate-fingerprint.json").write_text(
        '{"pin": "old-pin", "rules": "live-late-fill-v1", "issue": "2026-W51"}\n'
    )
    assert climate_needs_republish(tmp_path, base, "2026-W51") is True


def test_force_issue_skips_when_fingerprint_is_unchanged(tmp_path, capsys):
    base = _Base([_row(51, 23.5, late=True)])
    write_climate_fingerprint(tmp_path, base, "2026-W51", base.pin)
    assert fingerprint_unchanged(tmp_path, base, "2026-W51") is True
    assert force_republish(tmp_path, base, "2026-W51", "2026-W51") is False
    assert "force-skipped: fingerprint unchanged" in capsys.readouterr().out
    # A restart with the variable still set must not publish another pin.
    assert force_republish(tmp_path, base, "2026-W51", "2026-W51") is False


def test_force_skip_requires_a_published_fingerprint(tmp_path):
    base = _Base([_row(51, None)])
    (tmp_path / "climate-fill").mkdir()
    (tmp_path / "climate-fill" / "filled-rows.json").write_text(
        '{"rules": "live-late-fill-v2", "rows": {}}\n'
    )
    assert fingerprint_unchanged(tmp_path, base, "2026-W51") is False
    assert force_republish(tmp_path, base, "2026-W51", "2026-W51") is True


def test_force_issue_publishes_when_fingerprint_changed(tmp_path):
    base = _Base([_row(51, None)])
    assert fingerprint_unchanged(tmp_path, base, "2026-W51") is False
    assert force_republish(tmp_path, base, "2026-W51", "2026-W51") is True
    assert climate_needs_republish(tmp_path, base, "2026-W51") is True
    filled = _Base([_row(51, 23.5, late=True)], pin="new-pin")
    write_climate_fingerprint(tmp_path, filled, "2026-W51", filled.pin)
    assert fingerprint_unchanged(tmp_path, filled, "2026-W51") is True


def test_fingerprint_ignores_weeks_outside_the_fill_horizon():
    # A historical week is outside the recent fill window of a December issue.
    base = _Base([_row(1, None), _row(51, 22.0)])
    fingerprint = climate_fingerprint(base, "2026-W51")
    assert "2026-W01" not in fingerprint["weeks"]
    assert fingerprint["weeks"]["2026-W51"]["filled"] == 1
