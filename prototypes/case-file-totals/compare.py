# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1", "pyarrow>=17"]
# ///
"""PROTOTYPE (ticket #10). Compare the national case file's yearly totals with
CDC Perú's published figures, nationally and for the pilot.

Inputs:
  - official_totals.csv (next to this script): figures hand-copied from CDC
    bulletins and salas, each with its source and table.
  - the five datosabiertos releases as parquet, written by
    prototypes/case-file-regimes/load.py into data/prototypes/case-file-regimes/.

Prints:
  1. every official figure against the live file, with the gap;
  2. live year-end vs closed, by year and geography, with confirmed/probable
     movement where both sides have it;
  3. each year's row count in every release (does a year move once published?);
  4. 2025 rows by onset week (is the last year truncated?).
"""
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REL = ROOT / "data/prototypes/case-file-regimes"
RELEASES = ["2024-07-17", "2024-12-11", "2025-12-16", "2026-10-21", "2026-10-22"]
PILOT = {"14": "LAMBAYEQUE", "20": "PIURA", "24": "TUMBES"}

con = duckdb.connect()
for r in RELEASES:
    path = REL / f"release_{r}.parquet"
    if not path.exists():
        raise SystemExit(f"missing {path}; run prototypes/case-file-regimes/load.py first")
    con.sql(f"create view r{r.replace('-', '')} as select * from '{path}'")

geo_case = "case substr(ubigeo,1,2) " + " ".join(
    f"when '{k}' then '{v}'" for k, v in PILOT.items()) + " end"

# File counts per year x geo, live release (2026-10-22). PERU = every row.
con.sql(f"""
create table filecounts as
select ano::int as year, 'PERU' as geo, count(*) as total,
       sum((tipo_dx='C')::int) as confirmed, sum((tipo_dx='P')::int) as probable
from r20261022 group by 1
union all
select ano::int, {geo_case}, count(*), sum((tipo_dx='C')::int), sum((tipo_dx='P')::int)
from r20261022 where substr(ubigeo,1,2) in ({",".join(f"'{k}'" for k in PILOT)})
group by 1, 2
""")
con.sql(f"create table official as select * from read_csv('{HERE / 'official_totals.csv'}', header=true, all_varchar=false)")

pd_fmt = lambda rel: rel.show(max_rows=200, max_width=250)

print("\n== 1. Every official figure against the file (release 2026-10-22) ==")
pd_fmt(con.sql("""
select o.year, o.geo, o.vintage, o.source, o.published,
       o.total as official, f.total as file, f.total - o.total as diff,
       round(100.0 * (f.total - o.total) / o.total, 1) as pct
from official o join filecounts f using (year, geo)
order by o.year, case o.geo when 'PERU' then 0 else 1 end, o.geo,
         case o.vintage when 'live' then 0 when 'closed' then 1 else 2 end, o.published
"""))

print("\n== 2. Live year-end vs file: confirmed and probable movement ==")
print("(closure confirms some probables and discards others; file = closed database)")
pd_fmt(con.sql("""
select o.year, o.geo, o.total as live, f.total as file,
       round(100.0 * (f.total - o.total) / o.total, 1) as pct,
       o.confirmed as live_c, f.confirmed as file_c, f.confirmed - o.confirmed as d_c,
       o.probable as live_p, f.probable as file_p, f.probable - o.probable as d_p,
       round(100.0 * o.probable / o.total, 1) as live_p_share,
       -- share of live probables still in the file (as C or P), if live confirmed all stay
       round(100.0 * (f.total - o.confirmed) / o.probable, 1) as p_kept
from official o join filecounts f using (year, geo)
where o.vintage = 'live'
order by o.geo <> 'PERU', o.geo, o.year
"""))

print("\n== 2b. Exact matches: closed CDC figures equal to the file's row count ==")
pd_fmt(con.sql("""
select o.vintage, count(*) as figures,
       sum((f.total = o.total)::int) as exact,
       sum((abs(f.total - o.total) <= 2)::int) as within_2,
       max(abs(f.total - o.total)) as max_abs_diff
from official o join filecounts f using (year, geo)
group by 1 order by 1
"""))

print("\n== 3. Rows per year in each release (national) ==")
cols = ", ".join(
    f"(select count(*) from r{r.replace('-', '')} x where x.ano = y.ano) as \"{r}\"" for r in RELEASES)
pd_fmt(con.sql(f"""
select y.ano as year, {cols}
from (select distinct ano from r20261022 where ano >= '2014') y order by 1
"""))

print("\n== 4. 2025 rows by onset week, file 2026-10-22 (truncation check) ==")
rows = con.sql("select semana::int, count(*) from r20261022 where ano='2025' group by 1 order by 1").fetchall()
print(" ".join(f"{w}:{n}" for w, n in rows))
