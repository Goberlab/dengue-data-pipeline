# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow>=17", "openpyxl>=3.1"]
# ///
"""PROTOTYPE (ticket #11). What does `ubigeo` mean in the national case file,
and which codes are valid in which years?

Reads the parquet written by load.py plus creations_2000_2026.csv (the 72
district creations from the district-geography research, #7). Prints every
number cited in docs/prototypes/ubigeo-validity.md and writes CSVs under
data/prototypes/ubigeo-validity/. Set DENGUE_DATA when running from a worktree
that has no data/ folder.
"""
import datetime as dt
import json
import os
import re
import unicodedata
from pathlib import Path

import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_rows", 400)
pd.set_option("display.max_columns", 40)

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DENGUE_DATA", HERE.parents[1] / "data"))
RAW = DATA / "raw"
OUT = DATA / "prototypes/ubigeo-validity"

c = pd.read_parquet(OUT / "cases.parquet")
s = pd.read_parquet(OUT / "sisconcode.parquet")
cr = pd.read_csv(HERE / "creations_2000_2026.csv", dtype=str)
PILOT = {"14", "20", "24"}
c["ew"] = c.ano * 100 + c.semana  # sortable onset epi-week key


def norm(x) -> str:
    x = str(x).upper().replace("�", "N")  # case file has U+FFFD where Ñ was
    x = "".join(ch for ch in unicodedata.normalize("NFD", x) if unicodedata.category(ch) != "Mn")
    return " ".join(re.sub(r"[^A-Z ]", " ", x).split())


def h(title: str) -> None:
    print(f"\n{'=' * 8} {title} {'=' * 8}")


def week1_start(year: int) -> dt.date:
    """MINSA follows the CDC epi-week rule: weeks run Sunday to Saturday and
    week 1 is the week holding 4 January."""
    jan4 = dt.date(year, 1, 4)
    return jan4 - dt.timedelta(days=(jan4.weekday() + 1) % 7)


def epiweek(d: dt.date) -> int:
    y = d.year + 1 if d >= week1_start(d.year + 1) else d.year if d >= week1_start(d.year) else d.year - 1
    return y * 100 + (d - week1_start(y)).days // 7 + 1


cal_file = DATA / "prototypes/climate-district-week/minsa_calendar.parquet"
if cal_file.exists():  # check the rule against the MINSA calendar built for #24 (2018 on)
    cal = pd.read_parquet(cal_file)
    bad = sum(epiweek(d.date()) != y * 100 + w for d, y, w in zip(cal.date, cal.epi_year, cal.epi_week))
    print(f"epi-week rule vs MINSA calendar: {bad} mismatches in {len(cal)} days")

# --------------------------------------------------------------------------
h("1. Dictionary wording")
pkg = json.loads((RAW / "datosabiertos-dengue/package_show.json").read_text())
pkg = pkg.get("result", pkg)
pkg = pkg[0] if isinstance(pkg, list) else pkg
for tr in re.findall(r"<tr>(.*?)</tr>", pkg["notes"], flags=re.S):
    cells = [" ".join(re.sub(r"<[^>]+>|&nbsp;", " ", td).split()) for td in re.findall(r"<td>(.*?)</td>", tr, flags=re.S)]
    if cells and cells[0] in {"distrito", "semana", "diresa", "ubigeo", "localcod"}:
        print(" | ".join(cells))

# --------------------------------------------------------------------------
h("2. Code format and names")
print("rows", len(c), "| distinct ubigeo", c.ubigeo.nunique(), "| all 6 digits:", c.ubigeo.str.fullmatch(r"\d{6}").all())
combos = c.groupby("ubigeo")[["departamento", "provincia", "distrito"]].nunique()
print("codes whose dep/prov/dist names vary across rows:", int((combos > 1).any(axis=1).sum()))
v9 = s[s.version == 9].set_index("ubigeo")
names = c.drop_duplicates("ubigeo").set_index("ubigeo")[["departamento", "provincia", "distrito"]]
for col in ["provincia", "distrito"]:
    diff = names[names[col].map(norm) != v9.reindex(names.index)[col].map(norm)]
    pairs = diff[col].to_frame("case_file").assign(sisconcode_2026=v9.reindex(diff.index)[col])
    print(f"{col} names differing from SISCONCODE 2026 after accent/Ñ folding ({len(diff)} codes):")
    print(pairs.value_counts().rename("codes").to_string())
print("names with U+FFFD:", {col: int(names[col].str.contains("�").sum()) for col in ["provincia", "distrito"]})
print("hyphenated district names:", names[names.distrito.str.contains("-")].distrito.tolist())

# --------------------------------------------------------------------------
h("3. Codes against INEI code lists, dated by onset epi-week")
ever = s.groupby("ubigeo").version.apply(lambda v: ",".join(map(str, sorted(v))))
codes = (c.groupby("ubigeo").agg(rows=("rownum", "size"), first_year=("ano", "min"), last_year=("ano", "max"))
         .reset_index().merge(names.reset_index(), on="ubigeo"))
codes["sisconcode_versions"] = codes.ubigeo.map(ever)
print("codes in no SISCONCODE version:", int(codes.sisconcode_versions.isna().sum()))
print("codes absent from SISCONCODE 2026 (v9):", int((~codes.ubigeo.isin(v9.index)).sum()))
for k, v in {"120699": "Mazamari - Pangoa (SISCONCODE v1 only)", "160109": "Putumayo before 2014",
             "160114": "Teniente Manuel Clavero before 2014"}.items():
    print(f"retired code {k} ({v}): {int((c.ubigeo == k).sum())} rows | SISCONCODE versions: {ever.get(k, '-')}")
# Re-keyed codes carrying rows dated before the change. Law changes use the
# El Peruano publication date's epi-week; the 120699 merge is a code-list
# interval (SISCONCODE v1, labelled 2010, replaced by v3 labelled 2014).
rekeyed = [("160801", "Putumayo", "Ley 30186", dt.date(2014, 5, 6), "160109"),
           ("160803", "Teniente Manuel Clavero", "Ley 30186", dt.date(2014, 5, 6), "160114"),
           *[(u, n, "Ley 28593", dt.date(2005, 8, 2), "1602xx") for u, n in
             [("160701", "Barranca"), ("160702", "Cahuapanas"), ("160703", "Manseriche"),
              ("160704", "Morona"), ("160705", "Pastaza")]]]
out = []
for u, n, law, d, old in rekeyed:
    x = c[c.ubigeo == u]
    out.append(dict(ubigeo=u, distrito=n, change=f"{law} {d}", change_epiweek=epiweek(d), code_at_the_time=old,
                    rows=len(x), rows_before_change=int((x.ew < epiweek(d)).sum())))
for u, n in [("120604", "Mazamari"), ("120606", "Pangoa")]:
    x = c[c.ubigeo == u]
    out.append(dict(ubigeo=u, distrito=n, change="INEI list used 120699 in 2010-2013 (v1)", change_epiweek=None,
                    code_at_the_time="120699", rows=len(x), rows_before_change=int(x.ano.between(2010, 2013).sum()),
                    rows_2014=int((x.ano == 2014).sum())))
rk = pd.DataFrame(out)
print(rk.to_string(index=False))
mp = c[c.ubigeo.isin(["120604", "120606"])]
print("Mazamari/Pangoa rows before 2010 (no INEI list or law to test them against):", int((mp.ano < 2010).sum()),
      mp[mp.ano < 2010].ubigeo.value_counts().to_dict())
print("rows a code-list-of-the-time check would wrongly reject:", int(rk.rows_before_change.sum()),
      "(re-keyed codes before their law, plus Mazamari/Pangoa under their own codes while v1 listed 120699)")
pm = c[(c.ubigeo == "160801") & c.localcod.str.startswith("160109")]
print("160801 rows whose localcod keeps the pre-2014 160109 prefix:", len(pm), "years", pm.ano.min(), "to", pm.ano.max())
print("Putumayo 160801 rows in 2014 by onset week:", sorted(c[(c.ubigeo == "160801") & (c.ano == 2014)].semana))
print("Datem rows in 2005 by (ubigeo, week):",
      c[c.ubigeo.str.startswith("1607") & (c.ano == 2005)][["ubigeo", "semana"]].values.tolist())
print("160701 rows whose localcod still carries an Alto Amazonas prefix (1602):",
      c[(c.ubigeo == "160701") & c.localcod.str.startswith("1602")][["ano", "semana", "localcod"]].values.tolist())
rel = DATA / "prototypes/case-file-regimes/release_2024-07-17.parquet"
if rel.exists():  # parsed by the #9 prototype; #10 reported the same count
    r = pd.read_parquet(rel, columns=["ubigeo", "ano"])
    print("July 2024 release: rows with ubigeo 999999:", int((r.ubigeo == "999999").sum()),
          "years", sorted(r[r.ubigeo == "999999"].ano.unique().tolist())[:1], "to",
          sorted(r[r.ubigeo == "999999"].ano.unique().tolist())[-1:], "| in the current file:", int((c.ubigeo == "999999").sum()))
    rel2 = DATA / "prototypes/case-file-regimes/release_2024-12-11.parquet"
    if rel2.exists():  # deleted or reassigned? compare year totals with the next release
        r2 = pd.read_parquet(rel2, columns=["ubigeo", "ano"])
        dd = pd.DataFrame({"jul_2024": r.groupby("ano").size(), "dec_2024": r2.groupby("ano").size(),
                           "rows_999999": r[r.ubigeo == "999999"].groupby("ano").size()}).fillna(0).astype(int)
        dd["drop"] = dd.jul_2024 - dd.dec_2024
        print("year totals, July vs December 2024 release:")
        print(dd.loc["2009":"2022"].T.to_string())
        print("total drop 2009-2022:", int(dd.loc["2009":"2022", "drop"].sum()))
print("re-keyed rows before their dated law:", int(rk[rk.change_epiweek.notna()].rows_before_change.sum()),
      "| Mazamari/Pangoa rows in 2010-2013, assuming v1 applied to those years:",
      int(rk[rk.change_epiweek.isna()].rows_before_change.sum()))
bag = c[c.ubigeo == "010201"]
print(f"Bagua 010201: {int((bag.ano < 2006).sum())} rows before 2006; La Peca 010206 first row "
      f"{c[c.ubigeo == '010206'].ano.min()}; top 010201 localities before 2009:",
      bag[bag.ano < 2009].localidad.value_counts().head(8).to_dict())

# --------------------------------------------------------------------------
h("4. District created vs first observed onset")
v9n = s[s.version == 9].assign(dn=lambda d: d.departamento.map(norm), tn=lambda d: d.distrito.map(norm))
PARENT_OVERRIDE = {  # names the generic resolver cannot place, checked by hand against SISCONCODE 2026
    ("160803", "Putumayo"): "160801", ("160802", "Putumayo"): "160801", ("160804", "Putumayo"): "160801",
    ("250107", "Campo Verde"): "250102",   # SISCONCODE spells it Campoverde
    ("100112", "Quisqui"): "100106",       # SISCONCODE: Quisqui (Kichki)
    ("050116", "Huamanga districts"): "UNRESOLVED",  # #7 lists Ayacucho and Jesús Nazareno plus this vague entry
}
unresolved = []
def resolve(child, pname, dept):
    if (child, pname) in PARENT_OVERRIDE:
        p = PARENT_OVERRIDE[(child, pname)]
    else:
        hit = v9n[v9n.tn == norm(pname)]
        if len(hit) > 1:
            hit = hit[hit.dn == norm(dept)] if (hit.dn == norm(dept)).any() else hit
        if len(hit) > 1:
            hit = hit[hit.ubigeo.str[:4] == child[:4]] if (hit.ubigeo.str[:4] == child[:4]).any() else hit
        p = hit.ubigeo.iloc[0] if len(hit) == 1 else "UNRESOLVED"
    if p == "UNRESOLVED":
        unresolved.append((child, pname))
        return None
    return p
cr["parents"] = [",".join(p for p in (resolve(r.ubigeo, n, r.departamento) for n in r.parent_names.split(";")) if p)
                 for r in cr.itertuples()]
print("parent names left unresolved:", unresolved)
cr["created_epiweek"] = [epiweek(dt.date.fromisoformat(d)) for d in cr.published]
cr["created_year"] = cr.created_epiweek // 100
firstew = c.groupby("ubigeo").ew.min()
cr["first_observed_onset"] = cr.ubigeo.map(firstew)
cr["rows"] = cr.ubigeo.map(c.groupby("ubigeo").size()).fillna(0).astype(int)
cr["rows_before_creation"] = [int(((c.ubigeo == u) & (c.ew < w)).sum()) for u, w in zip(cr.ubigeo, cr.created_epiweek)]
cr["lag_years"] = cr.first_observed_onset // 100 - cr.created_year  # epi-year difference
def week_start(ew):
    return week1_start(int(ew) // 100) + dt.timedelta(weeks=int(ew) % 100 - 1)
cr["elapsed_years"] = [round((week_start(f) - dt.date.fromisoformat(d)).days / 365.25, 2) if f == f else None
                       for f, d in zip(cr.first_observed_onset, cr.published)]
cr["first_sisconcode"] = cr.ubigeo.map(s.groupby("ubigeo").version_year.min())
pc_ = c[["ubigeo", "ew"]]
def parent_rows(ps, lo, hi=None):
    if not ps:
        return 0
    m = pc_.ubigeo.isin(ps.split(",")) & (pc_.ew >= lo)
    return int((m & (pc_.ew < hi)).sum()) if hi else int(m.sum())
# The gap: parent rows from the creation epi-week up to the week before the child's first observed onset.
cr["parent_rows_in_gap"] = [parent_rows(ps, lo, hi) if hi == hi else parent_rows(ps, lo)
                            for ps, lo, hi in zip(cr.parents, cr.created_epiweek, cr.first_observed_onset)]
cols = ["ubigeo", "distrito", "departamento", "published", "created_epiweek", "first_sisconcode", "first_observed_onset",
        "lag_years", "elapsed_years", "rows", "rows_before_creation", "parents", "parent_rows_in_gap"]
print(cr[cols].to_string(index=False))
reporting = cr[cr.rows > 0]
lagged = reporting[reporting.ubigeo != "010201"]
print(f"\n{len(cr)} districts created 2000-2026; {len(reporting)} have rows; never reporting: {len(cr) - len(reporting)}")
print("lag in epi-years, Bagua excluded:", lagged.lag_years.describe().round(1).to_dict())
print("elapsed years from law to first onset week, Bagua excluded:", lagged.elapsed_years.describe().round(2).to_dict())
silent = cr[(cr.rows == 0) & (cr.parent_rows_in_gap > 0)]
print("districts with no rows whose parents have rows after the creation:", len(silent))
print(silent[["ubigeo", "distrito", "published", "parents", "parent_rows_in_gap"]].to_string(index=False))
cr[cols + ["law", "parent_names"]].to_csv(OUT / "created_vs_first_report.csv", index=False)

# --------------------------------------------------------------------------
h("5. Split families with parent rows in the gap (all listed; yearly tables for >= 100 rows or pilot)")
pop = pd.read_excel(RAW / "inei-poblacion-2018-2026/pob_2018_2026.xlsx", header=None, dtype=str, skiprows=6)
pop = pop[pop[0].str.fullmatch(r"\d{6}", na=False) & ~pop[0].str.endswith("00")].set_index(0)
popnum = pop[[2, 3, 4, 5, 6, 7, 8, 9, 10]].apply(pd.to_numeric, errors="coerce")
popnum.columns = range(2018, 2027)
yr = c.groupby(["ubigeo", "ano"]).size().unstack(fill_value=0)
fam_rows = []
for r in cr[cr.parent_rows_in_gap > 0].itertuples():  # every child whose parents had rows in the gap, silent ones too
    if not r.parents:
        continue
    fam = [r.ubigeo] + r.parents.split(",")
    first_pop_year = next((y for y in popnum.columns if pd.notna(popnum.at[r.ubigeo, y])), None) if r.ubigeo in popnum.index else None
    pop_share = (popnum.at[r.ubigeo, first_pop_year] / popnum.loc[popnum.index.intersection(fam), first_pop_year].sum()
                 if first_pop_year else float("nan"))
    silent = r.first_observed_onset != r.first_observed_onset
    after = c[c.ubigeo.isin(fam) & (c.ew >= (r.first_observed_onset if not silent else 999999))]
    share_after = (after.ubigeo == r.ubigeo).mean() if len(after) else float("nan")
    fam_rows.append(dict(child=r.ubigeo, name=r.distrito, created=r.published, created_epiweek=r.created_epiweek,
                         first_onset=None if silent else int(r.first_observed_onset),
                         parents=r.parents, parent_rows_in_gap=r.parent_rows_in_gap,
                         child_share_after=round(share_after, 2), pop_share=round(pop_share, 2), pop_year=first_pop_year))
fams = pd.DataFrame(fam_rows).sort_values("parent_rows_in_gap", ascending=False)
print(fams.to_string(index=False))
fams.to_csv(OUT / "split_families.csv", index=False)
for r in fams[(fams.parent_rows_in_gap >= 100) | fams.child.str[:2].isin(PILOT)].itertuples():
    fam = [r.child] + r.parents.split(",")
    y0 = int(cr.loc[cr.ubigeo == r.child, "created_year"].iloc[0])
    sub = yr.reindex(fam).fillna(0).astype(int).reindex(columns=range(max(2000, y0 - 2), 2026), fill_value=0)
    print(f"\n{r.child} {r.name} (created {r.created}, first onset {int(r.first_onset) if pd.notna(r.first_onset) else 'none'}), rows per year:")
    print(sub.to_string())

# --------------------------------------------------------------------------
h("6. Pilot regions")
piura = yr.reindex(["200101", "200115", "200104"]).fillna(0).astype(float).loc[:, 2008:]
piura.loc["200101+200115"] = piura.loc["200101"] + piura.loc["200115"]
piura.loc["share_200115"] = (piura.loc["200115"] / piura.loc["200101+200115"]).round(2)
print("Piura, Veintiseis de Octubre and Castilla (neighbour, no split), rows per year:")
print(piura.to_string())
print("\nPiura 2016 rows by onset week (parent 200101, child 200115):")
print(c[(c.ano == 2016) & c.ubigeo.isin(["200101", "200115"])].groupby(["semana", "ubigeo"]).size().unstack(fill_value=0).T.to_string())
tum = c[c.ubigeo.isin(["240201", "240202", "240203"]) & c.ano.between(2004, 2010)]
print("\nZorritos, Casitas, Canoas de Punta Sal rows per year:")
print(tum.groupby(["ubigeo", "ano"]).size().unstack(fill_value=0).to_string())
t09 = tum[(tum.ano == 2009)]
print("2009 by onset week:")
print(t09.groupby(["ubigeo", "semana"]).size().unstack(fill_value=0).to_string())
par_t = c[c.ubigeo.isin(["240201", "240202"])]
cw = int(cr.loc[cr.ubigeo == "240203", "created_epiweek"].iloc[0])
print("Zorritos/Casitas rows from Canoas's creation week to end of 2008:", int(((par_t.ew >= cw) & (par_t.ano <= 2008)).sum()),
      "| 2009 before Canoas's first onset:", int(par_t.ew.between(200901, firstew["240203"] - 1).sum()),
      "| 2006 rows before the creation week:", int(((par_t.ano == 2006) & (par_t.ew < cw)).sum()))
print("Zorritos/Casitas 2009 rows before Canoas's first onset week, by locality:",
      t09[(t09.ubigeo != "240203") & (t09.ew < firstew["240203"])].localidad.value_counts().to_dict())
pilot_dist = s[(s.version == 9) & s.ubigeo.str[:2].isin(PILOT)]
pcov = pilot_dist.assign(rows=pilot_dist.ubigeo.map(c.groupby("ubigeo").size()).fillna(0).astype(int))
print("\npilot districts:", len(pcov), "| with >=1 row:", int((pcov.rows > 0).sum()),
      pcov.groupby(pcov.ubigeo.str[:2]).apply(lambda d: f"{(d.rows > 0).sum()}/{len(d)}", include_groups=False).to_dict())
print("pilot districts with no rows:", pcov[pcov.rows == 0][["ubigeo", "distrito"]].values.tolist())
pd_ = v9.reset_index()
pd_ = pd_[pd_.ubigeo.str[:2].isin(PILOT)].assign(dn=lambda d: d.distrito.map(norm))
print("pilot district names shared within the pilot:", pd_[pd_.dn.duplicated(keep=False)][["ubigeo", "distrito"]].values.tolist())

# --------------------------------------------------------------------------
h("7. Coverage")
dep = v9.reset_index().assign(dep=lambda d: d.ubigeo.str[:2]).groupby("dep").agg(name=("departamento", "first"),
                                                                                   districts=("ubigeo", "size"))
dep["districts_with_rows"] = codes.groupby(codes.ubigeo.str[:2]).size()
dep["rows"] = c.groupby(c.ubigeo.str[:2]).size()
print(dep.fillna(0).astype({"districts_with_rows": int, "rows": int}).to_string())
print("Puno provinces with rows:", c[c.ubigeo.str[:2] == "21"].provincia.value_counts().to_dict())
print("\ndistricts with >=1 row, by year:")
print(c.groupby("ano").ubigeo.nunique().to_frame("districts").T.to_string())
codes.to_csv(OUT / "codes_in_case_file.csv", index=False)
late = codes[codes.first_year >= 2014]
new = late.ubigeo.isin(cr.ubigeo)
print(f"{len(late)} of {len(codes)} codes first appear in 2014 or later; {int(new.sum())} were created since 2000, "
      f"{int((~new).sum())} existed before 2000")

# --------------------------------------------------------------------------
h("8. diresa: notifier or jurisdiction of the ubigeo?")
dy = c.groupby(["ubigeo", "ano"]).diresa.agg(["nunique", lambda x: x.value_counts().iloc[0], "size"])
dy.columns = ["n_diresa", "modal_rows", "rows"]
print("district-years with more than one diresa, by year:", dy[dy.n_diresa > 1].reset_index().ano.value_counts().sort_index().to_dict())
multi = dy[dy.n_diresa > 1].reset_index()[["ubigeo", "ano"]]
mm = c.merge(multi, on=["ubigeo", "ano"])
print("those district-years by year, province and the codes they carry:")
for (y, d, pv, ds), g in mm.groupby(["ano", "departamento", "provincia", "distrito"]):
    print(y, d, pv, ds, {k or "blank": int(v) for k, v in g.diresa.value_counts().items()})
print(f"district-years with more than one diresa: {int((dy.n_diresa > 1).sum())} of {len(dy)}; "
      f"rows outside the modal diresa of their district-year: {int((dy.rows - dy.modal_rows).sum())}")
for u, n in [("200114", "Tambogrande"), ("200111", "Las Lomas"), ("200101", "Piura"), ("200601", "Sullana")]:
    print(f"{u} {n}: diresa counts", c[c.ubigeo == u].diresa.value_counts().to_dict())
m = c[c.provincia.isin(["MORROPON", "HUANCABAMBA"]) & (c.ano == 2022)]
print("Morropón + Huancabamba 2022, diresa by onset week:")
print(m.groupby(["diresa", "semana"]).size().unstack(fill_value=0).to_string())
hb = c[c.provincia == "HUANCABAMBA"]
print("Huancabamba province, diresa by district before and from 2022:")
print(pd.crosstab(hb.distrito, [hb.ano.ge(2022).map({False: "before 2022", True: "2022 on"}), hb.diresa]).to_string())
pi = c[c.ubigeo.str[:2] == "20"]
mix = pd.crosstab(pi.provincia + " / " + pi.distrito, pi.diresa)
print("Piura districts with rows under more than one of 31/32/48:")
print(mix[(mix[["31", "32", "48"]] > 0).sum(axis=1) > 1].to_string())
pi2 = pi.assign(period=pi.ano.ge(2022).map({False: "before 2022", True: "2022 on"}))
print("Piura department, rows by province, period and diresa:")
print(pd.crosstab([pi2.provincia, pi2.period], pi2.diresa).to_string())
print("Ayabaca by district and diresa:", pd.crosstab(pi[pi.provincia == "AYABACA"].distrito, pi[pi.provincia == "AYABACA"].diresa).to_dict("index"))
print("Frías rows under 48:", pi[(pi.ubigeo == "200202") & (pi.diresa == "48")][["ano", "semana"]].values.tolist())
j05 = c[(c.ano == 2005) & c.provincia.isin(["JAEN", "SAN IGNACIO"])]
print("Jaén + San Ignacio 2005 rows by diresa:", j05.diresa.value_counts().to_dict())
print("Piura province districts by diresa:", pd.crosstab(pi[pi.provincia == "PIURA"].distrito, pi[pi.provincia == "PIURA"].diresa).to_dict("index"))
jc = c[(c.ano == 2025) & c.provincia.isin(["JAEN", "SAN IGNACIO"])]
print("Jaén + San Ignacio 2025, onset-week range by diresa:", {d: (int(g.semana.min()), int(g.semana.max()), len(g)) for d, g in jc.groupby("diresa")})
print("diresa 35 rows by province and year (Cajamarca):")
print(c[c.diresa == "35"].groupby(["provincia", "ano"]).size().unstack(fill_value=0).loc[:, 2005:].to_string())
blank = c[c.diresa == ""]
print("blank diresa rows:", blank.groupby(["ubigeo", "distrito", "ano"]).size().to_dict())
known = c[c.diresa != ""]
dmap = known.groupby("diresa").ubigeo.agg(lambda x: x.str[:2].value_counts().index[0])
cross = known[known.diresa.map(dmap) != known.ubigeo.str[:2]]
print(f"rows whose diresa's usual department differs from the ubigeo department: {len(cross)}")
print(cross.groupby(["ano", "diresa"]).size().to_dict())
lam05 = c[(c.ano == 2005) & (c.diresa == "14")]
print(f"Lambayeque diresa 2005: {len(lam05)} rows, {int((lam05.ubigeo.str[:2] != '14').sum())} outside Lambayeque:",
      lam05[lam05.ubigeo.str[:2] != "14"].distrito.value_counts().to_dict())
print("rows by department with no or almost no local transmission:",
      {d: int((c.ubigeo.str[:2] == d).sum()) for d in ["04", "09", "18", "23"]})

# --------------------------------------------------------------------------
h("9. Locality codes never named in this extract")
# localcod is the district code plus a locality number, blank before 2007.
# A code that never carries a name in any row of this extract may be one whose
# locality was renumbered elsewhere; it is a lead, not proof.
print("localcod fill rate by year:", c.groupby("ano").localcod.apply(lambda x: round(x.str.fullmatch(r"\d{10}").mean(), 2)).to_dict())
print("localcod lengths:", c.localcod.str.len().value_counts().to_dict())
lc = c[c.localcod.str.fullmatch(r"\d{10}")].copy()
named = (~lc.localidad.isin(["NULL", ""])).groupby(lc.localcod).any()
never = set(named[~named].index)
lc["never_named"] = lc.localcod.isin(never)
print(f"{len(never)} never-named 10-digit codes carry {int(lc.never_named.sum()):,} of {len(lc):,} coded rows")
top = (lc[lc.never_named].groupby(["ubigeo", "distrito"])
       .agg(rows=("rownum", "size"), first=("ano", "min"), last=("ano", "max"), codes=("localcod", "nunique")))
top["share_of_all_never_named"] = (top.rows / lc.never_named.sum()).round(3)
top["share_of_district_coded_rows"] = (top.rows / lc.groupby(["ubigeo", "distrito"]).size().reindex(top.index)).round(3)
print(top.sort_values("rows", ascending=False).head(17).to_string())
panel = []
for u, label in [("200101", "Piura (parent)"), ("200115", "Veintiseis de Octubre (child)"), ("200104", "Castilla"),
                 ("200105", "Catacaos"), ("200601", "Sullana")]:
    all_rows = c[c.ubigeo == u].groupby("ano").size().rename("all_rows")
    d = lc[lc.ubigeo == u].groupby("ano").agg(coded_rows=("rownum", "size"), never_named=("never_named", "sum"))
    d = d.join(all_rows, how="right").fillna(0).astype(int)
    d["pct_of_coded"] = (100 * d.never_named / d.coded_rows.where(d.coded_rows > 0)).round()
    print(f"\n{u} {label}:")
    print(d.loc[2008:].T.to_string())
    panel.append(d.assign(ubigeo=u))
pd.concat(panel).reset_index().to_csv(OUT / "piura_never_named_localities_by_year.csv", index=False)
child_names = set(c[(c.ubigeo == "200115") & ~c.localidad.isin(["NULL", ""])].localidad)
par = c[(c.ubigeo == "200101") & (c.ano.between(2007, 2025))]
print(f"\n200115 has {len(child_names)} named localities; rows under 200101 in 2007-2025 carrying one of those names:",
      par[par.localidad.isin(child_names)].groupby("ano").size().to_dict())
print("never-named codes still used under 200101 in 2021-2022, first year each code appears:",
      lc[(lc.ubigeo == "200101") & lc.never_named & lc.ano.between(2021, 2022)].localcod.map(
          lc[lc.never_named].groupby("localcod").ano.min()).value_counts().sort_index().to_dict())
print("never-named rows under 200101 from 2018 on, outside 2021-2022:", lc[(lc.ubigeo == "200101") & lc.never_named & (lc.ano >= 2018) & ~lc.ano.between(2021, 2022)][["ano", "semana", "localcod"]].values.tolist())
alnum = c[c.localcod.str.len().eq(10) & ~c.localcod.str.fullmatch(r"\d{10}")]
print(f"10-character localcod with letters (skipped by the never-named test): {len(alnum)} rows,",
      alnum.ubigeo.str[:2].value_counts().head(3).to_dict(), "most common", alnum.localcod.value_counts().head(3).to_dict())
child_suffix = set(lc[(lc.ubigeo == "200115") & ~lc.never_named].localcod.str[6:])
nn_piura = set(lc[(lc.ubigeo == "200101") & lc.never_named].localcod)
print(f"never-named 200101 codes whose 4-digit suffix matches a named 200115 code: "
      f"{sum(x[6:] in child_suffix for x in nn_piura)} of {len(nn_piura)}")
print("200115 locality names under 200101 in 2000-2006 (free-text years):",
      c[(c.ubigeo == "200101") & (c.ano < 2007) & c.localidad.isin(child_names)].groupby("ano").size().to_dict())
print("never-named rows under 200101 from 2023:", lc[(lc.ubigeo == "200101") & lc.never_named & (lc.ano >= 2023)][["ano", "semana", "localcod"]].values.tolist())
print("Piura 200101 rows with no 10-digit localcod, by year:",
      c[(c.ubigeo == "200101") & ~c.localcod.str.fullmatch(r"\d{10}")].groupby("ano").size().loc[2014:].to_dict())

# 2016 drop decomposition
p = lc[lc.ubigeo == "200101"]
def part(y):
    allp = int((c[(c.ubigeo == "200101") & (c.ano == y)]).shape[0])
    nn = int(p[(p.ano == y)].never_named.sum())
    return allp, nn, allp - nn
for y in [2015, 2016]:
    print(y, "200101 all / never-named / rest:", part(y), "| 200115:", int(((c.ubigeo == "200115") & (c.ano == y)).sum()),
          "| 200104 Castilla:", int(((c.ubigeo == "200104") & (c.ano == y)).sum()))
