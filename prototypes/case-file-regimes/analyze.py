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
show("1b. P share by department, 2000-2008 (percent)", """
pivot (select departamento d, ano, round(100*avg((tipo_dx='P')::int))::int p from L where ano<='2009' group by all)
on ano using first(p) order by d""")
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
show("3. Loreto 2000-2021: national rows matched one-for-one by distinct GERESA case IDs (same district, year, week, age, sex)", """
select case when n_dup>0 then 'rows in identical-row groups' else 'singleton rows' end kind,
  sum(n) national_rows, sum(least(n, coalesce(d,0))) matched, round(100.0*sum(least(n, coalesce(d,0)))/sum(n),1) pct_matched
from N left join ND using (ubigeo, yr, wk, age, u, sex) group by 1""")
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

# 5. Week 53 --------------------------------------------------------------------
show("5. Week-53 rows by year (MMWR 53-week years: 2003, 2008, 2014, 2020, 2025)", """
select ano, count(*) n, string_agg(distinct departamento, ', ') depts from L where wk=53 group by 1 order by 1""")
show("5b. 2009-SE53 by department", "select departamento, count(*) n from L where ano='2009' and wk=53 group by 1 order by 2 desc")

# 6. Live snapshot vs closed file: CDC extract frozen at 2023-SE19 ----------------
con.execute(f"""create view M as select Departamnento dep, Ano ano, Semana::int wk, "Tipo de diagnóstico" t, DIS::int n
  from read_csv('{RAW}/mills-peru-dengue-province/2010_2021_cases_full_data.csv', header=true, all_varchar=true)""")
show("6. Closed years 2010-2022: CDC extract (frozen 2023-SE19) vs live file, by class", """
select a.ano, a.c file_c, a.p file_p, b.c extract_c, b.p extract_p from
 (select ano, count(*) filter (where tipo_dx='C') c, count(*) filter (where tipo_dx='P') p from L group by 1) a
 join (select ano, sum(n) filter (where t like 'C%') c, sum(n) filter (where t like 'P%') p from M group by 1) b using (ano)
order by 1""")
show("6b. 2023 by onset week: snapshot at 2023-SE19 vs closed file", """
select wk, s_c, s_p, s_c+s_p s_total, f_c, f_p, f_c+f_p f_total, round(100.0*(f_c+f_p)/(s_c+s_p)-100,1) pct_change
from (select wk, sum(n) filter (where t like 'C%') s_c, sum(n) filter (where t like 'P%') s_p from M where ano='2023' group by 1)
join (select wk, count(*) filter (where tipo_dx='C') f_c, count(*) filter (where tipo_dx='P') f_p from L where ano='2023' group by 1) using (wk)
order by wk""")
show("6c. 2023 onset weeks 1-15 by department: snapshot vs closed", """
select dep, s_c, s_p, f_c, f_p, f_c+f_p-s_c-s_p diff, round(100.0*(f_c+f_p)/(s_c+s_p)-100,1) pct
from (select dep, sum(n) filter (where t like 'C%') s_c, coalesce(sum(n) filter (where t like 'P%'),0) s_p from M where ano='2023' and wk<=15 group by 1)
join (select departamento dep, count(*) filter (where tipo_dx='C') f_c, count(*) filter (where tipo_dx='P') f_p from L where ano='2023' and wk<=15 group by 1) using (dep)
order by diff""")

# 7. Year-end bulletins vs closed file --------------------------------------------
# Hand-copied from CDC Perú Boletín Epidemiológico SE 52 PDFs
# (https://www.dge.gob.pe/portal/docs/vigilancia/boletines/<year>/52.pdf), saved under data/raw/dge-boletines-2008-2014/.
# 2008-2010: narrative text (dengue clásico / sin señales). 2012-2014: Tabla 1, current-year cumulative,
# all three forms summed. 2025: boletin_2025_SE53, Tabla 2 national row.
BUL = [
    # year, confirmed, probable, discarded, total C+P at year end, note
    (2008, 3708, 9410, 3514, 13118, "dengue clásico only, SE52 text"),
    (2009, 6495, 8813, 5246, 15308, "dengue clásico only, SE52 text"),
    (2010, 11253, 7293, 7012, 18546, "sin señales de alarma only, SE52 text"),
    (2012, None, None, None, 4811 + 205 + 24948, "Tabla 1, all forms"),
    (2013, None, None, None, 3530 + 73 + 10230, "Tabla 1, all forms"),
    (2014, None, None, None, 4296 + 95 + 14537, "Tabla 1, all forms"),
]
con.execute("create table BUL (yr varchar, c int, p int, disc int, tot int, note varchar)")
con.executemany("insert into BUL values (?,?,?,?,?,?)", [(str(y), *rest) for y, *rest in BUL])
show("7. Year-end bulletin (live) vs closed file", """
select b.yr, b.c bul_c, b.p bul_p, b.disc bul_discarded, b.tot bul_c_plus_p,
  f.c file_c, f.p file_p, f.c+f.p file_total, round(100.0*b.tot/(f.c+f.p)-100,1) pct_bulletin_over_file, b.note
from BUL b join (select ano, count(*) filter (where tipo_dx='C') c, count(*) filter (where tipo_dx='P') p from L group by 1) f
on f.ano=b.yr order by 1""")
print("\n7b. Prior-year columns in later bulletins equal the closed file:"
      "\n  2011 in the 2012 bulletin: 3508+176+24400 =", 3508 + 176 + 24400,
      "\n  2012 in the 2013 bulletin: 4862+199+23444 =", 4862 + 199 + 23444,
      "\n  2013 in the 2014 bulletin: 3479+72+9541   =", 3479 + 72 + 9541)
# 2025 SE53 bulletin, national row: 2024 and 2025 columns split by class, without (A97.0) and with (A97.1) alarm signs.
show("7c. 2025-SE53 bulletin vs closed file, A97.0 and A97.1 by class", """
select f.ano, f.diagnostic, f.tipo_dx, f.n file_rows, b.n bulletin from
 (select ano, diagnostic, tipo_dx, count(*) n from L where ano in ('2024','2025') and diagnostic in ('A97.0','A97.1') group by all) f
 join (values ('2024','A97.0','C',240833), ('2024','A97.0','P',3910), ('2024','A97.1','C',25811), ('2024','A97.1','P',241),
              ('2025','A97.0','C',28112), ('2025','A97.0','P',4312), ('2025','A97.1','C',5966), ('2025','A97.1','P',628))
   b(ano, diagnostic, tipo_dx, n) using (ano, diagnostic, tipo_dx) order by 1, 2, 3""")

# 8. COVID-19 -------------------------------------------------------------------
show("8. 2020 weekly: national and Tumbes counts and P share (state of emergency from SE12)", f"""
select wk, count(*) nat, round(100*avg((tipo_dx='P')::int)) nat_pct_p,
  count(*) filter (where departamento='TUMBES') tumbes, round(100*avg((tipo_dx='P')::int) filter (where departamento='TUMBES')) tumbes_pct_p
from L where ano='2020' and wk between 4 and 30 group by 1 order by 1""")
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
