"""Daily live-source capture, quality gate and append-only archive.

    uv run --locked --extra worker python -m worker.daily --from-fixtures tests/fixtures/daily

The command never publishes a panel pin. The panel worker reads accepted captures
from DENGUE_DAILY_CAPTURES and falls back to the Observatorio archive.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from .daily_archive import archive_capture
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


def run_fixtures(fixtures: Path, archive_root: Path) -> dict:
    crosswalk = load_crosswalk(fixtures / "crosswalk.json")
    stamp = _stamp()
    report = {"stamp": stamp, "sources": {}}
    sala = evaluate(sala_capture(fixtures / "sala_diaria.json", crosswalk))
    metax = evaluate(metaxenicas_capture(fixtures / "metaxenicas.json"))
    for capture in (sala, metax):
        cut_date = str(capture["fecha_corte"])
        archive_capture(
            archive_root,
            capture["source"].replace("_", "-"),
            cut_date,
            stamp,
            capture,
        )
        report["sources"][capture["source"]] = {
            "quality_ok": capture["quality_ok"],
            "problems": capture["quality_problems"],
            "cut": capture["cut"],
            "source_label": capture["source_label"],
        }
        event(
            "daily-capture",
            source=capture["source"],
            quality_ok=capture["quality_ok"],
            problems=capture["quality_problems"],
        )
    accepted = next(
        (name for name in ("sala_diaria", "metaxenicas") if report["sources"][name]["quality_ok"]),
        "observatorio",
    )
    report["primary_if_published"] = accepted
    report["note"] = (
        "Sala Diaria is archived every run. It becomes the panel source only when "
        "quality passes. Otherwise Metaxénicas is tried, then Observatorio."
    )
    (archive_root / f"daily-report-{stamp}.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-fixtures", type=Path, required=True)
    parser.add_argument("--archive", type=Path, default=Path("data/daily-archive"))
    args = parser.parse_args(argv)
    args.archive.mkdir(parents=True, exist_ok=True)
    report = run_fixtures(args.from_fixtures, args.archive)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
