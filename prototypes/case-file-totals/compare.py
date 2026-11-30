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
  4. release-check replay: each release against the CDC closed figures (from
     tables) already published on its release date, with the proposed statuses;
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
# `published` is the PDF's creation date, or its modification date where it has no
# creation date (`date_basis` says which). Both are lower bounds on when the public
# could see the figure.
con.sql(f"""
create table official as
select *, cast(published as date) as pub_date
from read_csv('{HERE / 'official_totals.csv'}', header=true, all_varchar=true,
              columns={{'year':'INT','geo':'VARCHAR','stage':'VARCHAR','source':'VARCHAR',
                        'published':'VARCHAR','date_basis':'VARCHAR','geo_basis':'VARCHAR',
                        'table_type':'VARCHAR','total':'INT','confirmed':'INT','probable':'INT',
                        'ref':'VARCHAR'}})
""")
# Reference figures for the release check: closed figures from CDC tables only. Summary
# charts and figure labels disagree with CDC's own department tables (2016: 25,187 vs 25,160).
con.sql("create view closed_tables as select * from official where stage = 'closed' and table_type = 'table'")


def show(rel):
    rel.show(max_rows=250, max_width=250)


print("\n== 1. Every official figure against the file (release 2026-10-22) ==")
show(con.sql("""
select o.year, o.geo, o.stage, o.source, o.published, o.geo_basis, o.table_type,
       o.total as official, f.total as file, f.total - o.total as diff,
       round(100.0 * (f.total - o.total) / o.total, 1) as pct_of_official
from official o join filecounts f using (year, geo)
order by o.year, o.geo <> 'PERU', o.geo,
         case o.stage when 'live' then 0 when 'closed' then 1 else 2 end, o.pub_date, o.source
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
where o.stage = 'live'
order by o.geo <> 'PERU', o.geo, o.year
"""))

print("\n== 3. CDC's latest closed figure from a table, per year and geography, vs the file ==")
show(con.sql("""
with latest as (
  select * from closed_tables
  qualify row_number() over (partition by year, geo order by pub_date desc, source) = 1
)
select l.year, l.geo, l.source, l.published, l.total as cdc_latest, f.total as file,
       f.total - l.total as diff,
       (select string_agg(distinct o.total::varchar || ' (' || o.source || ')', ', '
                          order by o.total::varchar || ' (' || o.source || ')')
        from official o where o.stage = 'closed' and o.year = l.year and o.geo = l.geo
          and o.total <> l.total) as other_closed_figures
from latest l join filecounts f using (year, geo)
order by l.geo <> 'PERU', l.geo, l.year
"""))

# The proposed release check, replayed. Raw `ano`, before #9's 2009 SE 53 re-keying.
#   hold:    a year (national) in the previous release is gone, or a pilot department-year
#            with more than 25 rows in the previous release is gone. Checked release
#            against release, whether or not CDC has a figure for that year.
#   hold:    a pilot department has 0 rows where CDC's closed figure is above 25, or
#            |diff| > 25 rows AND > 1% (unrounded) against CDC's closed figure.
#   pending: CDC has closed a year the release doesn't cover yet, within 12 months of
#            that year's end; after that it becomes a warning.
#   warn:    any other nonzero difference.
#   ok:      exact.
FLOOR, PCT = 25, 1.0


def replay_sql(rc: str) -> str:
    return f"""
with rel as (
  select release, lag(release) over (order by release) as prev
  from (select distinct release from {rc})
),
known as (
  select r.release, o.year, o.geo, o.total, o.source,
         row_number() over (partition by r.release, o.year, o.geo order by o.pub_date desc, o.source) as rn
  from rel r join closed_tables o on o.pub_date <= cast(r.release as date)
),
against_cdc as (
  select k.release, k.year, k.geo, k.source, k.total as cdc_known, c.total as release_rows,
         c.total - k.total as diff,
         exists (select 1 from {rc} x where x.release = k.release and x.year = k.year and x.geo = 'PERU') as year_in_release
  from known k left join {rc} c using (release, year, geo)
  where k.rn = 1
),
cdc_status as (
  select release, year, geo, source, cdc_known, release_rows, diff,
         case
           when not year_in_release and cast(release as date) <= make_date(year + 1, 12, 31) then 'pending'
           when not year_in_release then 'warn: not loaded 12 months on'
           when release_rows is null and cdc_known > {FLOOR} then 'hold: department missing'
           when release_rows is null then 'warn'
           when abs(diff) > {FLOOR} and 100.0 * abs(diff) > {PCT} * cdc_known then 'hold: difference'
           when diff <> 0 then 'warn'
           else 'ok'
         end as status
  from against_cdc
),
dropped as (
  select r.release, p.year, p.geo, 'previous release' as source, p.total as cdc_known,
         null::bigint as release_rows, -p.total as diff,
         case when p.geo = 'PERU' then 'hold: year dropped' else 'hold: department missing' end as status
  from rel r
  join {rc} p on p.release = r.prev
  left join {rc} c on c.release = r.release and c.year = p.year and c.geo = p.geo
  where c.total is null and (p.geo = 'PERU' or p.total > {FLOOR})
)
select release, year, geo, source, cdc_known, release_rows, diff,
       round(100.0 * diff / nullif(cdc_known, 0), 2) as pct, status
from (select * from cdc_status union all select * from dropped)
qualify row_number() over (partition by release, year, geo order by status like 'hold%' desc, source) = 1
"""


con.sql("create table replay as " + replay_sql("relcounts"))
print("\n== 4. Release-check replay: each release against CDC closed figures (tables) already published")
print(f"on its release date, and against the previous release. hold = year or pilot department dropped,")
print(f"pilot department missing, or |diff| > {FLOOR} rows and > {PCT}%; pending = closed by CDC, not yet loaded")
print("(within 12 months of year end); warn = any other difference. Raw ano, before #9's re-keying.")
show(con.sql("""
select release, year, geo, source, cdc_known, release_rows, diff, pct, status
from replay order by release, geo <> 'PERU', geo, year
"""))
show(con.sql("""
select release, count(*) as checks,
       sum((status = 'ok')::int) as ok, sum((status like 'warn%')::int) as warn,
       sum((status = 'pending')::int) as pending, sum((status like 'hold%')::int) as hold,
       max(abs(diff)) filter (where status not like 'hold%') as max_abs_diff,
       max(abs(pct)) filter (where status not like 'hold%') as max_abs_pct
from replay group by 1 order by 1
"""))
# Self-test: the same rule with 2025 removed from the 2026-10-22 release. The year-dropped
# hold must fire although no CDC table figure for 2025 was published before that release.
con.sql("create table relcounts_test as select * from relcounts where not (release = '2026-10-22' and year = 2025)")
print("Self-test, 2025 removed from release 2026-10-22 (expect hold: year dropped, and pilot departments missing):")
show(con.sql("select release, year, geo, source, cdc_known, status from (" + replay_sql("relcounts_test")
             + ") where release = '2026-10-22' and status like 'hold%' order by geo <> 'PERU', geo"))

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
