# /// script
# requires-python = ">=3.11"
# dependencies = ["pypdf==6.1.1"]
# ///
"""Rebuild the 2020 to 2025 manifest from the December backfill without changing any snapshot."""

import argparse
import csv
import datetime as dt
import json
from email.utils import parsedate_to_datetime
from pathlib import Path

import archive as a


def verify_calibration(meta: dict) -> None:
    sample = meta["summary"]["available_at_calibration"]["trusted_weeks"]
    files = [r for r in meta["files"] if r.get("epi_week") in sample]
    offsets, lags = [], []
    for r in files:
        modified = parsedate_to_datetime(r["last_modified"])
        made = dt.datetime.fromisoformat(r["pdf_created"] or r["pdf_modified"])
        offsets.append((modified - made).total_seconds())
        lags.append((modified - a._week_closes(r["printed_epi_week"])).total_seconds())
    a.check(
        len(files) == a.PDF_CALIBRATION["sample_size"]
        and max(offsets) == a.PDF_CALIBRATION["max_pdf_lag_seconds"]
        and max(lags) == a.PDF_CALIBRATION["max_week_lag_seconds"],
        "Calibration changed",
    )


def rebuild(folder: Path) -> str:
    prefix = a.PDF_CALIBRATION["snapshot"]
    assets = {r["name"]: r for r in json.loads((folder / "assets.json").read_text())}

    def verify(name: str, size: int, digest: str) -> None:
        asset = assets[name]
        a.check(asset["size"] == size and asset["digest"] == "sha256:" + digest, f"Bad asset {name}")

    def read(name: str) -> bytes:
        data = (folder / name).read_bytes()
        verify(name, len(data), a.sha256(data))
        return data

    meta = json.loads(read(prefix + "_meta.json"))
    verify_calibration(meta)
    files = {r["epi_week"]: r for r in meta["files"] if "epi_week" in r}
    original = csv.DictReader(read(prefix + "_backfill_manifest.csv").decode().splitlines())
    paths = {r["epi_week"]: r for r in original}
    rows = []
    day = a.epi_week_start(2020)
    while day < a.epi_week_start(2026):
        year, week = a.epi_week(day)
        key = f"{year}-SE{week:02d}"
        day += dt.timedelta(weeks=1)
        path = paths[key]
        held = key in files
        a.check(held == (path["held"] == "True"), f"Inventory mismatch for {key}")
        row = {"epi_week": key, "held": held, "url": path["url"], "http_status": path["http_status"]}
        if held:
            row.update(files[key])
            verify(row["asset"], row["bytes"], row["sha256"])
            if not row["printed_epi_week"]:
                # The original parser missed the first page of 2023 SE 29.
                row.update(a.pdf_facts(read(row["asset"])))
            a.check(row["printed_epi_week"], f"No printed week for {key}")
            if row["printed_epi_week"] != key:
                other = files[row["printed_epi_week"]]
                a.check(row["sha256"] == other["sha256"], f"Review mismatched PDF at {key}")
        rows.append(row)
    return a.sala_pdf_manifest(rows)[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="Release inventory, metadata, original manifest and SE 29 PDF"
    )
    print(rebuild(parser.parse_args().folder), end="")
