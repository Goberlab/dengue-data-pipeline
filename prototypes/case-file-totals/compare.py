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
  6. 2025 rows by onset week (is the last year truncated?);
  7. `diresa` against the `ubigeo` department, and the directorate counts the doc cites.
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
# Each release is checked against (a) CDC closed figures from tables published on or before
# its release date and (b) the last release accepted into the panel, i.e. the last one not
# held. Statuses:
#   hold:    a year (national) in the last accepted release is gone, or a pilot
#            department-year with more than 25 rows there is gone; a pilot department has
#            0 rows where CDC's closed figure is above 25; or |diff| > 25 rows AND > 1%
#            (unrounded) against CDC's closed figure.
#   pending: CDC has closed a year the release doesn't cover yet and no accepted release
#            had it; from Dec 31 of the next year on, a warning.
#   warn:    any other nonzero difference.
#   ok:      exact match with CDC.
#   unvalidated: a year and geography in the release with no CDC table figure yet.
FLOOR, PCT = 25, 1.0


def check_release(rc: str, release: str, accepted: str | None) -> str:
    acc = f"'{accepted}'" if accepted else "null"
    return f"""
with known as (
  select o.year, o.geo, o.total, o.source,
         row_number() over (partition by o.year, o.geo order by o.pub_date desc, o.source) as rn
  from closed_tables o where o.pub_date <= date '{release}'
),
cur as (select year, geo, total from {rc} where release = '{release}'),
acc as (select year, geo, total from {rc} where release = {acc}),
against_cdc as (
  select k.year, k.geo, k.source, k.total as reference, c.total as release_rows,
         c.total - k.total as diff,
         exists (select 1 from cur x where x.year = k.year and x.geo = 'PERU') as year_in_release,
         exists (select 1 from acc x where x.year = k.year and x.geo = 'PERU') as year_accepted
  from known k left join cur c using (year, geo)
  where k.rn = 1
),
cdc_status as (
  select year, geo, source, reference, release_rows, diff,
         case
           when not year_in_release and year_accepted then 'hold: year dropped'
           when not year_in_release and date '{release}' < make_date(year + 1, 12, 31) then 'pending'
           when not year_in_release then 'warn: not loaded 12 months on'
           when release_rows is null and reference > {FLOOR} then 'hold: department missing'
           when release_rows is null then 'warn'
           when abs(diff) > {FLOOR} and 100.0 * abs(diff) > {PCT} * reference then 'hold: difference'
           when diff <> 0 then 'warn'
           else 'ok'
         end as status
  from against_cdc
),
dropped as (
  select a.year, a.geo, 'last accepted release' as source, a.total as reference,
         null::bigint as release_rows, -a.total as diff,
         case when a.geo = 'PERU' then 'hold: year dropped' else 'hold: department missing' end as status
  from acc a left join cur c using (year, geo)
  where c.total is null and (a.geo = 'PERU' or a.total > {FLOOR})
),
unvalidated as (
  select c.year, c.geo, 'no CDC table figure' as source, null::bigint as reference,
         c.total as release_rows, null::bigint as diff, 'unvalidated' as status
  from cur c where not exists (select 1 from known k where k.rn = 1 and k.year = c.year and k.geo = c.geo)
)
select '{release}' as release, year, geo, source, reference, release_rows, diff,
       round(100.0 * diff / nullif(reference, 0), 2) as pct, status
from (select * from cdc_status union all select * from dropped union all select * from unvalidated)
qualify row_number() over (partition by year, geo
                           order by status like 'hold%' desc, source = 'last accepted release' desc, source) = 1
"""


def replay(rc: str, table: str) -> None:
    """Run the check release by release; a held release doesn't become the accepted one."""
    con.sql(f"drop table if exists {table}")
    accepted = None
    for i, r in enumerate(RELEASES):
        sql = check_release(rc, r, accepted)
        con.sql(f"create table {table} as {sql}" if i == 0 else f"insert into {table} {sql}")
        held = con.sql(f"select count(*) from {table} where release = '{r}' and status like 'hold%'").fetchall()[0][0]
        if not held:
            accepted = r


replay("relcounts", "replay")
print("\n== 4. Release-check replay: each release against CDC closed figures (tables) published by its")
print(f"release date and against the last release accepted into the panel. hold = year or pilot department-year")
print(f"(> {FLOOR} rows) dropped, pilot department missing, or |diff| > {FLOOR} rows and > {PCT}%; pending = closed by")
print("CDC, not yet loaded, before Dec 31 of the next year; warn = any other difference; unvalidated = no CDC")
print("table figure. Raw ano, before #9's re-keying.")
show(con.sql("""
select release, year, geo, source, reference, release_rows, diff, pct, status
from replay where status not in ('ok', 'unvalidated')
order by release, geo <> 'PERU', geo, year
"""))
show(con.sql("""
select release, count(*) as checks,
       sum((status = 'ok')::int) as ok, sum((status like 'warn%')::int) as warn,
       sum((status = 'pending')::int) as pending, sum((status like 'hold%')::int) as hold,
       sum((status = 'unvalidated')::int) as unvalidated,
       max(abs(diff)) filter (where status like 'warn%' or status = 'ok') as max_abs_diff,
       max(abs(pct)) filter (where status like 'warn%' or status = 'ok') as max_abs_pct
from replay group by 1 order by 1
"""))

# Self-tests. (a) 2025 removed from the last release: held, although CDC had no 2025 figure
# out yet. (b) 2024 removed from the last two releases: both held, because the second is
# compared with the last accepted release (2025-12-16), not with the held one.
con.sql("create table rc_a as select * from relcounts where not (release = '2026-10-22' and year = 2025)")
replay("rc_a", "replay_a")
got = con.sql("select geo, status from replay_a where release = '2026-10-22' and year = 2025 order by geo").fetchall()
assert got == [("LAMBAYEQUE", "hold: department missing"), ("PERU", "hold: year dropped"),
               ("PIURA", "hold: department missing"), ("TUMBES", "hold: department missing")], got
con.sql("create table rc_b as select * from relcounts where not (release in ('2026-10-21', '2026-10-22') and year = 2024)")
replay("rc_b", "replay_b")
got = con.sql("""select release, count(*) from replay_b where year = 2024 and status like 'hold%'
                 group by 1 order by 1""").fetchall()
assert got == [("2026-10-21", 4), ("2026-10-22", 4)], got
# (c) The 25-row floor: Lambayeque 2018 has 4 rows; dropping it warns, it doesn't hold.
con.sql("create table rc_c as select * from relcounts where not (release = '2026-10-22' and year = 2018 and geo = 'LAMBAYEQUE')")
replay("rc_c", "replay_c")
got = con.sql("select status from replay_c where release = '2026-10-22' and year = 2018 and geo = 'LAMBAYEQUE'").fetchall()
assert got == [("warn",)], got
# (d) Pending expiry: the July 2024 release (no 2023 rows) relabelled to 2024-12-30 and
# 2024-12-31, with no accepted release. 2023 is pending on the 30th, a warning on the 31st.
con.sql("""create table rc_d as
  select '2024-12-30' as release, * exclude (release) from relcounts where release = '2024-07-17'
  union all select '2024-12-31', * exclude (release) from relcounts where release = '2024-07-17'""")
got = [con.sql(f"select status from ({check_release('rc_d', d, None)}) where year = 2023 and geo = 'PERU'").fetchall()
       for d in ("2024-12-30", "2024-12-31")]
assert got == [[("pending",)], [("warn: not loaded 12 months on",)]], got
print("Self-tests passed: (a) 2025 dropped from the last release is held; (b) 2024 dropped from the")
print("last two releases holds both; (c) a dropped 4-row pilot department-year only warns; (d) a")
print("missing closed year is pending on Dec 30 of the next year and a warning on Dec 31.")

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

print("\n== 7. diresa against the ubigeo department, file 2026-10-22 (figures cited in the doc) ==")
dir_dep = {"31": "20", "32": "20", "48": "20", "33": "03", "35": "06", "36": "01", "37": "06",
           "38": "06", "46": "06", "42": "15", "50": "15", "51": "15", "52": "15", "53": "15"}
case = "case diresa " + " ".join(f"when '{k}' then '{v}'" for k, v in dir_dep.items()) + " else diresa end"
show(con.sql(f"""
select count(*) as rows,
       sum((diresa <> '' and {case} <> substr(ubigeo,1,2))::int) as diresa_department_mismatch,
       sum((diresa = '')::int) as diresa_blank
from r20261022
"""))
show(con.sql("""
select ano as year, diresa, count(*) as rows from r20261022
where substr(ubigeo,1,2) = '20' and ano in ('2024','2025') group by all order by 1, 2
"""))
show(con.sql("""
select ano as year,
       sum((substr(ubigeo,1,2) = '15')::int) as lima_dept,
       sum((substr(ubigeo,1,2) = '04')::int) as arequipa,
       sum((substr(ubigeo,1,2) = '23')::int) as tacna,
       sum((substr(ubigeo,1,2) = '18')::int) as moquegua
from r20261022 where ano in ('2024','2025') group by 1 order by 1
"""))
