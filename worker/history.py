"""Source integrity and projection checks for the 2023 to 2025 pilot training window."""

from __future__ import annotations

import csv
import gzip
import hashlib
from collections import Counter
from datetime import datetime
from pathlib import Path

from dengue_panel.manifest import check

from .archive import DEPARTMENTS, weeks

CASE_TAG = "datosabiertos-2026-11"
FILES = (
    (
        "2024-07-17",
        "20261123T015252Z",
        "",
        "53b0759d41c09745f20103435cd91c05c4b0088ddf3cd657a83932fe2551bd42",
    ),
    (
        "2024-12-11",
        "20261123T015252Z",
        "_2000_2023",
        "ba2a1a520635cc2ce8ca88d468b43d1f53231ae6f62e940acce990d10ab93a60",
    ),
    (
        "2025-12-16",
        "20261123T015252Z",
        "_2000_2024",
        "35ec0840afa486992fa552a5762fd19eed332b06a2f1d0ea58af73c95bf6fd71",
    ),
    (
        "2026-10-21",
        "20261123T015252Z",
        "_2000_2025",
        "4a11801dacbbfa135fac931921a0a9b32ef50108cd62fdff2919b07a69bbbaf9",
    ),
    (
        "2026-10-22",
        "20261123T161612Z",
        "_2000_2025_0",
        "7865e8b2f5a7aef1e8dce159444891f2c2e59b311d574f28c55aaca5a9abb8ba",
    ),
)
CLOSED_ID = FILES[-1][0]
CLOSED_AT = datetime.fromisoformat("2026-10-23T05:00:00Z")
PILOT = set(DEPARTMENTS.values())
TOTALS = Path(__file__).resolve().parents[1] / "prototypes/case-file-totals/official_totals.csv"
NATIONAL_CLOSED_YEARS = (2023, 2024, 2025)


def official_totals():
    evidence = {}
    with TOTALS.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["stage"] != "closed" or r["table_type"] != "table":
                continue
            dep = DEPARTMENTS.get(r["geo"], "00" if r["geo"] == "PERU" else None)
            if dep is not None:
                k = int(r["year"]), dep
                evidence[k] = max(evidence.get(k, ("", 0)), (r["published"], int(r["total"])))
    return evidence


def inspect_release(path, expected, roster, *, final=False):
    """Count the published lines, even if the locality text has unbalanced quotes."""
    checksum = hashlib.sha256()
    totals, confirmed, districts = Counter(), Counter(), Counter()
    first = {}
    with gzip.open(path, "rb") as f:
        header = next(f)
        checksum.update(header)
        delim = b";" if b";" in header else b","
        names = next(csv.reader([header.decode("utf-8-sig")], delimiter=delim.decode()))
        # The source fields after localidad are codes or fixed labels. Split from the right.
        indices = [names.index(k) - len(names) for k in ("ano", "ubigeo", "semana")]
        if "tipo_dx" in names:
            indices.append(names.index("tipo_dx") - len(names))
        split = -min(indices)
        for line in f:
            checksum.update(line)
            row = line.rstrip(b"\r\n").rsplit(delim, split)
            y, u, w = (row[i].strip(b'" ') for i in indices[:3])
            year = int(y)
            code = u.decode("ascii").zfill(6)
            dep = code[:2]
            totals[year, "00"] += 1
            # The unknown-place sentinel participates in the national total only.
            # The 2024-12-11 release retracted these rows, not an entire department.
            if code == "999999":
                continue
            check(
                len(code) == 6 and code.isdigit() and 1 <= int(dep) <= 25,
                "Unrecognized district code",
            )
            totals[year, dep] += 1
            if len(indices) == 4:
                klass = row[indices[3]].strip(b'" ')
                check(klass in {b"C", b"P"}, "Unexpected closed case class")
                if klass == b"C":
                    confirmed[year, dep] += 1
            if final and dep in PILOT:
                check(code in roster, "Unknown pilot UBIGEO")
                first[code] = min(first.get(code, year), year)
                if 2022 <= year <= 2025:
                    n = int(w)
                    check(1 <= n <= weeks(year), "Invalid onset week")
                    districts[code, year, n] += 1
    check(checksum.hexdigest() == expected, "Closed source bytes changed")
    if final:
        check(
            all(first.get(u, 9999) < 2022 for u in ("240203", "200115")),
            "Review split-pending status before using this window",
        )
    return totals, confirmed if len(indices) == 4 else None, districts


def check_transition(previous, current, class_counts=False):
    """Fail closed for any national or pilot gap or department-level integrity hold."""
    for k, old in previous.items():
        n = current[k]
        check(old <= 25 or n > 0, f"Vanishing department or year {k}")
        if not class_counts:
            check(old - n <= 25 or 100 * (old - n) <= old, f"Closed annual drop in {k}")


def closed_history(archive, roster):
    totals, confirmed = Counter(), Counter()
    for date, stamp, suffix, source_hash in FILES:
        asset = f"datosabiertos_{stamp}_datos_abiertos_vigilancia_dengue{suffix}.csv.gz"
        path = archive.get(CASE_TAG, asset)
        next_totals, classes, observed = inspect_release(
            path, source_hash, roster, final=date == CLOSED_ID
        )
        check_transition(totals, next_totals)
        totals = next_totals
        if classes is not None:
            check_transition(confirmed, classes, class_counts=True)
            confirmed = classes
    official = official_totals()
    for year in range(2022, 2026):
        for dep in [*sorted(PILOT), "00"]:
            key = (year, dep)
            check(key in official, "Missing external closed total")
            # #10 reconciled a single extra national case in 2025. No pilot discrepancy is accepted.
            expected_gap = 1 if key == (2025, "00") else 0
            check(totals[key] - official[key][1] == expected_gap, f"Reconcile closed total {key}")
    return dict(observed), totals


def national_closed_positives(archive, roster):
    """Read positive closed 2023–2025 counts for districts outside the reviewed pilot.

    Missing line-list rows stay absent. Without a national coverage review those
    cells must remain null rather than becoming recorded zeros.
    """
    date, stamp, suffix, source_hash = FILES[-1]
    check(date == CLOSED_ID, "Closed snapshot pin changed")
    asset = f"datosabiertos_{stamp}_datos_abiertos_vigilancia_dengue{suffix}.csv.gz"
    path = archive.get(CASE_TAG, asset)
    checksum = hashlib.sha256()
    counts = Counter()
    with gzip.open(path, "rb") as f:
        header = next(f)
        checksum.update(header)
        delim = b";" if b";" in header else b","
        names = next(csv.reader([header.decode("utf-8-sig")], delimiter=delim.decode()))
        indices = [names.index(k) - len(names) for k in ("ano", "ubigeo", "semana")]
        split = -min(indices)
        for line in f:
            checksum.update(line)
            row = line.rstrip(b"\r\n").rsplit(delim, split)
            y, u, w = (row[i].strip(b'" ') for i in indices)
            year = int(y)
            code = u.decode("ascii").zfill(6)
            if code == "999999" or year not in NATIONAL_CLOSED_YEARS or code not in roster:
                continue
            week = int(w)
            check(1 <= week <= weeks(year), "Invalid onset week")
            counts[code, year, week] += 1
    check(checksum.hexdigest() == source_hash, "Closed source bytes changed")
    return dict(counts)
