"""Daily live-source capture, quality gate and append-only archive.

    uv run --locked --extra worker python -m worker.daily --from-fixtures tests/fixtures/daily
    uv run --locked --extra worker python -m worker.daily --live

The command never publishes a panel pin by itself. The panel worker reads accepted
captures from DENGUE_DAILY_CAPTURES and falls back through the source order.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from .daily_archive import archive_attempt, archive_capture, has_quality_capture
from .live_download import PageParseError, capture_page
from .metaxenicas import capture_from_fixture as metaxenicas_capture
from .quality import failures, source_label
from .sala_diaria import capture_from_fixture as sala_capture
from .sala_diaria import load_crosswalk
from .weather import event


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def evaluate(capture: dict) -> dict:
    problems = list(capture.get("defects") or []) + failures(capture)
    capture = dict(capture)
    capture["quality_ok"] = not problems
    capture["quality_problems"] = problems
    capture["source_label"] = source_label(capture) if capture.get("cut") else None
    return capture


def _page_only(capture: dict) -> bool:
    return (
        capture.get("source") == "sala_diaria"
        and capture.get("layer") != "daily_advance"
        and (
            capture.get("layer") == "page_cut"
            or (
                capture.get("national_total") is None
                and not (capture.get("values") or {})
            )
        )
    )


def _store(archive_root: Path, capture: dict, stamp: str, report: dict) -> None:
    cut_date = str(capture["fecha_corte"])
    source = capture["source"].replace("_", "-")
    if _page_only(capture) and has_quality_capture(archive_root, source, cut_date):
        archive_attempt(archive_root, source, cut_date, stamp, capture)
        event(
            "daily-capture-attempt",
            source=capture["source"],
            fecha_corte=cut_date,
            kept_quality_ok=True,
        )
    else:
        archive_capture(archive_root, source, cut_date, stamp, capture)
    report["sources"][capture["source"]] = {
        "quality_ok": capture["quality_ok"],
        "problems": capture["quality_problems"],
        "cut": capture["cut"],
        "source_label": capture["source_label"],
        "fecha_corte": capture.get("fecha_corte"),
        "digest": capture.get("digest"),
        "status": capture.get("http_status"),
        "bytes": capture.get("page_bytes"),
        "selector": (capture.get("selectors") or {}).get("kpi")
        or ("#tab-kpi_row" if capture.get("layer") == "page_cut" else None),
    }
    event(
        "daily-capture",
        source=capture["source"],
        quality_ok=capture["quality_ok"],
        problems=capture["quality_problems"],
        fecha_corte=capture.get("fecha_corte"),
        status=capture.get("http_status"),
        bytes=capture.get("page_bytes"),
        selector=(capture.get("selectors") or {}).get("kpi")
        or ("#tab-kpi_row" if capture.get("layer") == "page_cut" else None),
        national_total=capture.get("national_total"),
    )


def _finish(archive_root: Path, stamp: str, report: dict) -> dict:
    accepted = next(
        (
            name
            for name in ("sala_diaria", "metaxenicas", "observatorio")
            if report["sources"].get(name, {}).get("quality_ok")
        ),
        None,
    )
    if accepted is None and report.get("mode") == "fixtures":
        accepted = "observatorio"
    report["primary_if_published"] = accepted or "none"
    report["note"] = (
        "Sala Diaria is archived every run. It becomes the panel source only when "
        "quality passes. Otherwise Metaxénicas is tried, then Observatorio."
    )
    (archive_root / f"daily-report-{stamp}.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    return report


def run_fixtures(fixtures: Path, archive_root: Path) -> dict:
    crosswalk = load_crosswalk(fixtures / "crosswalk.json")
    stamp = _stamp()
    report = {"stamp": stamp, "mode": "fixtures", "sources": {}}
    sala = evaluate(sala_capture(fixtures / "sala_diaria.json", crosswalk))
    metax = evaluate(metaxenicas_capture(fixtures / "metaxenicas.json"))
    for capture in (sala, metax):
        _store(archive_root, capture, stamp, report)
    report["sources"].setdefault(
        "observatorio",
        {"quality_ok": False, "problems": ["fixture run does not fetch Observatorio"], "cut": None},
    )
    return _finish(archive_root, stamp, report)


def latest_sala_advance(archive_root: Path) -> dict | None:
    from .daily_archive import latest_accepted

    capture = latest_accepted(archive_root, "sala_diaria")
    if capture and capture.get("quality_ok") and capture.get("layer") == "daily_advance":
        return capture
    return None


def run_live(archive_root: Path, *, pages: dict[str, str] | None = None) -> dict:
    """Download live cut pages. Tests pass pages= to avoid the network."""
    stamp = _stamp()
    report = {"stamp": stamp, "mode": "live", "sources": {}}
    failures_seen = []
    for source in ("sala_diaria", "metaxenicas", "observatorio"):
        try:
            html = None if pages is None else pages[source]
            capture = evaluate(capture_page(source, html))
            _store(archive_root, capture, stamp, report)
        except Exception as exc:  # noqa: BLE001 - keep the other sources running
            failures_seen.append(source)
            diagnostic = getattr(exc, "diagnostic", {}) if isinstance(exc, PageParseError) else {}
            report["sources"][source] = {
                "quality_ok": False,
                "problems": [type(exc).__name__, str(exc)],
                "cut": None,
                "status": diagnostic.get("status"),
                "bytes": diagnostic.get("bytes"),
                "selector": diagnostic.get("selector"),
            }
            event(
                "daily-capture-failed",
                source=source,
                error=type(exc).__name__,
                message=str(exc),
                status=diagnostic.get("status"),
                bytes=diagnostic.get("bytes"),
                selector=diagnostic.get("selector"),
            )
    if len(failures_seen) == 3:
        event("daily-sources-failed", sources=report["sources"])
    elif not any(report["sources"].get(name, {}).get("quality_ok") for name in ("sala_diaria", "metaxenicas", "observatorio")):
        event(
            "daily-quality-held",
            sources={name: report["sources"].get(name, {}).get("problems") for name in report["sources"]},
        )
    sala = latest_sala_advance(archive_root)
    if sala is None:
        event("daily-sala-missing", archive=str(archive_root))
    else:
        report["sala_advance"] = {
            "fecha_corte": sala.get("fecha_corte"),
            "national_total": sala.get("national_total"),
            "quality_ok": True,
        }
        event(
            "daily-sala-advance",
            fecha_corte=sala.get("fecha_corte"),
            national_total=sala.get("national_total"),
        )
    return _finish(archive_root, stamp, report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-fixtures", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--archive", type=Path, default=Path("data/daily-archive"))
    args = parser.parse_args(argv)
    if not args.from_fixtures and not args.live:
        parser.error("Specify --from-fixtures or --live")
    args.archive.mkdir(parents=True, exist_ok=True)
    report = run_live(args.archive) if args.live else run_fixtures(args.from_fixtures, args.archive)
    print(json.dumps(report, indent=2, default=str))
    return 0 if report.get("primary_if_published") != "none" or args.from_fixtures else 1


if __name__ == "__main__":
    raise SystemExit(main())
