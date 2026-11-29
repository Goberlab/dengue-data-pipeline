# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow>=17", "openpyxl>=3.1"]
# ///
"""PROTOTYPE (ticket #11). What does `ubigeo` mean in the national case file,
and which codes are valid in which years?

Reads the parquet written by load.py plus creations_2000_2026.csv (the 72
district creations from the district-geography research, #7). Prints every
table behind docs/prototypes/ubigeo-validity.md and writes CSVs under
data/prototypes/ubigeo-validity/.
"""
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
DATA = Path(os.environ.get("DENGUE_DATA", "/Users/rodrigocastillo/.t3/projects/dengue-data-pipeline/data"))
RAW = DATA / "raw"
OUT = DATA / "prototypes/ubigeo-validity"

c = pd.read_parquet(OUT / "cases.parquet")
s = pd.read_parquet(OUT / "sisconcode.parquet")
cr = pd.read_csv(HERE / "creations_2000_2026.csv", dtype=str)
PILOT = {"14", "20", "24"}


def norm(x) -> str:
    x = str(x).upper().replace("�", "N")  # case file has U+FFFD where Ñ was
    x = "".join(ch for ch in unicodedata.normalize("NFD", x) if unicodedata.category(ch) != "Mn")
    return " ".join(re.sub(r"[^A-Z ]", " ", x).split())


def h(title: str) -> None:
    print(f"\n{'=' * 8} {title} {'=' * 8}")


# --------------------------------------------------------------------------
h("1. Dictionary wording")
pkg = json.loads((RAW / "datosabiertos-dengue/package_show.json").read_text())
pkg = pkg.get("result", pkg)
pkg = pkg[0] if isinstance(pkg, list) else pkg
rows = re.findall(r"<tr>(.*?)</tr>", pkg["notes"], flags=re.S)
for tr in rows:
    cells = [re.sub(r"<[^>]+>|&nbsp;", " ", td) for td in re.findall(r"<td>(.*?)</td>", tr, flags=re.S)]
    cells = [" ".join(x.split()) for x in cells]
    if cells and cells[0] in {"distrito", "semana", "diresa", "ubigeo", "localcod"}:
        print(" | ".join(cells))

# --------------------------------------------------------------------------
h("2. Code format and names")
print("rows", len(c), "| distinct ubigeo", c.ubigeo.nunique(),
      "| all 6 digits:", c.ubigeo.str.fullmatch(r"\d{6}").all())
combos = c.groupby("ubigeo")[["departamento", "provincia", "distrito"]].nunique()
print("codes whose dep/prov/dist names vary across rows:", int((combos > 1).any(axis=1).sum()))
v9 = s[s.version == 9].set_index("ubigeo")
names = c.drop_duplicates("ubigeo").set_index("ubigeo")[["departamento", "provincia", "distrito"]]
diff = names[names.distrito.map(norm) != v9.reindex(names.index).distrito.map(norm)]
print("district names differing from SISCONCODE 2026 after accent/Ñ folding:")
print(pd.concat([diff.distrito, v9.reindex(diff.index).distrito.rename("sisconcode_2026")], axis=1))

# --------------------------------------------------------------------------
h("3. Codes against INEI code lists")
ever = s.groupby("ubigeo").version.apply(lambda v: ",".join(map(str, sorted(v))))
codes = (c.groupby("ubigeo")
         .agg(rows=("rownum", "size"), first_year=("ano", "min"), last_year=("ano", "max"),
              years_with_rows=("ano", "nunique"))
         .reset_index())
codes = codes.merge(names.reset_index(), on="ubigeo")
codes["sisconcode_versions"] = codes.ubigeo.map(ever)
print("codes in no SISCONCODE version:", int(codes.sisconcode_versions.isna().sum()))
print("codes absent from SISCONCODE 2026 (v9):", int((~codes.ubigeo.isin(v9.index)).sum()))
retired = {"120699": "Mazamari - Pangoa (INEI statistical merge 2010-2014)",
           "160109": "Putumayo before 2014 (now 160801)",
           "160114": "Teniente Manuel Clavero before 2014 (now 160803)"}
for k, v in retired.items():
    print(f"retired code {k} ({v}): {int((c.ubigeo == k).sum())} rows")

# Codes that only exist after a recoding but carry rows dated before it.
recoded = pd.DataFrame([
    ("160801", "Putumayo", "2014-05-06", "160109"),
    ("160803", "Teniente Manuel Clavero", "2014-05-06", "160114"),
    ("160701", "Barranca", "2005-08-02", "1602xx"),
    ("160702", "Cahuapanas", "2005-08-02", "1602xx"),
    ("160703", "Manseriche", "2005-08-02", "1602xx"),
    ("160704", "Morona", "2005-08-02", "1602xx"),
    ("160705", "Pastaza", "2005-08-02", "1602xx"),
    ("120604", "Mazamari", "2010-2014 merged as 120699", "120699"),
    ("120606", "Pangoa", "2010-2014 merged as 120699", "120699"),
], columns=["ubigeo", "distrito", "recoded", "code_at_the_time"])
yr = c.groupby(["ubigeo", "ano"]).size().unstack(fill_value=0)
def rows_before(code, year):
    return int(yr.loc[code, [y for y in yr.columns if y < year]].sum()) if code in yr.index else 0
recoded["rows_total"] = recoded.ubigeo.map(lambda u: int(yr.loc[u].sum()) if u in yr.index else 0)
recoded["rows_under_old_code_period"] = [
    rows_before(u, int(r[:4]) + (1 if u.startswith("1607") else 0)) if not r.startswith("2010")
    else int(yr.loc[u, [y for y in yr.columns if 2010 <= y <= 2013]].sum())
    for u, r in zip(recoded.ubigeo, recoded.recoded)]
print("\nCodes used for years before they existed in INEI's list (file is recoded to current codes):")
print(recoded.to_string(index=False))

# --------------------------------------------------------------------------
h("4. District first created vs first reports")
v9n = s[s.version == 9].assign(dn=lambda d: d.departamento.map(norm), pn=lambda d: d.provincia.map(norm),
                               tn=lambda d: d.distrito.map(norm))
OVERRIDE = {  # parent names the generic resolver cannot place
    ("050116", "Huamanga districts"): None,
    ("160803", "Putumayo"): "160801",
    ("160802", "Putumayo"): "160801",
    ("160804", "Putumayo"): "160801",
}
def resolve(child, pname, dept):
    if (child, pname) in OVERRIDE:
        return OVERRIDE[(child, pname)]
    hit = v9n[v9n.tn == norm(pname)]
    if len(hit) > 1:
        same = hit[hit.dn == norm(dept)]
        hit = same if len(same) else hit
    if len(hit) > 1:
        same = hit[hit.ubigeo.str[:4] == child[:4]]
        hit = same if len(same) else hit
    return hit.ubigeo.iloc[0] if len(hit) == 1 else None

cr["parents"] = [",".join(p for p in (resolve(r.ubigeo, n, r.departamento) for n in r.parent_names.split(";")) if p)
                 for r in cr.itertuples()]
cr["created_year"] = cr.published.str[:4].astype(int)
first = c.groupby("ubigeo").agg(first_year=("ano", "min"), rows=("rownum", "size"))
fw = c.sort_values(["ano", "semana"]).drop_duplicates("ubigeo").set_index("ubigeo")
cr["first_report"] = cr.ubigeo.map(first.first_year)
cr["first_report_week"] = cr.ubigeo.map(fw.semana)
cr["rows"] = cr.ubigeo.map(first.rows).fillna(0).astype(int)
cr["rows_before_creation_year"] = [rows_before(u, y) if u in yr.index else 0 for u, y in zip(cr.ubigeo, cr.created_year)]
cr["lag_years"] = cr.first_report - cr.created_year
cr["first_sisconcode"] = cr.ubigeo.map(s.groupby("ubigeo").version_year.min())
cr["parents_rows_after_creation"] = [
    int(sum(yr.loc[p, [y for y in yr.columns if y >= cy]].sum() for p in ps.split(",") if p in yr.index)) if ps else 0
    for ps, cy in zip(cr.parents, cr.created_year)]
cols = ["ubigeo", "distrito", "departamento", "published", "first_sisconcode", "first_report", "first_report_week",
        "lag_years", "rows", "rows_before_creation_year", "parents", "parents_rows_after_creation"]
print(cr[cols].to_string(index=False))
reporting = cr[cr.rows > 0]
print(f"\n{len(cr)} districts created 2000-2026; {len(reporting)} ever report a case.")
print("lag (first report year - creation year) among those:", reporting.lag_years.describe().round(1).to_dict())
silent = cr[(cr.rows == 0) & (cr.parents_rows_after_creation > 0)]
print("created districts with no rows whose parent(s) report after creation:", len(silent))
print(silent[["ubigeo", "distrito", "published", "parents", "parents_rows_after_creation"]].to_string(index=False))
cr[cols + ["law", "parent_names"]].to_csv(OUT / "created_vs_first_report.csv", index=False)

# --------------------------------------------------------------------------
h("5. Parent and child rows around each split (children that report)")
pop = pd.read_excel(RAW / "inei-poblacion-2018-2026/pob_2018_2026.xlsx", header=None, dtype=str, skiprows=6)
pop = pop[pop[0].str.fullmatch(r"\d{6}", na=False) & ~pop[0].str.endswith("00")].set_index(0)
pop2018 = pd.to_numeric(pop[2], errors="coerce")
split_rows = []
for r in reporting.itertuples():
    if not r.parents:
        continue
    fam = [r.ubigeo] + [p for p in r.parents.split(",")]
    years = list(range(max(2000, r.created_year - 2), 2026))
    sub = yr.reindex(fam).fillna(0).astype(int).reindex(columns=years, fill_value=0)
    child = sub.loc[r.ubigeo]
    fam_total = sub.sum()
    pop_share = pop2018.get(r.ubigeo, float("nan")) / sum(pop2018.get(u, 0) for u in fam)
    after = [y for y in years if y >= r.first_report]
    gap = [y for y in years if r.created_year <= y < r.first_report]
    share_after = child[after].sum() / max(fam_total[after].sum(), 1)
    print(f"\n{r.ubigeo} {r.distrito}: created {r.published}, first report {int(r.first_report)}; "
          f"parents {r.parents}; child share of family rows from first report on = {share_after:.0%} "
          f"(population share 2018 = {pop_share:.0%}); parent rows in the {len(gap)} gap years = "
          f"{int(fam_total[gap].sum())}")
    if r.rows >= 100:
        out = sub.astype(float)
        out.loc["child_share"] = (child / fam_total.where(fam_total > 0)).round(2)
        print(out.to_string(float_format=lambda v: f"{v:g}"))
    for y in years:
        split_rows.append(dict(child=r.ubigeo, child_name=r.distrito, year=y, child_rows=int(child[y]),
                               family_rows=int(fam_total[y]), child_pop_share_2018=round(pop_share, 3)))
pd.DataFrame(split_rows).to_csv(OUT / "split_families_by_year.csv", index=False)

# --------------------------------------------------------------------------
h("6. Pilot regions")
for code, label in [("200101", "Piura"), ("200115", "Veintiseis de Octubre"), ("200104", "Castilla"),
                    ("240201", "Zorritos"), ("240202", "Casitas"), ("240203", "Canoas de Punta Sal")]:
    print(f"{code} {label:22s} first {int(first.first_year.get(code, 0)) or '-'}")
piura = yr.reindex(["200101", "200115", "200104"]).fillna(0).astype(float).loc[:, 2008:]
piura.loc["200101+200115"] = piura.loc["200101"] + piura.loc["200115"]
piura.loc["share_200115"] = (piura.loc["200115"] / piura.loc["200101+200115"]).round(2)
print("\nPiura district, Veintiseis de Octubre and Castilla (neighbour, no split), rows per year:")
print(piura.to_string())
tum = yr.reindex(["240201", "240202", "240203"]).fillna(0).astype(int)
print("\nZorritos, Casitas, Canoas de Punta Sal rows per year:")
print(tum.to_string())
# Week the child code switches on in 2016, against the parent's weekly rows
w16 = (c[(c.ano == 2016) & c.ubigeo.isin(["200101", "200115"])]
       .groupby(["semana", "ubigeo"]).size().unstack(fill_value=0))
print("\nPiura 2016 rows by onset week (parent 200101, child 200115):")
print(w16.T.to_string())
pilot_dist = s[(s.version == 9) & s.ubigeo.str[:2].isin(PILOT)]
pc = pilot_dist.assign(rows=pilot_dist.ubigeo.map(first.rows).fillna(0).astype(int))
print("\npilot districts in SISCONCODE 2026:", len(pc), "| with >=1 row 2000-2025:", int((pc.rows > 0).sum()))
print(pc.groupby(pc.ubigeo.str[:2]).apply(lambda d: f"{(d.rows > 0).sum()}/{len(d)}", include_groups=False))
print("pilot districts with no rows:", ", ".join(f"{u} {n}" for u, n in pc[pc.rows == 0][["ubigeo", "distrito"]].values))

# --------------------------------------------------------------------------
h("7. Coverage")
dep = v9.reset_index().assign(dep=lambda d: d.ubigeo.str[:2]).groupby("dep").agg(
    name=("departamento", "first"), districts=("ubigeo", "size"))
dep["districts_with_rows"] = codes.groupby(codes.ubigeo.str[:2]).size()
dep["rows"] = c.groupby(c.ubigeo.str[:2]).size()
dep = dep.fillna(0).astype({"districts_with_rows": int, "rows": int})
print(dep.to_string())
per_year = c.groupby("ano").ubigeo.nunique()
print("\ndistricts with >=1 row, by year:")
print(per_year.to_frame("districts").T.to_string())
codes.to_csv(OUT / "codes_in_case_file.csv", index=False)

# --------------------------------------------------------------------------
h("8. Notifying DIRESA vs department of infection")
c["dep_inf"] = c.ubigeo.str[:2]
dmap = c.groupby("diresa").dep_inf.agg(lambda x: x.value_counts().index[0])
c["dep_notif"] = c.diresa.map(dmap)
cross = c[c.dep_notif != c.dep_inf]
print("DIRESA -> modal department of infection:", dmap.to_dict())
print(f"rows whose ubigeo department differs from the notifying DIRESA's department: {len(cross)} "
      f"of {len(c):,} ({len(cross) / len(c):.4%})")
print(cross.groupby(["ano", "diresa"]).size().rename("rows").to_string())
print("\nrows notified from departments with almost no local transmission (diresa codes 04, 18, 21, 33):")
print(c[c.diresa.isin(["04", "18", "21", "33"])].groupby(["diresa", "departamento", "ano"]).size().to_string())
within = c[c.ubigeo.str[:2] == "20"].groupby(["provincia", "diresa"]).size().unstack(fill_value=0)
print("\nPiura provinces by notifying DIRESA code (shows DIRESA is a real notifier, not derived from ubigeo):")
print(within.to_string())

# --------------------------------------------------------------------------
h("9. Orphan locality codes: a trace of codes the export no longer knows")
# localcod is the 6-digit ubigeo plus a 4-digit locality number (blank before
# 2007). localidad is joined from a locality catalogue at export time, so a
# localcod that never resolves to a name in any row is one the catalogue has
# dropped. After a split the catalogue renumbers the moved localities under the
# child code, so old parent codes turn into orphans.
lc = c[c.localcod.str.fullmatch(r"\d{10}")].copy()
named = (~lc.localidad.isin(["NULL", ""])).groupby(lc.localcod).any()
orphans = set(named[~named].index)
lc["orphan"] = lc.localcod.isin(orphans)
lc["prefix_mismatch"] = lc.localcod.str[:6] != lc.ubigeo
print(f"localcod filled in {len(lc) / len(c):.0%} of rows (none before 2007); {len(orphans)} orphan codes "
      f"carry {int(lc.orphan.sum()):,} rows ({lc.orphan.mean():.1%})")
top = (lc[lc.orphan].groupby(["ubigeo", "distrito"])
       .agg(orphan_rows=("rownum", "size"), first=("ano", "min"), last=("ano", "max"),
            codes=("localcod", "nunique"), old_prefix_rows=("prefix_mismatch", "sum")))
print(top.sort_values("orphan_rows", ascending=False).head(15).to_string())
panel = []
for u, label in [("200101", "Piura (parent, split 2013)"), ("200115", "Veintiseis de Octubre (child)"),
                 ("200104", "Castilla (control)"), ("200601", "Sullana (control)")]:
    d = lc[lc.ubigeo == u].groupby("ano").agg(rows=("rownum", "size"), orphan=("orphan", "sum"))
    d["orphan_pct"] = (100 * d.orphan / d.rows).round()
    print(f"\n{u} {label}, rows with a 10-digit localcod:")
    print(d.loc[2008:].T.to_string())
    panel.append(d.assign(ubigeo=u))
pd.concat(panel).reset_index().to_csv(OUT / "piura_orphan_localities_by_year.csv", index=False)

# --------------------------------------------------------------------------
h("10. Late first appearances: new districts or spread?")
late = codes[codes.first_year >= 2014]
new = late.ubigeo.isin(cr[cr.created_year >= 2000].ubigeo)
print(f"{len(late)} of {len(codes)} codes first appear in 2014 or later; {int(new.sum())} are districts created "
      f"since 2000, {int((~new).sum())} existed before 2000 and simply had no case earlier")
