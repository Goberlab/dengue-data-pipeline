"""Change-only pilot store. A manifest slice, never an individual cell, wins a query."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

UTC = timezone.utc
LIMA = ZoneInfo("America/Lima")
AOE = timezone(-timedelta(hours=12))
WEEK = timedelta(weeks=1)
PROVENANCE = {
    "observed_capture_utc", "observed_publication_utc", "observed_publication_date",
    "imputed_conservative_bound", "imputed_historical_proxy", "imputed_schedule_lag",
}
PILOT = ("14", "20", "24")
COLUMNS = {
    "cases": ("cases_total", "cases_confirmed", "cases_probable", "remapped_cases"),
    "unlocated_cases": ("cases_total", "cases_confirmed", "cases_probable", "remapped_cases"),
    "case_grid": ("cases_total", "cases_confirmed", "cases_probable", "remapped_cases",
                  "status", "may_include_split_child"),
    "population": ("population",),
    "climate": ("mm",),
    "regime": ("rule",),
    "closure_state": ("cases_total", "cases_confirmed", "cases_probable", "remapped_cases"),
    "lineage": ("province", "valid_from", "parents"),
}
MANIFEST_NAMES = {"year": "epi_year", "provenance": "available_at_provenance",
                  "scope": "spatial_scope", "has_class": "has_case_class", "cut": "cut_week_start",
                  "observed": "release_observed_at", "geography": "district_scope",
                  "source_years": "epi_years_in_source"}
CLASS_FAMILIES = {"cases", "unlocated_cases", "case_grid", "closure_state"}


@cache
def first_sunday(year):
    jan4 = date(year, 1, 4)
    return jan4 - timedelta(days=(jan4.weekday() + 1) % 7)


@cache
def week(year, number):
    start = first_sunday(year) + (number - 1) * WEEK
    if not first_sunday(year) <= start < first_sunday(year + 1):
        raise ValueError((year, number))
    return start


@cache
def epi(day):
    year = day.year
    if day < first_sunday(year):
        year -= 1
    elif day >= first_sunday(year + 1):
        year += 1
    return year, (day - first_sunday(year)) // WEEK + 1


def midnight(day, zone=LIMA):
    return datetime.combine(day, time(), zone).astimezone(UTC)


def dated(day, zone=LIMA):
    return midnight(date.fromisoformat(day) + timedelta(days=1), zone)


def cutoff(issue):
    return midnight(issue + WEEK)


@dataclass(frozen=True)
class Slice:
    family: str
    source: str
    year: int
    period: int
    snapshot_id: str
    available_at: datetime
    provenance: str
    stage: str
    scope: str = "pilot"
    has_class: bool = False
    cut: date | None = None
    observed: str = ""
    geography: str = ""
    source_years: str = ""
    publisher_zone: str = "UTC"
    ingest_status: str = "accepted"

    @property
    def track(self):
        return self.family, self.source, self.year, self.period, self.scope

    def covers(self, key):
        district, w = key
        if self.family in ("cases", "case_grid", "unlocated_cases", "closure_state"):
            if not any(district.startswith(prefix) for prefix in self.geography.split(",") if prefix):
                return False
            if self.cut and w and week(self.year, w) > self.cut:
                return False
        return True

    @property
    def imputed(self):
        return self.provenance.startswith("imputed_")


def checksum(rows):
    digest = hashlib.sha256()
    for key, value in sorted(rows.items()):
        digest.update(json.dumps([key, value], separators=(",", ":"), allow_nan=False).encode())
        digest.update(b"\n")
    return digest.hexdigest()


class Store:
    def __init__(self):
        self.manifest = []
        self.fallback_intervals = []
        self.tracks = defaultdict(list)
        self.changes = {}
        self.expected = {}
        self.latest = {}
        self._states = {}

    def register(self, item, changes, audit):
        self.resolve.cache_clear()
        self.manifest.append(item)
        self.changes[item] = changes
        self.expected[item] = audit
        if item.ingest_status == "accepted":
            self.tracks[item.track].append(item)

    def add(self, item, rows):
        if item.provenance not in PROVENANCE or item.available_at.utcoffset() != timedelta(0):
            raise ValueError(item)
        history = self.tracks[item.track]
        if item.ingest_status != "accepted":
            self.register(item, {}, None)
            return
        if history and item.available_at <= history[-1].available_at:
            raise ValueError(f"Unordered manifest slice {item}")
        if item.cut and history and item.cut < history[-1].cut:
            self.register(replace(item, ingest_status="quarantined"), {}, None)
            return
        if any(not item.covers(k) for k in rows):
            raise ValueError(f"Fact outside declared coverage: {item}")
        previous = self.latest.setdefault(item.track, {})
        changes = {}
        for key, values in rows.items():
            old = previous.get(key)
            # A classless release says nothing about prior C/P. A real change
            # writes the whole new fact. An unchanged cell needs no new fact.
            if old and item.family in CLASS_FAMILIES and not item.has_class:
                old = (old[0], None, None, *old[3:])
            if values != old:
                changes[key] = values
        for key in previous.keys() - rows.keys():
            if item.covers(key):
                changes[key] = None
        for key, values in changes.items():
            if values is None:
                del previous[key]
            else:
                previous[key] = values
        self.register(item, changes, (len(rows), checksum(rows)))

    def state(self, item):
        """Return sparse raw keys, each with the manifest slice that wrote its fact."""
        if item not in self._states:
            result = {}
            for entry in self.tracks[item.track]:
                if entry.available_at > item.available_at:
                    break
                for key, value in self.changes[entry].items():
                    if value is None:
                        result.pop(key, None)
                    else:
                        result[key] = value, entry
            result = {k: pair for k, pair in result.items() if item.covers(k)}
            if item.family in CLASS_FAMILIES and not item.has_class:
                result = {k: ((values[0], None, None, *values[3:]), written)
                          for k, (values, written) in result.items()}
            self._states[item] = result
        return self._states[item]

    def values(self, item, key):
        return self.state(item).get(key, (None, None))

    def verify(self):
        checked = defaultdict(int)
        for item, expected in self.expected.items():
            if item.ingest_status != "accepted":
                continue
            raw = {key: self.values(item, key)[0] for key in self.state(item)}
            if (len(raw), checksum(raw)) != expected:
                raise AssertionError(item)
            checked[item.family] += len(raw)
            self._states.pop(item)
        return dict(checked)

    def activate_fallback(self, at, *, skipped=0, outage_days=0, gate3_failed=False):
        if not (skipped > 2 or outage_days > 10 or gate3_failed):
            raise ValueError("No observed ADR-0002 trigger")
        if self.fallback_intervals and self.fallback_intervals[-1][1] is None:
            raise ValueError("Fallback already active")
        self.fallback_intervals.append([at, None])
        self.resolve.cache_clear()

    def deactivate_fallback(self, observatorio):
        start, end = self.fallback_intervals[-1]
        captures = [s.cut for s in self.manifest if s.source == "metaxenicas"
                    and s.ingest_status == "accepted" and start <= s.available_at <= observatorio.available_at]
        if (end or observatorio not in self.manifest or observatorio.ingest_status != "accepted"
                or observatorio.source != "observatorio" or observatorio.available_at < start
                or (captures and observatorio.cut < max(captures))):
            raise ValueError("Observatorio has not caught up")
        self.fallback_intervals[-1][1] = observatorio.available_at
        self.resolve.cache_clear()

    @cache
    def resolve(self, family, year, before, source=None, period=0, measures="total_only",
                pin=None, scope="pilot"):
        if before is None and pin is None:
            raise ValueError("A time gate or an explicit snapshot pin is required")
        if measures not in ("total_only", "total_and_class"):
            raise ValueError(measures)
        eligible = [s for s in self.manifest if s.family == family and s.year == year
                    and s.period == period and s.scope == scope and s.ingest_status == "accepted"
                    and (source is None or s.source == source)
                    and (pin is None or s.snapshot_id == pin)
                    and (before is None or s.available_at < before)]
        if family in ("cases", "case_grid", "unlocated_cases") and pin is None and source is None:
            # The query describes the instant just before the half-open cutoff.
            start = next((a for a, b in self.fallback_intervals
                          if a < before and (b is None or before <= b)), None)
            if start is not None and scope == "pilot":
                eligible = [s for s in eligible if s.stage == "closed" or
                            (s.source == "metaxenicas" and s.available_at >= start)]
            else:
                eligible = [s for s in eligible if s.source != "metaxenicas"]
        usable = [s for s in eligible if measures == "total_only" or s.has_class]
        winner = max(usable, key=lambda s: (s.stage == "closed", s.available_at), default=None)
        stale = bool(winner and measures == "total_and_class" and any(
            s.stage == "closed" and not s.has_class and s.available_at > winner.available_at
            for s in eligible))
        return winner, stale

    def save(self, path):
        (path / "fallback_intervals.json").write_text(json.dumps([
            [a.isoformat(), b.isoformat() if b else None] for a, b in self.fallback_intervals]) + "\n")
        manifest = []
        facts = defaultdict(list)
        for idx, s in enumerate(self.manifest):
            audit = self.expected[s]
            fields = {MANIFEST_NAMES.get(k, k): v for k, v in asdict(s).items()}
            manifest.append(dict(**fields, available_at_imputed=s.imputed,
                                 departments_present=[p for p in PILOT if p in s.geography.split(",")],
                                 epi_years_ingested=[s.year] if s.year else [],
                                 cut_epi_year=epi(s.cut)[0] if s.cut else None,
                                 cut_epi_week=epi(s.cut)[1] if s.cut else None,
                                 raw_keys=audit[0] if audit else None,
                                 raw_sha256=audit[1] if audit else None))
            for (district, w), value in sorted(self.changes[s].items()):
                cols = COLUMNS[s.family]
                facts[s.family].append(dict(slice_id=idx, ubigeo=district, epi_week=w,
                    row_state="retracted" if value is None else "present",
                    **dict(zip(cols, value if value is not None else (None,) * len(cols), strict=True))))
        for name, records in {"manifest": manifest, **facts}.items():
            pq.write_table(pa.Table.from_pylist(records), path / f"{name}.parquet", compression="zstd")

    @classmethod
    def load(cls, path: Path):
        store = cls()
        store.fallback_intervals = [[datetime.fromisoformat(a), datetime.fromisoformat(b) if b else None]
                                    for a, b in json.loads((path / "fallback_intervals.json").read_text())]
        revisions = defaultdict(dict)
        for family, cols in COLUMNS.items():
            for row in pq.read_table(path / f"{family}.parquet").to_pylist():
                values = tuple(row[c] for c in cols) if row["row_state"] == "present" else None
                revisions[row["slice_id"]][row["ubigeo"], row["epi_week"]] = values
        for idx, row in enumerate(pq.read_table(path / "manifest.parquet").to_pylist()):
            audit = row.pop("raw_keys"), row.pop("raw_sha256")
            imputed = row.pop("available_at_imputed")
            fields = {name: row[MANIFEST_NAMES.get(name, name)] for name in Slice.__dataclass_fields__}
            s = Slice(**fields)
            assert s.imputed == imputed
            store.register(s, revisions[idx], audit)
        return store
