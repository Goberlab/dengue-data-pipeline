"""An immutable delivery manifest, separate from the upstream panel pin."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

TABLES = {
    "training_inputs",
    "training_labels",
    "forecast_inputs",
    "population",
    "closure_state",
    "piura_delay",
}
RETROSPECTIVE_GATES = (
    "inputs:closed_cases",
    "training_labels:closed_cases",
    "inputs:era5_final_as_t_proxy",
)


class FeedError(Exception):
    """The feed could not deliver a verified release."""


class NotReady(FeedError):
    """The verified release cannot be used for the requested job."""


def check(condition: bool, message: str) -> None:
    if not condition:
        raise FeedError(message)


def digest(value: str) -> str:
    check(
        isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value)), "Invalid SHA-256 pin"
    )
    return value


def cutoff(year: int, week: int) -> datetime:
    """Exclusive Sunday 00:00 Lima after the MINSA issue week, in UTC."""

    def start(y: int) -> date:
        jan4 = date(y, 1, 4)
        return jan4 - timedelta(days=jan4.isoweekday() % 7)

    check(1981 <= year <= 9998 and 1 <= week <= 53, "Invalid MINSA epi-week")
    end = start(year) + timedelta(weeks=week)
    check(end <= start(year + 1), f"No SE {week} in {year}")
    return datetime.combine(end, time(5), UTC)


def issue_cutoff(issue_week: str) -> datetime:
    check(
        isinstance(issue_week, str) and bool(re.fullmatch("[0-9]{4}-W[0-9]{2}", issue_week)),
        "Expected a MINSA issue week such as 2026-W48",
    )
    return cutoff(int(issue_week[:4]), int(issue_week[-2:]))


def json_bytes(value: dict) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def read_json(data: bytes) -> dict:
    def unique(items):
        result = {}
        for key, value in items:
            check(key not in result, f"Duplicate JSON key {key!r}")
            result[key] = value
        return result

    try:
        value = json.loads(data, object_pairs_hook=unique)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise FeedError("Invalid release JSON") from exc
    check(isinstance(value, dict), "Expected a JSON object")
    return value


def table_name(name: str) -> str:
    check(
        isinstance(name, str)
        and bool(re.fullmatch(r"[a-z_]+(?:--[A-Za-z0-9_-]{1,64})?\.parquet", name)),
        "Invalid Parquet filename",
    )
    table = name.removesuffix(".parquet").split("--")[0]
    check(table in TABLES, f"Unexpected export {table!r}")
    return table


@dataclass(frozen=True)
class Asset:
    name: str
    sha256: str
    size: int
    rows: int

    def __post_init__(self):
        table_name(self.name)
        digest(self.sha256)
        check(
            type(self.size) is int and self.size > 0 and type(self.rows) is int and self.rows >= 0,
            "Invalid asset size or row count",
        )

    @property
    def table(self) -> str:
        return table_name(self.name)

    def path(self, root: Path) -> Path:
        return root / "objects" / f"{self.sha256}.parquet"


@dataclass(frozen=True)
class ForecastWeeks:
    """Observation weeks requested by the modeler, independent of the issue week."""

    cases: tuple[str, ...]
    era5: tuple[str, ...]

    @classmethod
    def parse(cls, value: dict) -> ForecastWeeks:
        check(
            isinstance(value, dict) and set(value) == {"cases", "era5"},
            "Specify the exact case and ERA5 observation weeks",
        )
        for weeks in value.values():
            check(isinstance(weeks, list) and weeks, "A forecast lookback cannot be empty")
            for week in weeks:
                issue_cutoff(week)
            check(len(set(weeks)) == len(weeks), "Duplicate observation week")
        return cls(tuple(sorted(value["cases"])), tuple(sorted(value["era5"])))


@dataclass(frozen=True)
class Release:
    schema_version: int
    panel_pin: str
    issue_week: str
    training_mode: str | None
    forecast_ready: bool
    assets: tuple[Asset, ...]
    previous: str | None
    forecast_weeks: ForecastWeeks | None = None
    closed_snapshot_id: str | None = None
    k_lag: int | None = None

    def __post_init__(self):
        check(
            type(self.schema_version) is int
            and self.schema_version == (2 if self.training_mode == "closed_retrospective" else 1),
            "Unsupported feed schema for this replay mode. Check the client version.",
        )
        digest(self.panel_pin)
        issue_cutoff(self.issue_week)
        if self.previous is not None:
            digest(self.previous)
        check(
            self.training_mode in (None, "strict_as_of", "closed_retrospective"),
            "Invalid training mode",
        )
        check(type(self.forecast_ready) is bool, "Invalid forecast readiness")
        names = [a.name for a in self.assets]
        check(names == sorted(set(names)), "Asset list must be sorted and unique")
        tables = {a.table for a in self.assets if a.rows > 0}
        check("population" in tables, "Missing eligible population export")
        check({"training_inputs", "forecast_inputs"} & tables, "No inputs in this release")
        if self.training_mode is not None:
            check({"training_inputs", "training_labels"} <= tables, "Incomplete training release")
        if self.training_mode == "closed_retrospective":
            check(
                isinstance(self.closed_snapshot_id, str) and self.closed_snapshot_id.strip(),
                "A retrospective build must pin its closed case snapshot",
            )
            check(type(self.k_lag) is int and self.k_lag in (1, 2), "Invalid retrospective k_lag")
        else:
            check(
                self.k_lag is None and self.closed_snapshot_id is None,
                "Closed-case exceptions require retrospective training",
            )
        if self.forecast_ready:
            check("forecast_inputs" in tables, "Missing forecast inputs")
            check(self.forecast_weeks is not None, "Missing exact forecast observation weeks")
        if self.forecast_weeks:
            check(
                max(*self.forecast_weeks.cases, *self.forecast_weeks.era5) <= self.issue_week,
                "Forecast lookback extends past the issue week",
            )

    @property
    def relaxed_gates(self) -> tuple[str, ...]:
        return RETROSPECTIVE_GATES if self.training_mode == "closed_retrospective" else ()

    @property
    def encoded(self) -> bytes:
        obj = asdict(self)
        if self.forecast_weeks is None:
            del obj["forecast_weeks"]
        if self.k_lag is None:
            del obj["k_lag"], obj["closed_snapshot_id"]
        if self.relaxed_gates:
            obj["relaxed_gates"] = self.relaxed_gates
        return json_bytes(obj)

    @property
    def pin(self) -> str:
        return hashlib.sha256(self.encoded).hexdigest()

    @classmethod
    def read(cls, root: Path, pin: str) -> Release:
        path = root / "manifests" / f"{digest(pin)}.json"
        return cls.decode(path.read_bytes(), pin)

    @classmethod
    def decode(cls, data: bytes, pin: str) -> Release:
        check(hashlib.sha256(data).hexdigest() == pin, "Manifest checksum mismatch")
        obj = read_json(data)
        try:
            if "forecast_weeks" in obj:
                obj["forecast_weeks"] = ForecastWeeks.parse(obj["forecast_weeks"])
            if obj.get("training_mode") == "closed_retrospective":
                check(
                    obj.pop("relaxed_gates", None) == list(RETROSPECTIVE_GATES),
                    "Retrospective gates missing or unknown",
                )
            obj["assets"] = tuple(Asset(**a) for a in obj["assets"])
            release = cls(**obj)
        except (KeyError, TypeError) as exc:
            raise FeedError("Malformed release manifest") from exc
        check(release.encoded == data, "Noncanonical release manifest")
        return release

    def reason(self, purpose: str, now: datetime) -> str | None:
        if purpose == "training":
            return None if self.training_mode else "Training has not cleared validation"
        check(purpose == "forecast", "Expected training or forecast")
        if not self.forecast_ready:
            return "Forecasting has not cleared validation"
        start = issue_cutoff(self.issue_week)
        if now < start:
            return f"The forecast cutoff for {self.issue_week} has not passed"
        if now >= start + timedelta(weeks=1):
            return f"Stale forecast inputs for {self.issue_week}"
        return None
