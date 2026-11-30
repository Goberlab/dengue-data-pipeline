# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1", "pyarrow>=17"]
# ///
"""PROTOTYPE (ticket #10). Compare the national case file's yearly totals with
CDC Perú's published figures, nationally and for the pilot.

Inputs:
  - official_totals.csv (next to this script): figures hand-copied from CDC
    bulletins and salas, each with its source, table and geography basis.
  - the five datosabiertos releases as parquet, written by #9's loader
    (prototypes/case-file-regimes/load.py on branch prototype/case-file-regimes)
    into <data>/prototypes/case-file-regimes/. <data> defaults to the repo's
    data/ folder; set DENGUE_DATA to point elsewhere (e.g. from a worktree).

Prints:
  1. every official figure against the latest release, with the gap;
  2. live year-end vs closed, with net confirmed/probable movement;
  3. CDC's latest closed figure per year and geography against the file;
  4. release-check replay: each release against the CDC closed figures that
     were already published on its release date;
  5. each year's row count in every release, and the 999999 rows;
  6. 2025 rows by onset week (is the last year truncated?).
"""
import os
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DENGUE_DATA", HERE.parents[1] / "data"))
REL = DATA / "prototypes/case-file-regimes"
# Labels are the HTTP Last-Modified dates of each release (#9).
RELEASES = ["2024-07-17", "2024-12-11", "2025-12-16", "2026-10-21", "2026-10-22"]
PILOT = {"14": "LAMBAYEQUE", "20": "PIURA", "24": "TUMBES"}

con = duckdb.connect()
for r in RELEASES:
    path = REL / f"release_{r}.parquet"
    if not path.exists():
        raise SystemExit(f"missing {path}; run #9's load.py first or set DENGUE_DATA")
    con.sql(f"create view r{r.replace('-', '')} as select * from '{path}'")

geo_case = "case substr(ubigeo,1,2) " + " ".join(
    f"when '{k}' then '{v}'" for k, v in PILOT.items()) + " end"
pilot_in = ",".join(f"'{k}'" for k in PILOT)


def counts(view: str) -> str:
    # The 2026-10-21 release has no tipo_dx column (#9); class counts are NULL there.
    has_dx = "tipo_dx" in con.sql(f"select * from {view} limit 0").columns
    c = "sum((tipo_dx='C')::int)" if has_dx else "null::bigint"
    p = "sum((tipo_dx='P')::int)" if has_dx else "null::bigint"
    return f"""
    select ano::int as year, 'PERU' as geo, count(*) as total, {c} as confirmed, {p} as probable
    from {view} group by 1
    union all
    select ano::int, {geo_case}, count(*), {c}, {p}
    from {view} where substr(ubigeo,1,2) in ({pilot_in}) group by 1, 2"""


con.sql(f"create table filecounts as {counts('r20261022')}")
con.sql("create table relcounts as " + " union all ".join(
    f"select '{r}' as release, * from ({counts('r' + r.replace('-', ''))})" for r in RELEASES))
# `published` is a day where the PDF metadata gives one, a month otherwise; month-only
# dates are taken as the 1st, which only matters for the replay in section 4.
con.sql(f"""
create table official as
select *, cast(case when length(published) = 7 then published || '-01' else published end as date) as pub_date
from read_csv('{HERE / 'official_totals.csv'}', header=true, all_varchar=true,
              columns={{'year':'INT','geo':'VARCHAR','vintage':'VARCHAR','source':'VARCHAR',
                        'published':'VARCHAR','geo_basis':'VARCHAR','total':'INT',
                        'confirmed':'INT','probable':'INT','ref':'VARCHAR'}})
""")


def show(rel):
    rel.show(max_rows=200, max_width=250)


print("\n== 1. Every official figure against the file (release 2026-10-22) ==")
show(con.sql("""
select o.year, o.geo, o.vintage, o.source, o.published, o.geo_basis,
       o.total as official, f.total as file, f.total - o.total as diff,
       round(100.0 * (f.total - o.total) / o.total, 1) as pct_of_official
from official o join filecounts f using (year, geo)
order by o.year, o.geo <> 'PERU', o.geo,
         case o.vintage when 'live' then 0 when 'closed' then 1 else 2 end, o.pub_date
"""))

print("\n== 2. Live year-end vs file: net confirmed and probable movement ==")
print("closed_below_live = (file - live) / live; live_above_closed = (live - file) / file.")
print("p_kept_est = (file - live_c) / live_p: share of live probables still in the file IF no")
print("live confirmed case left and none arrived late or moved department; NULL where that fails.")
show(con.sql("""
select o.year, o.geo, o.geo_basis, o.total as live, f.total as file,
       round(100.0 * (f.total - o.total) / o.total, 1) as closed_below_live,
       round(100.0 * (o.total - f.total) / f.total, 1) as live_above_closed,
       o.confirmed as live_c, f.confirmed as file_c, f.confirmed - o.confirmed as d_c,
       o.probable as live_p, f.probable as file_p, f.probable - o.probable as d_p,
       round(100.0 * o.probable / o.total, 1) as live_p_share,
       case when f.confirmed >= o.confirmed
            then round(100.0 * (f.total - o.confirmed) / o.probable, 1) end as p_kept_est
from official o join filecounts f using (year, geo)
where o.vintage = 'live'
order by o.geo <> 'PERU', o.geo, o.year
"""))

print("\n== 3. CDC's latest published closed figure per year and geography vs the file ==")
show(con.sql("""
with latest as (
  select * from official where vintage = 'closed'
  qualify row_number() over (partition by year, geo order by pub_date desc, source) = 1
)
select l.year, l.geo, l.source, l.published, l.total as cdc_latest, f.total as file,
       f.total - l.total as diff,
       (select string_agg(distinct o.total::varchar || ' (' || o.source || ')', ', ')
        from official o where o.vintage = 'closed' and o.year = l.year and o.geo = l.geo
          and o.total <> l.total) as earlier_different
from latest l join filecounts f using (year, geo)
order by l.geo <> 'PERU', l.geo, l.year
"""))

print("\n== 4. Release-check replay: CDC closed figures already published on each release date ==")
print("Each (year, geo) uses the latest closed figure with pub_date <= release date;")
print("same-day ties go to the alphabetically first source (department table before p.1 summary).")
show(con.sql("""
with known as (
  select r.release, o.year, o.geo, o.total, o.source,
         row_number() over (partition by r.release, o.year, o.geo order by o.pub_date desc, o.source) as rn
  from (select distinct release from relcounts) r
  join official o on o.vintage = 'closed' and o.pub_date <= cast(r.release as date)
)
select k.release, k.year, k.geo, k.source, k.total as cdc_known, c.total as release_rows,
       c.total - k.total as diff, round(100.0 * (c.total - k.total) / k.total, 2) as pct
from known k left join relcounts c using (release, year, geo)
where k.rn = 1
order by k.release, k.geo <> 'PERU', k.geo, k.year
"""))
show(con.sql("""
with known as (
  select r.release, o.year, o.geo, o.total,
         row_number() over (partition by r.release, o.year, o.geo order by o.pub_date desc, o.source) as rn
  from (select distinct release from relcounts) r
  join official o on o.vintage = 'closed' and o.pub_date <= cast(r.release as date)
)
select k.release, count(c.total) as checked, sum((c.total = k.total)::int) as exact,
       max(abs(c.total - k.total)) as max_abs_diff,
       round(max(abs(100.0 * (c.total - k.total) / k.total)), 2) as max_abs_pct
from known k left join relcounts c using (release, year, geo)
where k.rn = 1 group by 1 order by 1
"""))

print("\n== 5. Rows per year in each release (national), and ubigeo 999999 rows ==")
cols = ", ".join(
    f"(select count(*) from r{r.replace('-', '')} x where x.ano = y.ano) as \"{r}\"" for r in RELEASES)
show(con.sql(f"""
select y.ano as year, {cols},
       (select count(*) from r20240717 x where x.ano = y.ano and x.ubigeo = '999999') as "999999 in 2024-07-17"
from (select distinct ano from r20240717 union select distinct ano from r20261022) y
where y.ano >= '2008' order by 1
"""))

print("\n== 6. 2025 rows by onset week, file 2026-10-22 (truncation check) ==")
rows = con.sql("select semana::int, count(*) from r20261022 where ano='2025' group by 1 order by 1").fetchall()
print(" ".join(f"{w}:{n}" for w, n in rows))
