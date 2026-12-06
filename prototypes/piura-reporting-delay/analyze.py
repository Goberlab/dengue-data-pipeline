# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1", "numpy>=1.26", "openpyxl>=3.1"]
# ///
"""PROTOTYPE (ticket #12). Print every table behind docs/prototypes/piura-reporting-delay.md.

Inputs (gitignored), written by load.py into data/prototypes/piura-reporting-delay/:
- piura.parquet: DIRESA Piura vector-borne file (dataset_metaxenicas_saneada020726.csv).
- national_2022_2025.parquet: datosabiertos national case file, rows from 2022.
- calendar.parquet: MINSA (CDC MMWR) epi-week calendar.
Plus data/raw/mills-peru-dengue-province/2010_2021_cases_full_data.csv, the CDC
extract frozen at 2023 SE 19 (Mills et al.).

Run: uv run prototypes/piura-reporting-delay/analyze.py | tee data/prototypes/piura-reporting-delay/analyze_output.txt
"""
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data/prototypes/piura-reporting-delay"
MILLS = ROOT / "data/raw/mills-peru-dengue-province/2010_2021_cases_full_data.csv"

# Onsets after this date have less than 9 weeks of follow-up before the 2026-07-01 cut.
TRUNC_2026 = "2026-04-25"  # end of 2026 SE 16
MAX_LAG = 8  # weeks, for the completeness triangle

con = duckdb.connect()
con.execute(f"create view P_all as select * from '{D}/piura.parquet'")
# Dengue rows, place in Piura (ubigeo 20xxxx). `final` = closed class C or P.
con.execute("""create view P as select *, TIPO_DX in ('C','P') as final,
  substr(E_SALUD, 7, 1) as subsector,
  notified - onset as d_on, entered - notified as d_ne, entered - onset as d_oe,
  (notif_week_start - onset_week_start) // 7 as w_on,
  (entry_week_start - onset_week_start) // 7 as w_oe
  from P_all where DIAGNOSTIC like 'A97%' and UBIGEO like '20%'""")
con.execute(f"create view N as select *, ano::int y, semana::int w from '{D}/national_2022_2025.parquet'")
con.execute(f"create view CAL as select * from '{D}/calendar.parquet'")


def show(title: str, sql: str, rows: int = 80) -> None:
    print(f"\n## {title}")
    con.sql(sql).show(max_rows=rows, max_width=250)


# 0. What the file is ---------------------------------------------------------------
show("0a. Rows by cut date and onset epi-year (all diagnoses, all places)", """
select cut, onset_year, count(*) n, count(*) filter (where DIAGNOSTIC like 'A97%') dengue,
  min(onset), max(onset), max(notified), max(entered)
from P_all group by all order by 1, 2""")
show("0b. Checks: ANO is onset epi-year; SEMANA_NOT is the MMWR week of FECHA_NOT", """
select count(*) rows_,
  count(*) filter (where ANO::int <> onset_year) ano_ne_onset_year,
  count(*) filter (where SEMANA_NOT::int <> notif_week) semana_not_ne_mmwr,
  count(*) filter (where notified < onset) notified_before_onset,
  count(*) filter (where entered < notified) entered_before_notified
from P_all where DIAGNOSTIC like 'A97%'""")
show("0c. Dengue rows by class and onset year (Piura ubigeo)", """
pivot (select onset_year, TIPO_DX from P) on TIPO_DX using count(*) order by onset_year""")
show("0d. Facility subsector letter (7th character of E_SALUD), dengue rows", """
select subsector, count(*) n, count(*) filter (where NOMBRE_ESTABLECIMIENTO ilike '%ESSALUD%') name_has_essalud,
  list(distinct NOMBRE_ESTABLECIMIENTO)[1:4] examples
from P group by 1 order by 2 desc""")

# 1. Delay distributions by onset year ---------------------------------------------
KEEP = f"final and (onset_year < 2026 or onset <= DATE '{TRUNC_2026}')"


def dist(col: str, where: str, by: str) -> str:
    return f"""
select {by}, count(*) n,
  quantile_cont({col}, 0.5) median_days, quantile_cont({col}, 0.9) p90_days,
  round(100 * avg(({col} <= 7)::int), 1) pct_le7, round(100 * avg(({col} <= 14)::int), 1) pct_le14,
  round(100 * avg(({col} <= 28)::int), 1) pct_le28, round(100 * avg(({col} > 60)::int), 1) pct_gt60
from P where {where} group by all order by all"""


show("1a. Onset to notification, days, by onset year (final C+P; 2026 onsets to SE 16)", dist("d_on", KEEP, "onset_year"))
show("1b. Notification to system entry (FECHA_ING), days, by onset year", dist("d_ne", KEEP, "onset_year"))
show("1c. Onset to system entry, days, by onset year", dist("d_oe", KEEP, "onset_year"))
show("1d. Onset to notification by onset year and closed class (D = discarded)",
     dist("d_on", f"(onset_year < 2026 or onset <= DATE '{TRUNC_2026}')", "onset_year, TIPO_DX"))
show("1e. Notification to entry by onset year and facility subsector", dist("d_ne", KEEP, "onset_year, subsector"))
show("1f. Onset to notification by onset year and facility subsector", dist("d_on", KEEP, "onset_year, subsector"))
show("1g. Facilities with the most rows entered more than 60 days after notification", """
select onset_year, NOMBRE_ESTABLECIMIENTO, subsector, count(*) n, median(d_ne) median_ne_days
from P where final and d_ne > 60 group by all order by n desc limit 12""")
show("1h. Most common entry dates among rows entered more than 60 days after notification", """
select entered, count(*) n from P where d_ne > 60 group by 1 order by n desc limit 10""")


# 2. In epi-weeks ------------------------------------------------------------------
def wdist(col: str, where: str, by: str) -> str:
    return f"""
select {by}, count(*) n,
  round(100 * avg(({col} = 0)::int), 1) pct_same_week, round(100 * avg(({col} <= 1)::int), 1) pct_le1wk,
  round(100 * avg(({col} <= 2)::int), 1) pct_le2wk, round(100 * avg(({col} <= 4)::int), 1) pct_le4wk,
  round(100 * avg(({col} <= 8)::int), 1) pct_le8wk
from P where {where} group by all order by all"""


show("2a. Notification week minus onset week, by onset year", wdist("w_on", KEEP, "onset_year"))
show("2b. Entry week minus onset week, by onset year", wdist("w_oe", KEEP, "onset_year"))

# 3. Epidemic phase ------------------------------------------------------------------
# Per epi-year, weekly final C+P counts by onset week, smoothed with a centred
# 3-week mean. Peak: the run of weeks around the maximum with smoothed >= 60% of
# it. Rising: weeks before the peak, falling: after. Inter-season: smoothed < 15%
# of the maximum. 2025 has no season (max 58 a week) and 2026 is truncated, so
# phases are set for 2023, 2024 and 2026 onsets to SE 16.
weekly = con.execute(f"""
select onset_year, onset_week, count(*) filter (where final) n from P
where onset_year in (2023, 2024, 2026) group by all order by all""").fetchall()
phase_rows = []
for yr in (2023, 2024, 2026):
    ws = [(w, n) for y, w, n in weekly if y == yr]
    weeks = np.array([w for w, _ in ws])
    n = np.array([c for _, c in ws], dtype=float)
    sm = np.convolve(np.pad(n, 1, mode="edge"), np.ones(3) / 3, mode="valid")
    top = int(sm.argmax())
    lo = hi = top
    while lo > 0 and sm[lo - 1] >= 0.6 * sm[top]:
        lo -= 1
    while hi < len(sm) - 1 and sm[hi + 1] >= 0.6 * sm[top]:
        hi += 1
    for i, w in enumerate(weeks):
        if lo <= i <= hi:
            ph = "2 peak"
        elif sm[i] < 0.15 * sm[top]:
            ph = "0 inter-season"
        elif i < lo:
            ph = "1 rising"
        else:
            ph = "3 falling"
        phase_rows.append((yr, int(w), ph, int(n[i]), float(sm[i])))
con.execute("create table PH (onset_year int, onset_week int, phase varchar, n int, smoothed double)")
con.executemany("insert into PH values (?,?,?,?,?)", phase_rows)
show("3a. Phase calendar (onset weeks)", """
select onset_year, phase, min(onset_week) first_wk, max(onset_week) last_wk, count(*) n_weeks, sum(n) cases
from PH group by all order by 1, 2""")
con.execute("create view PP as select P.*, PH.phase from P join PH using (onset_year, onset_week)")


def pdist(col: str) -> str:
    return f"""
select onset_year, phase, count(*) n,
  quantile_cont({col}, 0.5) median_days, quantile_cont({col}, 0.9) p90_days,
  round(100 * avg(({col} <= 7)::int), 1) pct_le7, round(100 * avg(({col} <= 14)::int), 1) pct_le14,
  round(100 * avg(({col} <= 28)::int), 1) pct_le28
from PP where {KEEP} group by all order by all"""


show("3b. Onset to notification by year and phase", pdist("d_on"))
show("3c. Notification to entry by year and phase", pdist("d_ne"))
show("3d. Onset to entry by year and phase", pdist("d_oe"))
show("3e. Onset to notification, all years pooled, by phase (2023, 2024, 2026 to SE 16)", f"""
select phase, count(*) n, quantile_cont(d_on, 0.5) median_days, quantile_cont(d_on, 0.9) p90_days,
  round(100 * avg((d_on <= 7)::int), 1) pct_le7, round(100 * avg((d_on <= 14)::int), 1) pct_le14,
  round(100 * avg((d_on <= 28)::int), 1) pct_le28
from PP where {KEEP} group by 1 order by 1""")

# 4. Completeness triangle ---------------------------------------------------------
# For onset week w and lag k, the share of w's final C+P count already notified
# (or entered) by the Saturday that ends epi-week w+k. k = 0 is the most recent
# complete week at an issue week starting the next Sunday. `_obs` columns move the
# cut to the Wednesday after that Saturday, the Observatorio's usual case cut (#3).
# Upper bound for a live count: rows of every final class (C, P and D) entered by
# then, over final C+P. A live count includes probables later discarded, but not
# those already discarded, so the live value lies between the two.
con.execute(f"""create table TRI as
with k as (select range k from range(0, {MAX_LAG + 1})),
c as (select onset_year, onset_week, onset_week_start, final, notified, entered from P
      where onset_year < 2026 or onset <= DATE '{TRUNC_2026}')
select onset_year, onset_week, k,
  count(*) filter (where final) total,
  count(*) filter (where final and notified <= onset_week_start + (6 + 7 * k)::int) notified_by,
  count(*) filter (where final and entered <= onset_week_start + (6 + 7 * k)::int) entered_by,
  count(*) filter (where final and entered <= onset_week_start + (10 + 7 * k)::int) entered_by_obs,
  count(*) filter (where entered <= onset_week_start + (6 + 7 * k)::int) any_class_entered_by
from c, k group by all""")
show("4a. Completeness by lag, pooled within onset year (sum over weeks): % of final C+P", """
select onset_year, k, sum(total) total,
  round(100.0 * sum(notified_by) / sum(total), 1) pct_notified,
  round(100.0 * sum(entered_by) / sum(total), 1) pct_entered,
  round(100.0 * sum(entered_by_obs) / sum(total), 1) pct_entered_obs,
  round(100.0 * sum(any_class_entered_by) / sum(total), 1) upper_any_class
from TRI group by all order by 1, 2""")
show("4b. Completeness of entries by lag: median and 10th to 90th percentile across onset weeks (weeks with >= 20 cases)", """
select onset_year, k, count(*) n_weeks,
  round(100 * quantile_cont(entered_by / total, 0.5), 1) median_pct,
  round(100 * quantile_cont(entered_by / total, 0.1), 1) p10_pct,
  round(100 * quantile_cont(entered_by / total, 0.9), 1) p90_pct
from TRI where total >= 20 group by all order by 1, 2""")
show("4c. Completeness of entries by lag and phase, pooled", """
select t.onset_year, phase, k, sum(total) total,
  round(100.0 * sum(notified_by) / sum(total), 1) pct_notified,
  round(100.0 * sum(entered_by) / sum(total), 1) pct_entered,
  round(100.0 * sum(entered_by_obs) / sum(total), 1) pct_entered_obs,
  round(100.0 * sum(any_class_entered_by) / sum(total), 1) upper_any_class
from TRI t join PH using (onset_year, onset_week) where k in (0, 1, 2, 4, 8) group by all order by 1, 2, 3""")
show("4d. Completeness of entries by lag and subsector, pooled 2023 to 2025", """
with c as (select subsector, onset_week_start, final, entered from P where final and onset_year between 2023 and 2025),
k as (select range k from range(0, 9))
select subsector, k, count(*) total, round(100.0 * avg((entered <= onset_week_start + (6 + 7 * k)::int)::int), 1) pct_entered
from c, k where k in (0, 1, 2, 4, 8) group by all order by 1, 2""")

show("4e. 2023: entries by k = 1, peak weeks (SE 19 to 24) vs other weeks, by subsector", """
select subsector, onset_week between 19 and 24 as peak, count(*) n,
  round(100 * avg((entered <= onset_week_start + 13)::int), 1) pct_entered_k1
from P where final and onset_year = 2023 group by all order by 1, 2""")

# 5. FECHA_ING against a real snapshot: CDC extract frozen at 2023 SE 19 ------------
con.execute(f"""create view M as select Semana::int onset_week, "Tipo de diagnóstico" t, DIS::int n
  from read_csv('{MILLS}', header=true, all_varchar=true)
  where Departamnento = 'PIURA' and Ano = '2023'""")
show("5. Piura 2023 by onset week: CDC snapshot at SE 19 vs Piura rows entered by end of SE 19 (2023-05-13) and SE 20", """
with s as (select onset_week, sum(n) snap, sum(n) filter (where t like 'P%') snap_p from M group by 1),
f as (select onset_week,
        count(*) filter (where final) closed_cp,
        count(*) filter (where final and entered <= DATE '2023-05-13') cp_by_se19,
        count(*) filter (where entered <= DATE '2023-05-13') any_by_se19,
        count(*) filter (where entered <= DATE '2023-05-20') any_by_se20
      from P where onset_year = 2023 group by 1)
select onset_week, snap, snap_p, round(100.0 * sum(snap_p) over () / sum(snap) over (), 1) snap_p_share_all_weeks, cp_by_se19, any_by_se19, any_by_se20, closed_cp,
  round(100.0 * snap / closed_cp - 100, 1) pct_snap_vs_closed
from s join f using (onset_week) order by 1""")
# If FECHA_ING moved whenever a record changed, every probable still open in the
# snapshot (snap_p) would carry a FECHA_ING after the snapshot. Count the rows that do.
show("5b. Rows entered after 2023-05-20 vs probables still open in the SE 19 snapshot", """
with s as (select onset_week, sum(n) filter (where t like 'P%') snap_p from M group by 1),
f as (select onset_week, count(*) all_rows, count(*) filter (where entered > DATE '2023-05-20') entered_after_se20
      from P where onset_year = 2023 group by 1)
select onset_week, snap_p, all_rows, entered_after_se20 from s join f using (onset_week) where onset_week <= 17 order by 1""")
show("5c. Onset weeks 18 and 19: rows of any class entered by each day, against the snapshot", """
with s as (select onset_week, sum(n) snap from M where onset_week in (18, 19) group by 1),
d as (select range::date as d from range(DATE '2023-05-13', DATE '2023-05-21', INTERVAL 1 DAY)),
r as (select onset_week, entered from P where onset_year = 2023 and onset_week in (18, 19))
select d.d as cut_day, s.onset_week, s.snap, count(r.entered) any_entered
from d cross join s left join r on r.onset_week = s.onset_week and r.entered <= d.d
group by all order by 2, 1""")

# 6. Piura file against the national file -------------------------------------------
show("6a. Annual totals by class: Piura file (Piura ubigeo) vs national file (ubigeo 20xxxx)", """
with a as (select onset_year y, count(*) filter (where TIPO_DX = 'C') piura_c, count(*) filter (where TIPO_DX = 'P') piura_p
           from P group by 1),
b as (select y, count(*) filter (where tipo_dx = 'C') nat_c, count(*) filter (where tipo_dx = 'P') nat_p
      from N where ubigeo like '20%' group by 1)
select y, piura_c, piura_p, piura_c + piura_p piura_cp, nat_c, nat_p, nat_c + nat_p nat_cp,
  piura_c + piura_p - nat_c - nat_p diff
from a full join b using (y) order by y""")
show("6b. District x onset-week cells, 2023 to 2025 (cells non-zero in either file)", """
with a as (select UBIGEO ub, onset_year y, onset_week w, count(*) c from P where final and onset_year between 2023 and 2025 group by all),
b as (select ubigeo ub, y, w, count(*) c from N where ubigeo like '20%' and y between 2023 and 2025 group by all),
j as (select y, coalesce(a.c, 0) pc, coalesce(b.c, 0) nc from a full join b using (ub, y, w))
select y, count(*) cells, round(100.0 * avg((pc = nc)::int), 1) pct_equal,
  round(100.0 * avg((abs(pc - nc) <= 1)::int), 1) pct_within1, sum(pc) piura, sum(nc) national,
  sum(abs(pc - nc)) sum_abs_diff, max(abs(pc - nc)) max_abs_diff
from j group by y order by y""")
show("6c. Region x onset-week, 2023 to 2025", """
with a as (select onset_year y, onset_week w, count(*) c from P where final and onset_year between 2023 and 2025 group by all),
b as (select y, w, count(*) c from N where ubigeo like '20%' and y between 2023 and 2025 group by all),
j as (select y, w, coalesce(a.c, 0) pc, coalesce(b.c, 0) nc from a full join b using (y, w))
select y, count(*) n_weeks, count(*) filter (where pc = nc) equal, max(abs(pc - nc)) max_abs_diff,
  round(max(abs(pc - nc) / greatest(nc, 1)) * 100, 1) max_pct_diff
from j group by y order by y""")

# 6d/e. What UBIGEO means: the two files share no case ID, so match rows on
# (onset year, onset week, age, age unit, sex, ICD code). The datosabiertos
# dictionary calls `ubigeo` the place of infection; DIRESA Piura's calls it residence.
con.execute("""create temp table PK as select rownum, UBIGEO ub, left(E_SALUD, 6) fac, onset_year y, onset_week w,
  EDAD e, TIPO_EDAD te, SEXO s, DIAGNOSTIC dx from P_all
  where DIAGNOSTIC like 'A97%' and TIPO_DX in ('C', 'P') and onset_year between 2023 and 2025""")
con.execute("""create temp table NK as select row_number() over () nid, ubigeo ub, diresa, y, w,
  edad e, tipo_edad te, sexo s, diagnostic dx from N where y between 2023 and 2025""")
show("6d. Rows matched one-to-one on (year, week, age, unit, sex, ICD): does ubigeo agree?", """
with pu as (select * from PK where ub like '20%' qualify count(*) over (partition by y, w, e, te, s, dx) = 1),
nu as (select * from NK qualify count(*) over (partition by y, w, e, te, s, dx) = 1)
select pu.ub = nu.ub ubigeo_agrees, pu.fac = pu.ub notifying_facility_in_same_district, count(*) n
from pu join nu using (y, w, e, te, s, dx) group by all order by n desc""")
show("6e. Piura-file rows with a non-Piura UBIGEO: where does the national file put their tuple?", """
with x as (select * from PK where ub not like '20%'),
m as (select x.rownum, bool_or(NK.ub = x.ub) same_ubigeo, bool_or(NK.ub like '20%') a_piura_ubigeo, count(NK.nid) candidates
      from x left join NK using (y, w, e, te, s, dx) group by 1)
select same_ubigeo, a_piura_ubigeo, count(*) n from m group by all order by n desc""")
show("6f. National `diresa` of rows with a Piura ubigeo, and of rows from Piura's DIRESAs with other ubigeos", """
select diresa, count(*) filter (where ubigeo like '20%') piura_ubigeo, count(*) filter (where ubigeo not like '20%') other_ubigeo
from N where y between 2023 and 2025 and (ubigeo like '20%' or diresa in ('31', '32', '48')) group by 1 order by 2 desc""")

# 7. Checks added after the independent review (2026-12-05) -------------------------
show("7a. Entered by the Tuesday, Wednesday or Thursday after the onset week, k = 0", f"""
select onset_year, round(100 * avg((entered <= onset_week_start + 9)::int), 1) tue,
  round(100 * avg((entered <= onset_week_start + 10)::int), 1) wed,
  round(100 * avg((entered <= onset_week_start + 11)::int), 1) thu
from P where final and {KEEP} group by 1 order by 1""")
show("7b. 2023 onset weeks with 20+ C+P cases: Wednesday k = 0 share outside 45 to 75%", """
with s as (select onset_week, count(*) n, avg((entered <= onset_week_start + 10)::int) s
           from P where final and onset_year = 2023 group by 1 having n >= 20)
select count(*) n_weeks, count(*) filter (where s < 0.45 or s > 0.75) outside from s""")
show("7c. C+P rows entered before onset: size of the gap and of entry before notification", """
select count(*) n, count(*) filter (where w_oe < 0) earlier_epiweek,
  quantile_cont(-d_oe, [0.25, 0.5, 0.75]) gap_days_q, max(-d_oe) max_gap,
  quantile_cont(-d_ne, 0.5) entered_before_notified_median, count(*) filter (where d_ne < 0) all_before_notified
from P where final and d_oe < 0""")
show("7d. ... by onset year, entry month and subsector", """
select onset_year, month(entered) entry_month, subsector, count(*) n
from P where final and d_oe < 0 group by all order by n desc limit 12""")
show("7e. ... top facilities", """
select E_SALUD, count(*) n from P where final and d_oe < 0 group by 1 order by n desc limit 5""")
show("7f. 2026 C+P to SE 16 by class at the July cut", f"""
select TIPO_DX, count(*) n from P where final and onset_year = 2026 and onset <= DATE '{TRUNC_2026}' group by 1""")
OBS = ROOT / "data/archive-staging/observatorio/20261123T161922Z"
if OBS.exists():
    import openpyxl
    for cls in ("confirmado", "probable"):
        ws = openpyxl.load_workbook(OBS / f"observatorio_20261123T161922Z_piura_{cls}.xlsx", read_only=True)["Distrito"]
        it = ws.iter_rows(values_only=True)
        hdr = list(next(it))
        ia, iw, ic = hdr.index("Ano"), hdr.index("Semana"), hdr.index("Casos")
        n = sum(r[ic] or 0 for r in it if r[ia] == 2026 and r[iw] <= 16)
        print(f"7g. Observatorio export 2026-11-23, Piura {cls}, 2026 SE 1 to 16: {n}")
