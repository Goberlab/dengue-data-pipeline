# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow>=17", "xlrd>=2"]
# ///
"""PROTOTYPE (ticket #11). Load the national case file and INEI's SISCONCODE
code lists into parquet under data/prototypes/ubigeo-validity/ (gitignored).

Data lives in the repo's data/ folder (gitignored). Set DENGUE_DATA when
running from a worktree that has no data/ folder.

`localidad` is free text with stray quotes, so each case-file line is split
from the left up to `localidad` and from the right after it (same approach as
the #9 prototype).
"""
import csv
import io
import os
import re
from pathlib import Path

import pandas as pd

DATA = Path(os.environ.get("DENGUE_DATA", Path(__file__).resolve().parents[2] / "data"))
RAW = DATA / "raw"
OUT = DATA / "prototypes/ubigeo-validity"
OUT.mkdir(parents=True, exist_ok=True)

CASE_FILE = RAW / "datosabiertos-dengue-current-20261022/datos_abiertos_vigilancia_dengue_2000_2025_0.csv"
SISCON = RAW / "inei-sisconcode-versions"
# SISCONCODE versionId -> (file, year INEI labels it with)
VERSIONS = {1: 2010, 3: 2014, 4: 2015, 5: 2016, 6: 2021, 7: 2022, 8: 2025, 9: 2026}


def load_cases() -> pd.DataFrame:
    lines = CASE_FILE.read_text(encoding="utf-8-sig").splitlines()
    header = next(csv.reader(io.StringIO(lines[0])))
    li = header.index("localidad")
    nright = len(header) - li - 1
    rows, bad = [], 0
    for line in lines[1:]:
        if not line:
            continue
        left = line.split(",", li)
        fields = left[:li] + left[-1].rsplit(",", nright)
        if len(fields) != len(header):
            bad += 1
            continue
        rows.append([f.strip().strip('"') for f in fields])
    df = pd.DataFrame(rows, columns=header)
    df.insert(0, "rownum", range(1, len(df) + 1))
    df["ano"] = df["ano"].astype(int)
    df["semana"] = df["semana"].astype(int)
    print(f"case file: {len(df):,} rows, {bad} unparsed lines")
    return df


def split_code(s):
    s = "" if pd.isna(s) else str(s).strip()
    m = re.match(r"^(\d{2})\s+(.*)$", s)
    return (m.group(1), m.group(2).strip()) if m else (None, None)


def load_sisconcode() -> pd.DataFrame:
    out = []
    for vid, year in VERSIONS.items():
        x = pd.read_excel(SISCON / f"ubigeo_{year}_v{vid}.xls", header=None, dtype=str)
        n = 0
        for _, r in x.iterrows():
            d, dn = split_code(r[1])
            p, pn = split_code(r[4])
            t, tn = split_code(r[5])
            if d and p and t:
                out.append((vid, year, d + p + t, dn, pn, tn))
                n += 1
        print(f"SISCONCODE v{vid} ({year}): {n} districts")
    return pd.DataFrame(out, columns=["version", "version_year", "ubigeo", "departamento", "provincia", "distrito"])


if __name__ == "__main__":
    load_cases().to_parquet(OUT / "cases.parquet", index=False)
    load_sisconcode().to_parquet(OUT / "sisconcode.parquet", index=False)
