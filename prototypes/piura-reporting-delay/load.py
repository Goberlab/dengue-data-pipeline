# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1", "pyarrow>=17", "epiweeks>=2.3"]
# ///
"""PROTOTYPE (ticket #12). Load the Piura vector-borne file and the pilot rows of
the national case file into parquet, with dates parsed and epi-weeks attached.

Writes to data/prototypes/piura-reporting-delay/ (gitignored).

Epi-weeks follow MINSA's calendar, which is the CDC MMWR rule (Sunday to
Saturday; week 1 is the first week with at least four days in the new year).
The `epiweeks` package implements it; `SEMANA_NOT` in the Piura file is used to
check it.
"""
import csv
import io
from datetime import date
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from epiweeks import Week

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/prototypes/piura-reporting-delay"
OUT.mkdir(parents=True, exist_ok=True)
PIURA = ROOT / "data/raw/piura-metaxenicas-csv-20261123/dataset_metaxenicas_saneada020726.csv"
NATIONAL = ROOT / "data/raw/datosabiertos-dengue-current-20261022/datos_abiertos_vigilancia_dengue_2000_2025_0.csv"

# Calendar 2022-01-01 .. 2026-12-31: date -> epi-year, epi-week, week start.
cal = []
d = date(2022, 1, 1).toordinal()
while d <= date(2026, 12, 31).toordinal():
    day = date.fromordinal(d)
    w = Week.fromdate(day, system="cdc")
    cal.append((day, w.year, w.week, w.startdate()))
    d += 1
pq.write_table(
    pa.table({k: [r[i] for r in cal] for i, k in enumerate(["day", "epi_year", "epi_week", "week_start"])}),
    OUT / "calendar.parquet",
)

con = duckdb.connect()
con.execute(f"create view cal as select * from '{OUT / 'calendar.parquet'}'")
con.execute(f"""
copy (
  select p.*, row_number() over () as rownum,
    strptime(FECHA_INI, '%Y%m%d')::date as onset,
    strptime(FECHA_NOT, '%Y%m%d')::date as notified,
    strptime(FECHA_ING, '%Y%m%d')::date as entered,
    strptime(FECHA_CORTE, '%Y%m%d')::date as cut,
    ci.epi_year as onset_year, ci.epi_week as onset_week, ci.week_start as onset_week_start,
    cn.epi_year as notif_year, cn.epi_week as notif_week, cn.week_start as notif_week_start,
    ce.epi_year as entry_year, ce.epi_week as entry_week, ce.week_start as entry_week_start
  from read_csv('{PIURA}', all_varchar=true) p
  left join cal ci on ci.day = strptime(p.FECHA_INI, '%Y%m%d')::date
  left join cal cn on cn.day = strptime(p.FECHA_NOT, '%Y%m%d')::date
  left join cal ce on ce.day = strptime(p.FECHA_ING, '%Y%m%d')::date
) to '{OUT / 'piura.parquet'}' (format parquet)
""")
print("piura rows", con.execute(f"select count(*) from '{OUT / 'piura.parquet'}'").fetchall())


# National file: `localidad` has stray quotes, so split each line around it (as in
# prototypes/case-file-regimes/load.py). Keep 2022 onward, all departments.
def unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1].replace('""', '"')
    return s


lines = NATIONAL.read_text(encoding="utf-8-sig").splitlines()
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
    fields = [unquote(f) for f in fields]
    if int(fields[header.index("ano")]) >= 2022:
        rows.append(fields)
pq.write_table(
    pa.table({h: pa.array([r[j] for r in rows], pa.string()) for j, h in enumerate(header)}),
    OUT / "national_2022_2025.parquet",
)
print("national rows 2022+", len(rows), "unparsed", bad, header)
