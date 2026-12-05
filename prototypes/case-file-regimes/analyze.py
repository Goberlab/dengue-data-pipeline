# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1"]
# ///
"""PROTOTYPE (ticket #9). Print every number behind docs/prototypes/case-file-regimes.md.

Run load.py first. Reads parquet from data/prototypes/case-file-regimes/ and two
external line lists under data/raw/ (gitignored):

- data/raw/loreto-synchrony/dengue.csv: GERESA Loreto line list with case IDs
  (Carcamo et al. 2025, github.com/healthinnovation/loreto_synchrony), 2000 to 2021.
- data/raw/mills-peru-dengue-province/2010_2021_cases_full_data.csv: CDC Perú
  extract frozen at 2023 epi-week 19 (Mills et al., github.com/cathalmills/peru_dengue_province).
"""
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data/prototypes/case-file-regimes"
RAW = ROOT / "data/raw"
LIVE = D / "release_2026-10-22.parquet"
PILOT = "('PIURA','TUMBES','LAMBAYEQUE')"

con = duckdb.connect()
con.execute("set threads=1")  # random() is only reproducible single-threaded
con.execute("select setseed(0.42)")
con.execute(f"create view L as select * exclude(rownum), semana::int wk from '{LIVE}'")
COLS = [r[0] for r in con.execute(f"describe select * exclude(rownum) from '{LIVE}'").fetchall()]
CL = ",".join(COLS)


def show(title: str, sql: str, rows: int = 60) -> None:
    print(f"\n## {title}")
    con.sql(sql).show(max_rows=rows, max_width=250)


# 1. Per-year profile: case class, severity coding, coverage, week 53 -------------
show("1. Per-year profile of the live file (2026-10-22)", """
select ano, count(*) n,
  count(*) filter (where tipo_dx='C') n_c, count(*) filter (where tipo_dx='P') n_p,
  round(100*avg((tipo_dx='P')::int),1) pct_p,
  round(100*avg((diagnostic='A97.1')::int),1) pct_a971,
  round(100*avg((diagnostic='A97.2')::int),1) pct_a972,
  count(distinct ubigeo) n_districts, count(*) filter (where wk=53) wk53
from L group by 1 order by 1""")
show("1b. P share by department, 2000-2009 (percent)", """
pivot (select departamento d, ano, round(100*avg((tipo_dx='P')::int))::int p from L where ano<='2009' group by all)
on ano using first(p) order by d""")
show("1b2. 2008 departments with any P row", """
select departamento, count(*) n, count(*) filter (where tipo_dx='P') n_p from L where ano='2008' group by 1 having n_p>0 order by n_p desc""")
show("1c. P share by department, 2015-2025 (percent)", """
pivot (select departamento d, ano, round(100*avg((tipo_dx='P')::int))::int p from L where ano>='2015' group by all)
on ano using first(p) order by d""")

# 2. Exact duplicates, and a chance baseline ------------------------------------
con.execute(f"create table G as select {CL}, count(*) k from L group by {CL}")
others = ",".join(c for c in COLS if c != "semana")
con.execute(f"""create table S as
 with a as (select {others}, row_number() over (partition by ano, ubigeo order by ra) r
            from (select *, random() ra from L)),
      b as (select ano a2, ubigeo u2, semana, row_number() over (partition by ano, ubigeo order by rb) r
            from (select *, random() rb from L))
 select {others}, semana from a join b on a.ano=b.a2 and a.ubigeo=b.u2 and a.r=b.r""")
con.execute(f"create table GS as select {CL}, count(*) k from S group by {CL}")
show("2. Exact duplicates over all 15 columns: observed vs weeks shuffled within district-year", """
select o.ano, o.n, o.extra, round(100.0*o.extra/o.n,1) pct_extra_obs, round(100.0*s.extra/s.n,1) pct_extra_shuffled, o.maxk
from (select ano, sum(k) n, sum(k-1) extra, max(k) maxk from G group by 1) o
join (select ano, sum(k) n, sum(k-1) extra from GS group by 1) s using (ano)
union all
select 'ALL', sum(k), sum(k-1), round(100.0*sum(k-1)/sum(k),1),
  (select round(100.0*sum(k-1)/sum(k),1) from GS), max(k) from G
order by 1""")
show("2a. Rows that sit in an identical-row group (k>1)", """
select sum(k) filter (where k>1) rows_in_groups, sum(k) all_rows, round(100.0*sum(k) filter (where k>1)/sum(k),1) pct from G""")
show("2b. Department-years with the most exact copies above the shuffled baseline (1,000+ rows)", """
with o as (select ano, departamento, sum(k) n, sum(k-1) e from G group by all),
     s as (select ano, departamento, sum(k-1) e from GS group by all)
select ano, departamento, o.n, o.e obs_extra, s.e shuffled_extra, round(100.0*(o.e-s.e)/o.n,1) pct_above_baseline
from o join s using (ano, departamento) where o.n>=1000 order by pct_above_baseline desc limit 10""")

# 3. Are identical rows distinct patients? GERESA Loreto case IDs ------------------
con.execute(f"""create view GL as select * from read_csv('{RAW}/loreto-synchrony/dengue.csv',
  delim=';', header=true, all_varchar=true)""")
con.execute(f"""create table N as
 select ubigeo, ano yr, semana wk, edad age,
   case tipo_edad when 'A' then 'years' when 'M' then 'months' else 'days' end u, sexo sex,
   count(*) n, count(*) filter (where k>1) n_dup
 from (select *, count(*) over (partition by {CL}) k from L where departamento='LORETO' and ano<='2021')
 group by all""")
con.execute("create table ND as select ubigeo, year yr, week wk, age, age_units u, sex, count(distinct id) d from GL group by all")
# A cell is one district, year, week, age and sex. A cell "with an exact copy" holds at least one
# row that has an identical twin on all 15 columns; its other rows are counted with it.
show("3. Loreto 2000-2021: national rows matched one-for-one by distinct GERESA case IDs (same district, year, week, age, sex)", """
select case when n_dup>0 then 'rows in cells with an exact copy' else 'rows in cells without one' end kind,
  sum(n) national_rows, sum(n_dup) rows_with_twin, sum(least(n, coalesce(d,0))) matched,
  round(100.0*sum(least(n, coalesce(d,0)))/sum(n),1) pct_matched
from N left join ND using (ubigeo, yr, wk, age, u, sex) group by 1""")
show("3a. Same test by year. GERESA IDs per 100 national rows: far above 100, any test passes", """
with m as (select N.*, coalesce(d,0) d from N left join ND using (ubigeo, yr, wk, age, u, sex)),
     ids as (select year yr, count(distinct id) ids from GL group by 1)
select yr, sum(n) national_rows, ids geresa_ids, round(100.0*ids/sum(n))::int ids_per_100_rows,
  round(100.0*sum(least(n,d)) filter (where n_dup>0)/sum(n) filter (where n_dup>0),1) pct_matched_cells_with_copy,
  round(100.0*sum(least(n,d)) filter (where n_dup=0)/sum(n) filter (where n_dup=0),1) pct_matched_other_cells
from m join ids using (yr) group by yr, ids order by yr""")
show("3b. Iquitos 2011, one-year-old boys: national rows vs GERESA distinct IDs by week", """
select a.wk, a.national, b.geresa_ids from
 (select semana::int wk, count(*) national from L where ano='2011' and ubigeo='160101' and edad='1' and tipo_edad='A' and sexo='M' group by 1) a
 left join (select week::int wk, count(distinct id) geresa_ids from GL where year='2011' and ubigeo='160101' and age='1' and age_units='years' and sex='M' group by 1) b
 using (wk) where a.wk<=8 order by 1""")

# 4. Release-to-release revisions -----------------------------------------------
REL = ["2024-07-17", "2024-12-11", "2025-12-16", "2026-10-21", "2026-10-22"]
K = "departamento,provincia,distrito,ano,semana,diagnostic,diresa,ubigeo,edad,tipo_edad,sexo"
for r in REL:
    con.execute(f"""create view r{r.replace('-','')} as select {K}, replace(enfermedad,'SEÑALES','SIGNOS') enfermedad
                    from '{D}/release_{r}.parquet'""")
names = [f"r{r.replace('-','')}" for r in REL]
sel = ",".join(f"(select count(*) from {n} where ano=y.ano) \"{r}\"" for n, r in zip(names, REL))
show("4. Rows per year in each release", f"select ano, {sel} from (select distinct ano from {names[-1]}) y order by ano")
for a, b in zip(names, names[1:]):
    show(f"4b. Rows removed / added per year, {a[1:]} -> {b[1:]} (multiset diff on shared columns)", f"""
    with A as (select *, row_number() over (partition by {K},enfermedad) i from {a}),
         B as (select *, row_number() over (partition by {K},enfermedad) i from {b}),
         rm as (select ano, count(*) n from (select * from A except select * from B) group by 1),
         ad as (select ano, count(*) n from (select * from B except select * from A) group by 1)
    select coalesce(rm.ano, ad.ano) ano, coalesce(rm.n,0) removed, coalesce(ad.n,0) added
    from rm full join ad using (ano) where coalesce(ad.n,0) < 30000 order by 1""")
K2 = K.replace("provincia,distrito,", "")
tdx = [(r, "tipo_dx" in [c[0] for c in con.execute(f"describe select * from '{D}/release_{r}.parquet'").fetchall()]) for r in REL]
print("\n## 4d. Releases with a tipo_dx column:", ", ".join(f"{r} {'yes' if t else 'no'}" for r, t in tdx))
K3 = "departamento,ubigeo,ano,semana,diagnostic,edad,tipo_edad,sexo,tipo_dx"
show("4e. 2024-12-11 -> 2026-10-22, years to 2023, keyed with tipo_dx: rows removed / added (a class change would show as one of each)", f"""
with A as (select {K3}, row_number() over (partition by {K3}) i from '{D}/release_2024-12-11.parquet'),
     B as (select {K3}, row_number() over (partition by {K3}) i from '{D}/release_2026-10-22.parquet' where ano<='2023'),
     rm as (select ano, count(*) n from (select * from A except select * from B) group by 1),
     ad as (select ano, count(*) n from (select * from B except select * from A) group by 1)
select coalesce(rm.ano, ad.ano) ano, coalesce(rm.n,0) removed, coalesce(ad.n,0) added from rm full join ad using (ano) order by 1""")
show("4c. 2024-07-17 -> 2024-12-11, ignoring province and district names: rows removed / added", f"""
with A as (select {K2}, enfermedad, row_number() over (partition by {K2},enfermedad) i from r20240717),
     B as (select {K2}, enfermedad, row_number() over (partition by {K2},enfermedad) i from r20241211)
select (select count(*) from (select * from A except select * from B)) removed,
       (select count(*) from (select * from B except select * from A)) added""")

# 5. Week 53 --------------------------------------------------------------------
show("5. Week-53 rows by year (MMWR 53-week years: 2003, 2008, 2014, 2020, 2025)", """
select ano, count(*) n, string_agg(distinct departamento, ', ') depts from L where wk=53 group by 1 order by 1""")
show("5b. 2009-SE53 by department", "select departamento, count(*) n from L where ano='2009' and wk=53 group by 1 order by 2 desc")
show("5c. National rows per week around both year ends (2009-SE53 sits after 2009-SE52)", """
select ano, wk, count(*) n from L where (ano='2008' and wk>=51) or (ano='2009' and (wk<=2 or wk>=51)) or (ano='2010' and wk<=2)
group by all order by 1, 2""")
# Where do the 59 Loreto rows of 2009-SE53 fit? For each candidate week, GERESA IDs not already
# matched by national rows in that week ("surplus"), and how many of the 59 rows fit that surplus by
# district, age and sex. A week that holds them fits nearly all; other weeks fit about one in ten.
con.execute("""create table X53 as select ubigeo, edad age, case tipo_edad when 'A' then 'years' when 'M' then 'months' else 'days' end u,
  sexo sex, count(*) n from L where departamento='LORETO' and ano='2009' and wk=53 group by all""")
cand = [("2008", w) for w in range(50, 54)] + [("2009", w) for w in range(1, 53)] + [("2010", w) for w in range(1, 4)]
fit = []
for y, w in cand:
    s, f = con.execute(f"""
      with g as (select ubigeo, age, age_units u, sex, count(distinct id) m from GL where year='{y}' and week::int={w} group by all),
           nat as (select ubigeo, edad age, case tipo_edad when 'A' then 'years' when 'M' then 'months' else 'days' end u, sexo sex, count(*) k
                   from L where departamento='LORETO' and ano='{y}' and wk={w} group by all),
           sur as (select ubigeo, age, u, sex, greatest(coalesce(m,0)-coalesce(k,0),0) s from g full join nat using (ubigeo, age, u, sex))
      select (select sum(s) from sur), sum(least(X53.n, coalesce(sur.s,0))) from X53 left join sur using (ubigeo, age, u, sex)""").fetchone()
    fit.append((y, w, int(s or 0), int(f or 0)))
con.execute("create table FIT (yr varchar, wk int, geresa_surplus int, fit_of_59 int)")
con.executemany("insert into FIT values (?,?,?,?)", fit)
show("5d. Loreto 2009-SE53 rows (59): fit to GERESA IDs left unmatched, 2008-SE50 to 2010-SE3, best 8 weeks",
     "select * from FIT order by fit_of_59 desc limit 8")
show("5f. Class of the 2009-SE53 rows and of Loreto 2008-SE53", """
select 'all 2009-SE53 rows' grp, count(*) n, count(*) filter (where tipo_dx='C') n_c, count(*) filter (where tipo_dx='P') n_p from L where ano='2009' and wk=53
union all
select 'Loreto 2008-SE53', count(*), count(*) filter (where tipo_dx='C'), count(*) filter (where tipo_dx='P') from L where departamento='LORETO' and ano='2008' and wk=53""")
show("5g. GERESA IDs by notification date (27 Dec 2008 to 6 Jan 2009) and GERESA week: the week is the onset epi-week", """
pivot (select strptime(date_not,'%d/%m/%Y')::date notified, year||'-W'||lpad(week,2,'0') gweek, id from GL
       where strptime(date_not,'%d/%m/%Y')::date between '2008-12-27' and '2009-01-06' and year in ('2008','2009'))
on gweek using count(distinct id) order by notified""")
show("5h. 2009-SE53 rows with a twin (same ubigeo, age, sex, form, class, locality code) in nearby weeks of 2009", """
select wk, count(*) filter (where twin) rows_with_twin from (
  select n.wk, exists (select 1 from L x where x.ano='2009' and x.wk=n.wk and x.ubigeo=a.ubigeo and x.edad=a.edad and x.tipo_edad=a.tipo_edad
                        and x.sexo=a.sexo and x.diagnostic=a.diagnostic and x.tipo_dx=a.tipo_dx and x.localcod is not distinct from a.localcod) twin
  from (select * from L where ano='2009' and wk=53) a cross join (select unnest([1,2,3,4]) wk) n) group by 1 order by 1""")
show("5c2. GERESA Loreto distinct IDs per week around the 2008/2009 year end", """
select year, week::int wk, count(distinct id) ids from GL where (year='2008' and week::int>=50) or (year='2009' and week::int<=3) group by all order by 1, 2""")
show("5i. GERESA 2009 week 1, Loreto: notification dates of IDs in cells that hold 2009-SE53 rows vs other cells", """
with g as (select distinct ubigeo, age, age_units u, sex, id, strptime(date_not,'%d/%m/%Y')::date d from GL where year='2009' and week='1'),
     c as (select distinct ubigeo, age, u, sex from X53)
select case when c.ubigeo is null then 'other cells' else 'cells with 2009-SE53 rows' end cells, count(distinct id) ids,
  min(d) first_notified, round(avg(datediff('day', DATE '2008-12-31', d)),1) mean_days_after_dec_31,
  count(distinct id) filter (where d<'2009-01-04') notified_before_jan_4, round(100.0*count(distinct id) filter (where d<='2009-01-06')/count(distinct id),1) pct_by_jan_6
from g left join c using (ubigeo, age, u, sex) group by 1 order by 1""")
show("5e. Districts with 2009-SE53 rows: national rows near each year end", """
select departamento, distrito, ubigeo,
  count(*) filter (where (ano='2008' and wk>=52) or (ano='2009' and wk<=2)) near_2009,
  count(*) filter (where (ano='2009' and wk in (51,52)) or (ano='2010' and wk<=2)) near_2010
from L where ubigeo in (select ubigeo from L where ano='2009' and wk=53) group by all order by near_2010, near_2009 desc""")

# 6. Live snapshot vs closed file: CDC extract frozen at 2023-SE19 ----------------
con.execute(f"""create view M as select Departamnento dep, Ano ano, Semana::int wk, "Tipo de diagnóstico" t, DIS::int n
  from read_csv('{RAW}/mills-peru-dengue-province/2010_2021_cases_full_data.csv', header=true, all_varchar=true)""")
show("6. Closed years 2010-2022: CDC extract (frozen 2023-SE19) vs live file, by class", """
select a.ano, a.c file_c, a.p file_p, b.c extract_c, b.p extract_p from
 (select ano, count(*) filter (where tipo_dx='C') c, count(*) filter (where tipo_dx='P') p from L group by 1) a
 join (select ano, sum(n) filter (where t like 'C%') c, sum(n) filter (where t like 'P%') p from M group by 1) b using (ano)
order by 1""")
show("6b. 2023 by onset week: snapshot at 2023-SE19 vs closed file", """
select wk, s_c, s_p, s_c+s_p s_total, f_c, f_p, f_c+f_p f_total, round(100.0*(f_c+f_p)/(s_c+s_p)-100,1) pct_change,
  round(100.0*(s_c+s_p)/(f_c+f_p)-100,1) pct_snapshot_above_closed
from (select wk, sum(n) filter (where t like 'C%') s_c, sum(n) filter (where t like 'P%') s_p from M where ano='2023' group by 1)
join (select wk, count(*) filter (where tipo_dx='C') f_c, count(*) filter (where tipo_dx='P') f_p from L where ano='2023' group by 1) using (wk)
order by wk""")
show("6c. 2023 onset weeks 1-15 by department: snapshot vs closed (full join; NULL = no department in the snapshot)", """
select dep, s_c, s_p, f_c, f_p, coalesce(f_c,0)+coalesce(f_p,0)-coalesce(s_c,0)-coalesce(s_p,0) diff,
  round(100.0*(coalesce(f_c,0)+coalesce(f_p,0))/nullif(coalesce(s_c,0)+coalesce(s_p,0),0)-100,1) pct
from (select dep, coalesce(sum(n) filter (where t like 'C%'),0) s_c, coalesce(sum(n) filter (where t like 'P%'),0) s_p from M where ano='2023' and wk<=15 group by 1)
full join (select departamento dep, count(*) filter (where tipo_dx='C') f_c, count(*) filter (where tipo_dx='P') f_p from L where ano='2023' and wk<=15 group by 1) using (dep)
order by diff""")
# Names are normalised (accents and stray characters dropped) and districts keyed by department,
# province and district. Full joins keep cells that fall to 0 on either side.
NORM = "regexp_replace(upper(strip_accents(replace({}, chr(65533), 'N'))), '[^A-Z]', '', 'g')"  # U+FFFD is a corrupted Ñ in the file
show("6d. 2023 onset weeks 1-17: cells where the closed file has fewer confirmed cases than the snapshot", f"""
with sd as (select dep, wk, sum(n) filter (where t like 'C%') s from M where ano='2023' and wk<=17 and dep is not null group by all),
     fd as (select departamento dep, wk, count(*) filter (where tipo_dx='C') f, count(*) rows_ from L where ano='2023' and wk<=17 group by all),
     dw as (select dep, wk, coalesce(s,0) s, coalesce(f,0) f, rows_ from sd full join fd using (dep, wk)),
     sx as (select {NORM.format('Departamnento')} dep, {NORM.format('Provincia')} prov, {NORM.format('Distrito')} dist, Semana::int wk,
                   coalesce(sum(DIS::int) filter (where "Tipo de diagnóstico" like 'C%'),0) s
            from read_csv('{RAW}/mills-peru-dengue-province/2010_2021_cases_full_data.csv', header=true, all_varchar=true)
            where Ano='2023' and Semana::int<=17 and Departamnento is not null group by all),
     fx as (select {NORM.format('departamento')} dep, {NORM.format('provincia')} prov, {NORM.format('distrito')} dist, wk,
                   count(*) filter (where tipo_dx='C') f, count(*) rows_ from L where ano='2023' and wk<=17 group by all),
     lx as (select distinct {NORM.format('departamento')} dep, {NORM.format('provincia')} prov, {NORM.format('distrito')} dist from L),
     both_ as (select distinct dep, prov, dist from sx intersect select * from lx),
     xw as (select dep, prov, dist, wk, coalesce(s,0) s, coalesce(f,0) f, rows_
            from (select * from sx semi join both_ using (dep, prov, dist)) full join (select * from fx semi join both_ using (dep, prov, dist)) using (dep, prov, dist, wk))
select 'department-week' grain, count(*) cells, count(*) filter (where rows_ is not null) cells_with_closed_rows,
  count(*) filter (where f<s and rows_ is not null) fewer_with_closed_rows, sum(s-f) filter (where f<s and rows_ is not null) cases_fewer,
  count(*) filter (where s>0 and rows_ is null) no_closed_row, sum(s) filter (where s>0 and rows_ is null) snapshot_c_in_them,
  count(*) filter (where s>0 and f=0 and rows_>0) closed_rows_no_c, min(f-s) worst from dw
union all
select 'district-week, districts in both sources', count(*), count(*) filter (where rows_ is not null),
  count(*) filter (where f<s and rows_ is not null), sum(s-f) filter (where f<s and rows_ is not null),
  count(*) filter (where s>0 and rows_ is null), sum(s) filter (where s>0 and rows_ is null),
  count(*) filter (where s>0 and f=0 and rows_>0), min(f-s) from xw
union all
select 'districts in snapshot only', (select count(*) from (select distinct dep, prov, dist from sx except select * from both_)), null, null, null, null, null, null, null""")
show("6d2. Snapshot districts with no name match in the closed file", f"""
select dep, prov, dist from (select distinct {NORM.format('Departamnento')} dep, {NORM.format('Provincia')} prov, {NORM.format('Distrito')} dist
  from read_csv('{RAW}/mills-peru-dengue-province/2010_2021_cases_full_data.csv', header=true, all_varchar=true)
  where Ano='2023' and Semana::int<=17 and Departamnento is not null)
except select distinct {NORM.format('departamento')}, {NORM.format('provincia')}, {NORM.format('distrito')} from L order by 1, 2, 3""")
show("6e. Department-weeks with the largest confirmed drop", """
with sd as (select dep, wk, sum(n) filter (where t like 'C%') s from M where ano='2023' and wk<=17 and dep is not null group by all),
     fd as (select departamento dep, wk, count(*) filter (where tipo_dx='C') f from L where ano='2023' and wk<=17 group by all)
select dep, wk, coalesce(s,0) snapshot_c, coalesce(f,0) closed_c from sd full join fd using (dep, wk)
where coalesce(f,0) < coalesce(s,0) order by coalesce(f,0)-coalesce(s,0) limit 5""")

# 7. Year-end bulletins vs closed file --------------------------------------------
# Hand-copied from CDC Perú Boletín Epidemiológico SE 52 PDFs
# (https://www.dge.gob.pe/portal/docs/vigilancia/boletines/<year>/52.pdf), saved under data/raw/dge-boletines-2008-2014/.
# 2008-2010: narrative text (dengue clásico / sin señales). 2012-2014: Tabla 1, current-year cumulative,
# all three forms summed. 2025: boletin_2025_SE53, Tabla 2 national row.
BUL = [
    # year, confirmed, probable, discarded, total C+P at year end, note, matching filter on the closed file
    (2008, 3708, 9410, 3514, 13118, "dengue clásico only, SE52 text", "diagnostic='A97.0' and wk<=52"),
    (2009, 6495, 8813, 5246, 15308, "dengue clásico only, SE52 text; the 81 SE53 rows counted in SE1", "diagnostic='A97.0'"),
    (2010, 11253, 7293, 7012, 18546, "sin señales de alarma only, SE52 text", "diagnostic='A97.0' and wk<=52"),
    (2012, None, None, None, 4811 + 205 + 24948, "Tabla 1, all forms", "wk<=52"),
    (2013, None, None, None, 3530 + 73 + 10230, "Tabla 1, all forms", "wk<=52"),
    (2014, None, None, None, 4296 + 95 + 14537, "Tabla 1, all forms", "wk<=52"),
    (2025, 28112 + 5966, 4312 + 628, None, 39018, "SE53 Tabla 2, without and with alarm signs", "diagnostic in ('A97.0','A97.1')"),
]
# Each bulletin is compared with the same forms and epi-weeks of the closed file.
rows7 = []
for y, c, p, disc, tot, note, flt in BUL:
    fc, fp = con.execute(f"select count(*) filter (where tipo_dx='C'), count(*) filter (where tipo_dx='P') from L where ano='{y}' and {flt}").fetchone()
    rows7.append((str(y), c, p, disc, tot, fc, fp, note, flt))
con.execute("create table BUL (yr varchar, c int, p int, disc int, tot int, fc int, fp int, note varchar, flt varchar)")
con.executemany("insert into BUL values (?,?,?,?,?,?,?,?,?)", rows7)
show("7. Year-end bulletin (live) vs closed file, same forms and weeks", """
select yr, c bul_c, p bul_p, disc bul_discarded, tot bul_c_plus_p, fc file_c, fp file_p, fc+fp file_total,
  round(100.0*tot/(fc+fp)-100,1) pct_bulletin_over_file, note, flt file_filter
from BUL order by 1""")
print("\n7b. Prior-year columns in later bulletins equal the closed file:"
      "\n  2011 in the 2012 bulletin: 3508+176+24400 =", 3508 + 176 + 24400,
      "\n  2012 in the 2013 bulletin: 4862+199+23444 =", 4862 + 199 + 23444,
      "\n  2013 in the 2014 bulletin: 3479+72+9541   =", 3479 + 72 + 9541)
# 2025 SE53 bulletin, national row: 2024 and 2025 columns split by class and form.
show("7c. 2025-SE53 bulletin vs closed file, by form and class", """
select ano, diagnostic, tipo_dx, coalesce(f.n,0) file_rows, b.n bulletin from
 (select ano, diagnostic, tipo_dx, count(*) n from L where ano in ('2024','2025') group by all) f
 full join (values ('2024','A97.0','C',240833), ('2024','A97.0','P',3910), ('2024','A97.1','C',25811), ('2024','A97.1','P',241),
              ('2025','A97.0','C',28112), ('2025','A97.0','P',4312), ('2025','A97.1','C',5966), ('2025','A97.1','P',628),
              ('2024','A97.2','C',733), ('2024','A97.2','P',3), ('2025','A97.2','C',182), ('2025','A97.2','P',11))
   b(ano, diagnostic, tipo_dx, n) using (ano, diagnostic, tipo_dx) order by 1, 2, 3""")

# 8. COVID-19 -------------------------------------------------------------------
show("8. 2020 weekly: national and Tumbes counts and P share (state of emergency from SE12)", f"""
select wk, count(*) nat, round(100*avg((tipo_dx='P')::int)) nat_pct_p,
  count(*) filter (where departamento='TUMBES') tumbes, round(100*avg((tipo_dx='P')::int) filter (where departamento='TUMBES')) tumbes_pct_p
from L where ano='2020' and wk between 4 and 42 group by 1 order by 1""")
show("8c. Tumbes P share: 2020 quarantine weeks (SE12-26), rest of 2020, and 2019", """
select case when ano='2019' then '2019' when wk between 12 and 26 then '2020 SE12-26' else '2020 other weeks' end period,
  count(*) n, round(100*avg((tipo_dx='P')::int),1) pct_p
from L where departamento='TUMBES' and ano in ('2019','2020') group by 1 order by 1""")
show("8b. Pilot 4-week blocks, 2019-2021", f"""
pivot (select departamento d, ano||'-SE'||lpad(((wk-1)//4*4+1)::varchar,2,'0') blk, count(*) n from L
       where departamento in {PILOT} and ano in ('2019','2020','2021') group by all) on d using first(n) order by blk""")

# 9. Outbreak years -------------------------------------------------------------
show("9. Outbreak years: peak onset week and totals, national and pilot", f"""
with w as (select ano, wk, count(*) n, count(*) filter (where departamento in {PILOT}) pil from L group by all)
select ano, sum(n) total, arg_max(wk,n) nat_peak_wk, max(n) nat_peak, sum(pil) pilot, arg_max(wk,pil) pilot_peak_wk, max(pil) pilot_peak
from w where ano in ('2015','2017','2022','2023','2024','2025') group by 1 order by 1""")
show("9b. Pilot rows per year", f"""
pivot (select departamento d, ano, count(*) n from L where departamento in {PILOT} group by all) on d using first(n) order by ano""")
show("9c. Implausible ages (tipo_edad='A', edad > 110)", """
select ano, count(*) n, list(edad) ages from L where tipo_edad='A' and edad::int>110 group by 1 order by 1""")
