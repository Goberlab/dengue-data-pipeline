# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1", "pyarrow>=17"]
# ///
"""PROTOTYPE (ticket #9). Load the live national case file and the four earlier
releases into one parquet per release, all columns as text plus a row number.

Writes to data/prototypes/case-file-regimes/ (gitignored).

`localidad` is free text and some releases leave stray quotes inside it
(`"PSJE. VICTORIA N"51"`), which breaks every standard CSV reader. Every other
column is a code or a fixed label, so each line is split from the left up to
`localidad` and from the right after it; whatever is left is `localidad`.
"""
import csv
import io
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/prototypes/case-file-regimes"
OUT.mkdir(parents=True, exist_ok=True)
PRIOR = ROOT / "data/raw/datosabiertos-dengue-prior-versions-20261123"

RELEASES = {
    # label: (path, delimiter). Labels are the HTTP Last-Modified dates.
    "2024-07-17": (PRIOR / "datos_abiertos_vigilancia_dengue.csv", ","),
    "2024-12-11": (PRIOR / "datos_abiertos_vigilancia_dengue_2000_2023.csv", ","),
    "2025-12-16": (PRIOR / "datos_abiertos_vigilancia_dengue_2000_2024.csv", ";"),
    "2026-10-21": (PRIOR / "datos_abiertos_vigilancia_dengue_2000_2025.csv", ","),
    "2026-10-22": (Path.home() / "Downloads/datos_abiertos_vigilancia_dengue_2000_2025_0.csv", ","),
}


def unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1].replace('""', '"')
    return s


def parse(path: Path, delim: str) -> tuple[list[str], list[list[str]], int]:
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    header = next(csv.reader(io.StringIO(lines[0]), delimiter=delim))
    ncol = len(header)
    rows, bad = [], 0
    if "localidad" in header:
        li = header.index("localidad")
        nright = ncol - li - 1
        for line in lines[1:]:
            if not line:
                continue
            left = line.split(delim, li)
            right = left[-1].rsplit(delim, nright)
            fields = left[:li] + right
            if len(fields) != ncol:
                bad += 1
                continue
            rows.append([unquote(f) for f in fields])
    else:
        for fields in csv.reader(lines[1:], delimiter=delim):
            if len(fields) != ncol:
                bad += 1
                continue
            rows.append(fields)
    return header, rows, bad


for label, (path, delim) in RELEASES.items():
    header, rows, bad = parse(path, delim)
    cols = {"rownum": pa.array(range(1, len(rows) + 1), pa.int32())}
    for j, name in enumerate(header):
        cols[name] = pa.array([r[j] for r in rows], pa.string())
    pq.write_table(pa.table(cols), OUT / f"release_{label}.parquet")
    print(label, len(rows), "rows,", bad, "unparsed lines,", header)
