"""Read the private archive and deliver weekly national observations."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from dengue_panel import Build, storage, sync
from dengue_panel.github import ARCHIVE_REPO, FEED_URL, AccessDenied, GitHub, distribute
from dengue_panel.manifest import FeedError, check, cutoff, issue_cutoff, json_bytes
from dengue_panel.publisher import publish
from dengue_panel.validation import INPUT, POPULATION, WEATHER

from . import retrospective as history
from .archive import (
    CLOSED_YEAR,
    DEPARTMENTS,
    WEIGHTS,
    Archive,
    districts_of,
    latest_capture,
    weeks,
)
from .live_sources import daily_root, select_live_capture
from .quality import source_label
from .checkpoint import CHECKPOINT_SHA, Checkpoint
from .climate import national_observations, observations
from .history import CLOSED_AT, CLOSED_ID, national_closed_positives
from .population import coverage as population_coverage
from .population import issue_rows, load_districts
from .population import locate as locate_population
from .fill import CLIMATE_RULES, RECENT_DAYS, fill_recent
from .precip import observations as chirps_observations
from .weather import event, sha
from .cache_files import clean_orphan_parts
from .daily import run_live
from .gdal_env import gdal_error_text
from .national import ensure as ensure_national
from .runtime import LockBusy, backoff_seconds, daily_due, volume_lock
from .weights import locate as locate_weights

HISTORY_START = 2023
FIRST_LIVE = CLOSED_YEAR + 1
# Live releases carry national INEI projections and, when the national ERA5-Land
# queue has complete weeks, weather for every district with climate weights.
VERSION = "national-live-v2"
PILOT_PREFIXES = set(DEPARTMENTS.values())
PENDING_POPULATION = "pending-national-projections"
STALE_AFTER = timedelta(days=10)
WEATHER_SHARE = 0.95
POPULATION_SHARE = 0.99


def shadow_mode() -> bool:
    return os.environ.get("DENGUE_SHADOW_MODE") == "1"


def capture_available_at(value) -> datetime:
    """Daily captures store timestamps as ISO text. Archive captures keep a datetime."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str) and value:
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    raise ValueError(f"Capture timestamp is missing or invalid: {value!r}")


def source_available_at(actualizacion: str) -> datetime:
    """The Observatorio cut is dated by the source update, not by our capture clock."""
    if not actualizacion:
        raise ValueError("Observatorio actualizacion is missing")
    parsed = datetime.fromisoformat(actualizacion)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def capture_digest(live: dict) -> str:
    """Use the capture digest when present. A daily Observatorio record may omit it."""
    digest = live.get("digest")
    if isinstance(digest, str) and len(digest) == 64:
        return digest
    identity = {
        "source": live.get("source") or "observatorio",
        "id": live.get("id"),
        "cut": list(live["cut"]) if live.get("cut") else None,
        "fecha_corte": live.get("fecha_corte"),
        "actualizacion": live.get("actualizacion"),
        "captured_at": live.get("captured_at").isoformat()
        if isinstance(live.get("captured_at"), datetime)
        else live.get("captured_at"),
    }
    if not identity["id"] and not live.get("values"):
        raise ValueError("Observatorio capture has no digest and no capture identity")
    return hashlib.sha256(json_bytes(identity)).hexdigest()


def normalize_live_capture(live: dict) -> dict:
    live = dict(live)
    captured = live.get("captured_at") or live.get("available_at")
    live["captured_at"] = capture_available_at(captured)
    if live.get("actualizacion"):
        live["available_at"] = source_available_at(str(live["actualizacion"]))
    else:
        live["available_at"] = live["captured_at"]
    live["digest"] = capture_digest(live)
    return live


def issue_at(instant: datetime) -> str:
    for year in (instant.year, instant.year - 1):
        for number in range(weeks(year), 0, -1):
            if cutoff(year, number) <= instant:
                return f"{year}-W{number:02}"
    raise ValueError("No eligible MINSA issue week")


def _week_label(year, week):
    return f"{year}-W{week:02}"


def _forecast_weeks(issue_week, live, climate_rows, weather_roster):
    """Pick the cases week and the latest week whose tmean covers the weather roster.

    A filled reanalysis week counts. The last week with cases does not need a
    complete CDS ERA5-Land month when that fill already covers the roster.
    """
    year, week = int(issue_week[:4]), int(issue_week[-2:])
    if live:
        cut_year, cut_week = min(live["cut"], (year, week))
        cases = _week_label(cut_year, cut_week)
    else:
        cases = issue_week
    era5 = None
    needed = max(1, int(len(weather_roster) * WEATHER_SHARE)) if weather_roster else 1
    for y in range(year, HISTORY_START - 1, -1):
        last = week if y == year else weeks(y)
        for w in range(last, 0, -1):
            covered = sum((u, y, w) in climate_rows for u in weather_roster)
            if covered >= needed:
                era5 = _week_label(y, w)
                break
        if era5:
            break
    return cases, era5


def _population_rows(base, roster, weather_roster, issue_week, gate, catalog=None):
    if catalog:
        rows = issue_rows(catalog, roster, issue_week, gate)
        report = population_coverage(roster, catalog)
        event(
            "population-coverage",
            roster=report["roster"],
            with_population=report["with_population"],
            missing=report["missing"][:20],
            share=round(report["share"], 4),
        )
        check(report["share"] >= POPULATION_SHARE or not roster, "National population coverage too low")
        return rows
    year, week = int(issue_week[:4]), int(issue_week[-2:])
    s = {"issue_epi_year": year, "issue_epi_week": week}
    previous = [
        dict(row, **s)
        for row in base.table("population").to_pylist()
        if row["issue_epi_year"] == int(base.issue_week[:4])
        and row["issue_epi_week"] == int(base.issue_week[-2:])
        and row["available_at"] < gate
    ]
    by_district = {}
    for row in previous:
        by_district.setdefault(row["ubigeo"], []).append(row)
    check(weather_roster <= set(by_district), "Incomplete projection roster")
    stamp = max(row["available_at"] for row in previous)
    rows = []
    for ubigeo in sorted(roster):
        if ubigeo in by_district:
            rows.extend(by_district[ubigeo])
            continue
        rows.append(
            {
                **s,
                "ubigeo": ubigeo,
                "reference_year": year,
                "population": None,
                "population_release_id": PENDING_POPULATION,
                "available_at": stamp,
            }
        )
    return rows


def export(
    folder: Path,
    base: Build,
    archive: Archive | None,
    checkpoint: Checkpoint,
    climate: Path,
    issue_week: str,
    *,
    training_weather=None,
    chirps: Path | None = None,
    population_catalog=None,
    national_weights: Path | None = None,
    chirps_weights: Path | None = None,
):
    """Stitch a new national issue from reviewed input formats."""
    shadow = shadow_mode()
    if shadow:
        check(
            not base.release.forecast_ready,
            "Do not replace an approved build with a shadow export",
        )
    check(base.issue_week <= issue_week, "Refusing a previous issue")
    gate = issue_cutoff(issue_week)
    year, week = int(issue_week[:4]), int(issue_week[-2:])
    check(year in (2026, 2027), "Review pilot calendar rollover before extending the feed")
    s = {"issue_epi_year": year, "issue_epi_week": week}
    weather_roster = set(checkpoint.info["roster"])
    check(len(weather_roster) == 116, "Incomplete projection roster")
    pilot_roster = set(weather_roster)
    if archive and daily_root():
        live = select_live_capture(archive, gate)
    else:
        live = latest_capture(archive, gate) if archive else None
        if live is not None:
            live = dict(live)
            live.setdefault("source", "observatorio")
            live.setdefault("has_case_class", True)
            live.setdefault("cut_at", live.get("fecha_corte"))
    if live is not None:
        live = normalize_live_capture(live)
    if live and live.get("actualizacion"):
        published = datetime.fromisoformat(live["actualizacion"]).date()
        age = gate.astimezone(UTC).date() - published
        if age > STALE_AFTER:
            event(
                "observatorio-archive-stale",
                actualizacion=live["actualizacion"],
                fecha_corte=live.get("fecha_corte"),
                cut=live["cut"],
                available_at=live["available_at"].date().isoformat(),
                captured_at=live["captured_at"].isoformat(),
                age_days=age.days,
            )
    retained = {}
    if live is None:
        check(issue_week == base.issue_week, "Archive required to advance the issue")
        for batch in base.batches("forecast_inputs"):
            for row in batch.to_pylist():
                if row["epi_year"] >= FIRST_LIVE:
                    retained[row["ubigeo"], row["epi_year"], row["epi_week"]] = row
        roster = {row["ubigeo"] for row in retained} or weather_roster
    else:
        roster = districts_of(live)
        check(weather_roster <= roster, "Live capture is missing a pilot district")
    catalog = population_catalog
    if catalog is None:
        pop_path = locate_population(Path(os.environ.get("DENGUE_STATE", "/data/panel")))
        catalog = load_districts(pop_path) if pop_path else None
    candidates = _population_rows(base, roster, weather_roster, issue_week, gate, catalog)
    weights_path = national_weights or locate_weights(
        Path(os.environ.get("DENGUE_STATE", "/data/panel")), "weights_era5_land.parquet"
    )
    national_dir = climate / "national"
    if weights_path and national_dir.is_dir():
        climate_rows, climate_stamps = national_observations(
            weights_path, national_dir, gate, roster
        )
        weather_roster = {u for u, _, _ in climate_rows} or set(roster) or pilot_roster
    else:
        climate_rows, climate_stamps = observations(checkpoint, climate, gate, pilot_roster)
    fill_cache = Path(os.environ.get("DENGUE_STATE", "/data/panel")) / "climate-fill"
    before_fill = sum(1 for key in climate_rows if live and key[1:] == tuple(live["cut"]))
    climate_rows = fill_recent(
        climate_rows,
        roster,
        weights_path,
        fill_cache,
        gate,
    )
    after_fill = sum(1 for key in climate_rows if live and key[1:] == tuple(live["cut"]))
    if live:
        event(
            "climate-fill-coverage",
            cut=live["cut"],
            before=before_fill,
            after=after_fill,
            roster=len(roster),
        )
        weather_roster = {u for u, _, _ in climate_rows} or weather_roster
    chirps_rows = {}
    chirps_root = chirps or Path(os.environ.get("DENGUE_CHIRPS", "/data/chirps"))
    chirps_weight_path = chirps_weights or locate_weights(
        Path(os.environ.get("DENGUE_STATE", "/data/panel")), "weights_chirps.parquet"
    )
    if chirps_weight_path and chirps_root.is_dir():
        chirps_rows, _ = chirps_observations(chirps_weight_path, chirps_root, gate, roster)
    check(history.approved() and CLOSED_AT < gate, "Reviewed closed baseline unavailable")
    reviewed = checkpoint.reviewed(pilot_roster)
    review_hash = sha(history.REVIEW)
    closed_extra = {}
    extra_roster = roster - pilot_roster
    if archive and extra_roster:
        try:
            closed_extra = national_closed_positives(archive, extra_roster)
        except (FeedError, OSError, ValueError) as exc:
            event("closed-national-unavailable", error=type(exc).__name__)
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
                    if u in pilot_roster:
                        case = {
                            "cases_total": history.cell(reviewed[0], pilot_roster, k),
                            "cases_status": "recorded",
                            "cases_resolved_snapshot_id": CLOSED_ID,
                            "cases_resolved_available_at": CLOSED_AT,
                            "cases_coverage_review": review_hash,
                        }
                    elif k in closed_extra:
                        case = {
                            "cases_total": closed_extra[k],
                            "cases_status": "recorded",
                            "cases_resolved_snapshot_id": CLOSED_ID,
                            "cases_resolved_available_at": CLOSED_AT,
                        }
                    else:
                        case = {
                            "cases_total": None,
                            "cases_status": "not_covered",
                            "cases_resolved_snapshot_id": None,
                            "cases_resolved_available_at": None,
                        }
                elif live is None:
                    check(k in retained, "Missing previously published open-year cell")
                    kept = dict(retained[k])
                    kept.setdefault("ptot_chirps", None)
                    kept.setdefault("chirps_resolved_available_at", None)
                    kept.setdefault("climate_stage", None)
                    kept.setdefault("rain_stage", None)
                    kept.setdefault("climate_late_capture", None)
                    for field in (
                        "cases_confirmed",
                        "cases_probable",
                        "cases_source",
                        "cases_source_label",
                        "cases_cut_at",
                        "cases_cut_epi_year",
                        "cases_cut_epi_week",
                    ):
                        kept.setdefault(field, None)
                    batch.append(kept)
                    continue
                else:
                    pair = live["values"].get(k)
                    # A covered matrix cell of 0 is a recorded zero. A missing cell stays null.
                    total = sum(pair) if pair is not None else None
                    source = live.get("source") or "observatorio"
                    case = {
                        "cases_total": total,
                        "cases_status": "not_covered" if pair is None else "recorded",
                        "cases_resolved_snapshot_id": live["id"] if pair is not None else None,
                        "cases_resolved_available_at": live["available_at"]
                        if pair is not None
                        else None,
                        "cases_confirmed": pair[0] if pair is not None and live.get("has_case_class", True) else None,
                        "cases_probable": pair[1] if pair is not None and live.get("has_case_class", True) else None,
                        "cases_source": source if pair is not None else None,
                        "cases_source_label": source_label(live) if pair is not None else None,
                        "cases_cut_at": live.get("cut_at") if pair is not None else None,
                        "cases_cut_epi_year": live["cut"][0] if pair is not None else None,
                        "cases_cut_epi_week": live["cut"][1] if pair is not None else None,
                    }
                wx = climate_rows.get(k)
                rain = chirps_rows.get(k)
                count += int(wx is not None)
                batch.append(
                    {
                        **s,
                        "ubigeo": u,
                        "epi_year": y,
                        "epi_week": w,
                        **case,
                        **(wx or dict.fromkeys(WEATHER)),
                        "climate_stage": None
                        if wx is None
                        else wx.get("climate_stage") or "final",
                        "climate_late_capture": None
                        if wx is None
                        else bool(wx.get("climate_late_capture")),
                        "ptot_chirps": (
                            rain["ptot_chirps"]
                            if rain is not None
                            else wx.get("ptot_era5")
                            if wx is not None and wx.get("climate_stage") == "reanalisis"
                            else None
                        ),
                        "rain_stage": (
                            "preliminar"
                            if rain is not None and str(rain.get("chirps_stage", "")).startswith("prelim")
                            else "final"
                            if rain is not None
                            else "reanalisis"
                            if wx is not None and wx.get("climate_stage") == "reanalisis"
                            else None
                        ),
                        "chirps_resolved_available_at": None
                        if rain is None
                        else rain["chirps_resolved_available_at"],
                    }
                )
                for field in (
                    "cases_confirmed",
                    "cases_probable",
                    "cases_source",
                    "cases_source_label",
                    "cases_cut_at",
                    "cases_cut_epi_year",
                    "cases_cut_epi_week",
                ):
                    batch[-1].setdefault(field, None)
        save(
            f"forecast_inputs--{y}",
            batch,
            dict(
                INPUT,
                era5_source_hashes=pa.list_(pa.string()),
                cases_coverage_review=pa.string(),
                ptot_chirps=pa.float64(),
                climate_stage=pa.string(),
                climate_late_capture=pa.bool_(),
                rain_stage=pa.string(),
                chirps_resolved_available_at=pa.timestamp("us", tz="UTC"),
                cases_confirmed=pa.int32(),
                cases_probable=pa.int32(),
                cases_source=pa.string(),
                cases_source_label=pa.string(),
                cases_cut_at=pa.string(),
                cases_cut_epi_year=pa.int16(),
                cases_cut_epi_week=pa.int8(),
            ),
        )
    evidence = {
        "version": VERSION,
        "issue_week": issue_week,
        "observatorio": capture_digest(live) if live else {"unchanged_from": base.pin},
        "cases_source": None if not live else live.get("source") or "observatorio",
        "cases_fallback": None if not live else live.get("fallback_reasons"),
        "historical_checkpoint": CHECKPOINT_SHA,
        "weights": WEIGHTS,
        "national_weights": None if not weights_path else sha(weights_path),
        "population_release": None if not catalog else "inei-proyecciones-2018-2026",
        "weather": climate_stamps,
        "climate_rules": CLIMATE_RULES,
        "closed_review": review_hash,
        "closed_sources": [r[-1] for r in history.FILES],
        "exports": files,
        "districts": len(roster),
    }
    if base.release.training_mode:
        files.update(history.retain_training(base, folder))
        evidence["history_from"] = base.release.panel_pin
    elif training_weather is not None:
        files.update(
            history.write_frames(folder, checkpoint, weather_roster, training_weather, reviewed)
        )
    panel_pin = hashlib.sha256(json_bytes(evidence)).hexdigest()
    cases_week, era5_week = _forecast_weeks(issue_week, live, climate_rows, weather_roster)
    ready = bool(not shadow and live is not None and era5_week and cases_week)
    metadata = {
        "schema_version": 1,
        "panel_pin": panel_pin,
        "issue_week": issue_week,
        "files": files,
        "forecast_ready": ready,
        "training_mode": None,
    }
    if ready:
        metadata["forecast_weeks"] = {"cases": [cases_week], "era5": [era5_week]}
    if "training_labels.parquet" in files:
        metadata.update(
            schema_version=2,
            training_mode="closed_retrospective",
            k_lag=history.LAG,
            closed_snapshot_id=history.CLOSED_ID,
        )
    (folder / "release.json").write_bytes(json_bytes(metadata))
    event(
        "live-checked" if ready else "shadow-checked",
        issue=issue_week,
        cut=live["cut"] if live else None,
        weather_rows=count,
        districts=len(roster),
        available_at=live["available_at"].date().isoformat() if live else None,
        captured_at=live["captured_at"].isoformat() if live else None,
        forecast_ready=ready,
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


def climate_fingerprint(base, issue: str) -> dict:
    """Count published climate rows, omissions and late captures by epi-week."""
    gate = issue_cutoff(issue)
    horizon = gate.date() - timedelta(days=RECENT_DAYS)
    weeks_seen: dict[str, dict] = {}
    names = set(next(base.batches("forecast_inputs")).schema.names)
    columns = [name for name in ("epi_year", "epi_week", "tmean", "climate_late_capture") if name in names]
    for batch in base.batches("forecast_inputs", columns=columns):
        for row in batch.to_pylist():
            year, week = int(row["epi_year"]), int(row["epi_week"])
            stop = cutoff(year, week)
            if stop > gate or stop.date() < horizon:
                continue
            label = _week_label(year, week)
            slot = weeks_seen.setdefault(
                label,
                {"rows": 0, "filled": 0, "null_tmean": 0, "late_capture": 0, "skipped_late": 0},
            )
            slot["rows"] += 1
            if row.get("tmean") is None:
                slot["null_tmean"] += 1
                slot["skipped_late"] += 1
            else:
                slot["filled"] += 1
            if row.get("climate_late_capture"):
                slot["late_capture"] += 1
    omitted = sorted(label for label, slot in weeks_seen.items() if slot["null_tmean"])
    return {
        "rules": CLIMATE_RULES,
        "issue": issue,
        "weeks": weeks_seen,
        "omitted_weeks": omitted,
    }


def _read_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text())


def fingerprint_unchanged(root: Path, base, issue: str) -> bool:
    """True when the published pin already records the current climate inputs."""
    stored = _read_json(root / "climate-fingerprint.json")
    if not stored or stored.get("pin") != base.pin or stored.get("rules") != CLIMATE_RULES:
        return False
    published = climate_fingerprint(base, issue)
    return stored.get("weeks") == published["weeks"] and stored.get("issue") == issue


def climate_needs_republish(root: Path, base, issue: str) -> bool:
    """Republish when current rules can fill weeks the published pin omitted."""
    if fingerprint_unchanged(root, base, issue):
        return False
    published = climate_fingerprint(base, issue)
    stored = _read_json(root / "climate-fingerprint.json")
    if stored and stored.get("rules") != CLIMATE_RULES:
        return True
    if stored and stored.get("pin") == base.pin and stored.get("rules") == CLIMATE_RULES:
        return stored.get("weeks") != published["weeks"]
    return bool(published["omitted_weeks"])


def write_climate_fingerprint(root: Path, base, issue: str, pin: str) -> None:
    payload = climate_fingerprint(base, issue)
    payload["pin"] = pin
    (root / "climate-fingerprint.json").write_text(json.dumps(payload, indent=2) + "\n")


def force_issue_token(cli_issue: str | None = None) -> str | None:
    raw = cli_issue or os.environ.get("DENGUE_FORCE_ISSUE")
    if not raw:
        return None
    return raw.strip()


def force_issue_requested(issue: str, token: str | None) -> bool:
    if not token:
        return False
    requested = token.split("@", 1)[0]
    if requested != issue:
        event("force-issue-ignored", requested=requested, issue=issue)
        return False
    return True


def force_republish(root: Path, base, issue: str, token: str | None) -> bool:
    """Force a new pin only when the published climate fingerprint changed."""
    if not force_issue_requested(issue, token):
        return False
    if fingerprint_unchanged(root, base, issue):
        event("force-skipped: fingerprint unchanged", issue=issue, pin=base.pin)
        return False
    return True


def refresh(root: Path, climate: Path, now: datetime, *, force_issue: str | None = None):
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
    weather_roster = set(checkpoint.info["roster"])
    if base.release.training_mode is None and history.approved():
        # Backfills after the current cutoff can only enter retrospective history.
        # The strict input branch independently selects captures before its cutoff.
        captured, _ = observations(checkpoint, climate, now, weather_roster)
        if history.complete(captured, weather_roster):
            training_weather = captured
        else:
            event("training-backfill", weather_rows=len(captured), districts=len(weather_roster))
    reviewed = "cases_coverage_review" in next(base.batches("forecast_inputs")).schema.names
    published = base.table("population").to_pylist()
    published_ids = {row["ubigeo"] for row in published}
    needs_national = archive is not None and (
        not any(u[:2] not in PILOT_PREFIXES for u in published_ids)
        or any(
            row["population"] is None and row["ubigeo"][:2] not in PILOT_PREFIXES for row in published
        )
    )
    needs_ready = (not shadow_mode()) and not base.release.forecast_ready
    daily = daily_root()
    needs_daily = False
    if daily and daily.is_dir():
        reports = sorted(daily.glob("daily-report-*.json"))
        marker = root / "daily-published.json"
        latest = reports[-1] if reports else None
        previous = json.loads(marker.read_text()).get("report") if marker.is_file() else None
        if latest and latest.name != previous:
            report = json.loads(latest.read_text())
            needs_daily = report.get("primary_if_published") not in (None, "none")
    token = force_issue_token(force_issue)
    needs_climate = climate_needs_republish(root, base, issue)
    forced = force_republish(root, base, issue, token)
    if (
        base.issue_week == issue
        and training_weather is None
        and reviewed
        and not needs_national
        and not needs_ready
        and not needs_daily
        and not needs_climate
        and not forced
    ):
        if not (root / "climate-fingerprint.json").is_file():
            write_climate_fingerprint(root, base, issue, base.pin)
        event("up-to-date", issue=issue, pin=base.pin, climate_rules=CLIMATE_RULES)
        return
    if needs_climate or forced:
        event(
            "republish",
            issue=issue,
            pin=base.pin,
            climate=needs_climate,
            forced=forced,
            climate_rules=CLIMATE_RULES,
        )
    with tempfile.TemporaryDirectory(dir=root, prefix=".panel-stage-") as tmp:
        staging = Path(tmp)
        export(
            staging, base, archive, checkpoint, climate, issue, training_weather=training_weather
        )
        pin = promote(staging, base)
    installed = sync(FEED_URL, cache=cache)
    check(installed.pin == pin, "New release not visible to independent fetch")
    event("published", issue=issue, pin=pin, ready_for=installed.receipt()["ready_for"])
    write_climate_fingerprint(root, installed, issue, pin)
    daily = daily_root()
    if daily and daily.is_dir():
        reports = sorted(daily.glob("daily-report-*.json"))
        if reports:
            (root / "daily-published.json").write_text(
                json.dumps({"report": reports[-1].name, "pin": pin}) + "\n"
            )


def prepare_national(root: Path) -> bool:
    try:
        ensure_national(root)
        return True
    except Exception as exc:  # noqa: BLE001 - keep the worker alive for the next retry
        event(
            "national-reference-failed",
            error=type(exc).__name__,
            message=str(exc),
            gdal=gdal_error_text(exc),
            traceback=traceback.format_exc(),
        )
        return False


def run_daily(root: Path) -> dict | None:
    archive = Path(os.environ.get("DENGUE_DAILY_CAPTURES", str(root / "daily-archive")))
    archive.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("DENGUE_DAILY_CAPTURES", str(archive))
    try:
        report = run_live(archive)
        event("daily-run-complete", primary=report.get("primary_if_published"), stamp=report.get("stamp"))
        return report
    except Exception as exc:  # noqa: BLE001
        event(
            "daily-run-failed",
            error=type(exc).__name__,
            message=str(exc),
            traceback=traceback.format_exc(),
        )
        return None


def publication_held(exc: BaseException) -> None:
    match = re.search(r"HTTP (\d{3})", str(exc)) if isinstance(exc, FeedError) else None
    stack = traceback.extract_tb(exc.__traceback__)
    event(
        "publication-held",
        error=type(exc).__name__,
        module=type(exc).__module__,
        message=str(exc),
        http_status=int(match[1]) if match else None,
        operation=stack[-2].name if len(stack) > 1 else stack[-1].name,
        line=stack[-2].lineno if len(stack) > 1 else stack[-1].lineno,
    )


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="Publish the national live panel.")
    parser.add_argument(
        "--force-issue",
        help="Re-export this issue week when its climate fingerprint changed. Also accepted as DENGUE_FORCE_ISSUE.",
    )
    args = parser.parse_args(argv)
    root = Path(os.environ.get("DENGUE_STATE", "/data/panel"))
    climate = Path(os.environ.get("DENGUE_WEATHER", "/data/weather"))
    root.mkdir(parents=True, exist_ok=True)
    removed = clean_orphan_parts(root)
    if removed:
        event("national-cache-parts-removed", files=removed)
    failures = 0
    last_daily = None
    national_ready = False
    while True:
        try:
            with volume_lock(root, timeout=60):
                if not national_ready:
                    national_ready = prepare_national(root)
                if daily_due(last_run=last_daily):
                    run_daily(root)
                    last_daily = datetime.now(UTC)
                with storage.writing(root):
                    refresh(root, climate, datetime.now(UTC), force_issue=args.force_issue)
            if not national_ready:
                failures += 1
                interval = backoff_seconds(failures)
            else:
                failures = 0
                interval = 3600
        except LockBusy:
            event("runtime-lock-busy")
            failures += 1
            interval = backoff_seconds(failures)
        except Exception as exc:  # noqa: BLE001 - provider exceptions can include signed URLs
            publication_held(exc)
            failures += 1
            interval = backoff_seconds(failures)
        time.sleep(interval)


if __name__ == "__main__":
    main()
