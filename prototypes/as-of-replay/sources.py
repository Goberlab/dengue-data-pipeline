"""Read the #9, #11 and #24 caches and pinned primary publications."""
import hashlib
import json
import os
import re
import subprocess
import unicodedata
from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pyarrow.parquet as pq
from netCDF4 import Dataset, num2date
from python_calamine import CalamineWorkbook

from store import AOE, PILOT, Slice, WEEK, cutoff, dated, epi, first_sunday, week

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("DENGUE_DATA", ROOT / "data"))
OUT = ROOT / "data/prototypes/as-of-replay"
ARCHIVE = OUT / "archive"
CLOSED = ("2024-07-17", "2024-12-11", "2025-12-16", "2026-10-21", "2026-10-22")
LIVE = {
    "20261123T161922Z": ("2026-11", "2026-11-23T16:36:21Z"),
    "20261201T115521Z": ("2026-12", "2026-12-01T12:18:42Z"),
    "20261204T113444Z": ("2026-12", "2026-12-04T11:55:30Z"),
}
DEPS = ("LAMBAYEQUE", "PIURA", "TUMBES")
SPLITS = {
    "240203": ("2006-04-11", ("240201", "240202")),
    "200115": ("2013-02-03", ("200101",)),
}
B18 = "https://proyectos.inei.gob.pe/web/biblioineipub/bancopub/est/lib0842/cuadros/"
SUNAT = "https://www.sunat.gob.pe/legislacion/superin/2000/"


def fetch():
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    for stamp, (month, _) in LIVE.items():
        patterns = ["meta.json", *(d.lower() + "_" + c + ".xlsx" for d in DEPS
                                    for c in ("confirmado", "probable"))]
        missing = [f"observatorio_{stamp}_{p}" for p in patterns
                   if not (ARCHIVE / f"observatorio_{stamp}_{p}").exists()]
        if missing:
            args = [arg for filename in missing for arg in ("-p", filename)]
            subprocess.run(["gh", "release", "download", f"observatorio-{month}", "-R",
                            "Goberlab/dengue-data-archive", "-D", str(ARCHIVE), *args], check=True)
    urls = [B18 + f"c{dep}00{i}.xls" for dep in PILOT for i in range(1, 6)]
    for url in urls + [SUNAT + f"048_{i}.htm" for i in (13, 16)]:
        path = ARCHIVE / url.rsplit("/", 1)[1]
        if not path.exists():
            tmp = path.with_suffix(".part")
            subprocess.run(["curl", "-fsSL", "--retry", "2", "-o", tmp, url], check=True)
            tmp.replace(path)


def sheet(path, name=None):
    book = CalamineWorkbook.from_path(str(path))
    tab = book.get_sheet_by_name(name) if name else book.get_sheet_by_index(0)
    return tab.to_python()


def geography(store):
    path = DATA / "prototypes/ubigeo-validity/sisconcode.parquet"
    names = {r["ubigeo"]: r for r in pq.read_table(path).to_pylist()
             if r["version"] == 9 and r["ubigeo"].startswith(PILOT)}
    original = set()
    for path in sorted(ARCHIVE.glob("048_*.htm")):
        original.update(re.findall(r">((?:14|20|24)\d{4})<", path.read_text("cp1252")))
    if original | SPLITS.keys() != names.keys() or len(original) != 114:
        raise ValueError(f"SUNAT to SISCONCODE difference: {original ^ (names.keys() - SPLITS.keys())}")
    # The annex certifies this membership as of 1 April. Historical issue weeks
    # before the annex are outside this pilot's verified geography.
    base = "2000-04-01"
    rows = {(u, 0): (u[:4], "2000-01-01", "") for u in original}
    for day in (base, *[v[0] for v in SPLITS.values()]):
        if day != base:
            for child, (publication, parents) in SPLITS.items():
                if publication == day:
                    effective = date.fromisoformat(day) + timedelta(days=1)
                    rows[child, 0] = (child[:4], week(*epi(effective)).isoformat(), ",".join(parents))
        store.add(Slice("lineage", "pilot_laws", 0, 0, day, dated(day), "observed_publication_date",
                        "lineage", observed=day, publisher_zone="America/Lima"), rows)
    for day, name in (("2004-12-31", "Directiva 064"), ("2010-08-31", "DS 037"),
                      ("2016-12-31", "NTS 125"), ("2025-07-16", "NTS 230")):
        # #9 gives only the year or month for the first three case definitions.
        provenance = "observed_publication_date" if name == "NTS 230" else "imputed_conservative_bound"
        store.add(Slice("regime", "minsa_norm", 0, 0, name, dated(day), provenance,
                        "rule", observed=day, publisher_zone="America/Lima"), {("pilot", 0): (name,)})
    return names


def closed_rows(path):
    klass = "tipo_dx" in pq.ParquetFile(path).schema.names
    counts = ("count(*) filter(where tipo_dx='C'), count(*) filter(where tipo_dx='P')"
              if klass else "NULL, NULL")
    return duckdb.sql(f"""
        select ano::int y, lpad(ubigeo,6,'0') district,
               case when ano='2009' and semana::int=53 then 1 else semana::int end w,
               count(*), {counts}, count(*) filter(where ano='2009' and semana::int=53)
        from read_parquet(?) where left(lpad(ubigeo,6,'0'),2) in ('14','20','24') or ubigeo='999999'
        group by all order by y, district, w
    """, params=[str(path)]).fetchall(), klass


def grid(item, raw, names, first_cases, last):
    result = {}
    for w in range(1, last + 1):
        onset = week(item.year, w)
        pending = set()
        flagged = set()
        for child, (pub, parents) in SPLITS.items():
            if onset < week(*epi(date.fromisoformat(pub) + timedelta(days=1))):
                continue
            if first_cases.get(child, date.max) <= onset:
                continue
            affected = [u for u in parents if (raw.get((u, w)) or (0,))[0] > 0]
            if affected:
                pending.add(child)
                flagged.update(affected)
        for u in names:
            values = raw.get((u, w))
            if u in SPLITS and item.available_at < dated(SPLITS[u][0]) and not values:
                continue
            if item.stage == "live" and values is None:
                continue
            valid = u not in SPLITS or onset >= week(*epi(date.fromisoformat(SPLITS[u][0]) + timedelta(days=1)))
            status = "recorded" if valid else "not_created"
            if u in pending:
                status = "split_pending"
            if values and values[0]:
                status = "recorded" if valid else "filed_before_creation"
            elif status != "recorded":
                values = (None, None, None, 0)
            elif values is None:
                split_zero = 0 if item.has_class else None
                values = (0, split_zero, split_zero, 0)
            result[u, w] = (*values, status, u in flagged)
    return result


def ingest_cases(store, names):
    previous_totals = {}
    first_cases = {}
    for release in CLOSED:
        raw, klass = closed_rows(DATA / f"prototypes/case-file-regimes/release_{release}.parquet")
        by_year = defaultdict(dict)
        sentinel = defaultdict(dict)
        first_cases = {}
        for y, u, w, n, c, p, remapped in raw:
            onset = week(y, w)
            if klass and n != c + p:
                raise ValueError((release, y, u, w))
            if u in SPLITS:
                first_cases[u] = min(onset, first_cases.get(u, date.max))
            if u != "999999" and u not in names:
                raise ValueError(u)
            (sentinel if u == "999999" else by_year)[y][u, w] = (n, c, p, remapped)
        for y, rows in sorted(by_year.items()):
            # #14's pre-go-live pilot review. Preserve the last class baseline
            # across classless releases and fail closed if a department disappears.
            for dep in PILOT:
                dep_rows = [v for (u, _), v in rows.items() if u.startswith(dep)]
                for idx in ((0, 1) if klass else (0,)):
                    total = sum(v[idx] for v in dep_rows)
                    prev = previous_totals.get((y, dep, idx), total)
                    if ((prev > 25 and total == 0) or
                        (idx == 0 and prev - total > max(25, prev * 0.01))):
                        raise ValueError(("department-year needs review", release, dep, y, idx))
                    previous_totals[y, dep, idx] = total
            historical = release == CLOSED[0]
            at = cutoff(week(y + 1, 52)) if historical else dated(release)
            prov = "imputed_historical_proxy" if historical else "observed_publication_date"
            meta = Slice("cases", "datosabiertos", y, 0, release, at, prov, "closed",
                         has_class=klass, observed=release, geography="14,20,24",
                         source_years=f"2000-{max(by_year)}", publisher_zone="America/Lima")
            store.add(meta, rows)
            summary = {}
            for dep in PILOT:
                values = [v for (u, _), v in rows.items() if u.startswith(dep)]
                summary[dep, 0] = tuple(sum(v[i] for v in values) if klass or i not in (1, 2)
                                        else None for i in range(4))
            store.add(replace(meta, family="closure_state"), summary)
            store.add(replace(meta, family="unlocated_cases", scope="national_sentinel",
                              geography="999999"), sentinel[y])
            end = (first_sunday(y+1) - first_sunday(y)) // WEEK
            store.add(replace(meta, family="case_grid"), grid(meta, rows, names, first_cases, end))
    previous_capture = None
    for stamp, (_, completion) in LIVE.items():
        meta = json.loads((ARCHIVE / f"observatorio_{stamp}_meta.json").read_text())
        cut = meta["summary"]["semana_corte"]
        start_year, cut_year = meta["summary"]["slider_years"]
        at = datetime.fromisoformat(completion)
        open_years = [y for y in range(start_year, cut_year + 1)
                      if store.resolve("cases", y, at, "datosabiertos", measures="total_and_class")[0] is None]
        cut_date = week(cut_year, cut)
        files = [f for f in meta["files"] if f["department"] in DEPS]
        if len(files) != 6 or meta["summary"]["exports"] < 50:
            raise ValueError("Incomplete capture")
        classes = defaultdict(dict)
        for f in files:
            path = ARCHIVE / f["asset"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != f["sha256"]:
                raise ValueError(f["asset"])
            if f["last_week_with_tipo"] != f"{cut_year}-SE{cut}":
                raise ValueError("Cut metadata disagree")
            header, *records = sheet(path, "Distrito")
            cols = [header.index(n) for n in ("UBIGEO", "Ano", "Semana", "Casos")]
            values = classes[f["case_class"]]
            for row in records:
                u, y, w, n = (row[i] for i in cols)
                y, w = int(y), int(w)
                if y not in open_years:
                    continue
                if (y, w) > (cut_year, cut):
                    if n not in ("", 0):
                        raise ValueError("Positive post-cut padding")
                    continue
                week(y, w)
                key = (y, u, w)
                if key in values or n == "":
                    raise ValueError(("duplicate or nonnumeric pilot cell", key))
                values[key] = int(n)
        c, p = classes["CONFIRMADO"], classes["PROBABLE"]
        if c.keys() != p.keys():
            raise ValueError("Class workbooks cover different pilot cells")
        heartbeat = previous_capture == (cut_date, classes)
        previous_capture = cut_date, classes
        first_known = {}
        for y in range(2000, cut_year + 1):
            closed, _ = store.resolve("cases", y, at, "datosabiertos")
            if closed:
                for u, w in store.state(closed):
                    if u in SPLITS:
                        first_known[u] = min(week(y, w), first_known.get(u, date.max))
        for year in open_years:
            rows = {(u, w): (n + p[y, u, w], n, p[y, u, w], 0)
                    for (y, u, w), n in c.items() if y == year}
            last = cut if year == cut_year else (first_sunday(year+1) - first_sunday(year)) // WEEK
            if len(rows) != len(names) * last or {u for u, _ in rows} != names.keys():
                raise ValueError("Pilot matrix coverage differs from the archived roster")
            item = Slice("cases", "observatorio", year, 0, stamp, at,
                         "observed_capture_utc", "live", has_class=True, cut=cut_date,
                         observed=completion, geography="14,20,24", source_years=f"{start_year}-{cut_year}")
            if heartbeat:
                store.register(replace(item, ingest_status="heartbeat"), {}, None)
                continue
            for (u, w), values in rows.items():
                if u in SPLITS and values[0] > 0:
                    first_known[u] = min(week(year, w), first_known.get(u, date.max))
            store.add(item, rows)
            store.add(replace(item, family="case_grid"), grid(item, rows, names, first_known, last))
            store.add(replace(item, family="unlocated_cases", scope="national_sentinel", geography=""), {})



def clean_name(name):
    value = unicodedata.normalize("NFKD", name.upper()).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9 ]", "", value).strip()


def populations(store, names):
    def add(release, day, series, rows, prov="observed_publication_date"):
        for y, values in sorted(rows.items()):
            store.add(Slice("population", series, y, 0, release, dated(day), prov, series,
                            observed=day, geography="14,20,24", publisher_zone="America/Lima"), values)

    rows = defaultdict(dict)
    for path in sorted(ARCHIVE.glob("c*.xls")):
        table = sheet(path)
        for i, year in enumerate(next(row for row in table if row[0] == "UBIGEO")):
            if isinstance(year, (float, int)) and 2000 <= year <= 2015:
                for r in table[4:]:
                    if r[0] in names and isinstance(r[i], (int, float)):
                        rows[int(year)][r[0], 0] = (round(r[i]),)
    if set(rows) != set(range(2000, 2016)) or any(len(v) < 114 for v in rows.values()):
        raise ValueError("Boletín 18 coverage")
    add("boletin18", "2009-12-31", "projection", rows, "imputed_conservative_bound")
    text = subprocess.check_output(["pdftotext", "-layout", DATA / "raw/inei-boletin26/boletin26.pdf",
                                    "-"], text=True)
    rows = defaultdict(dict)
    for line in text.splitlines():
        cells = re.split(r"\s{2,}", line.strip())
        if len(cells) == 5 and cells[0] in names:
            for y, n in enumerate(cells[2:], 2018):
                rows[y][cells[0], 0] = (int(n.replace(" ", "")),)
    if len(rows[2020]) != 116:
        raise ValueError(f"Boletín 26 parsed {len(rows[2020])} districts")
    add("boletin26", "2020-01-15", "projection", rows)
    for release, day, path, last in (
        ("boletin27", "2022-04-15", "inei-boletin27/boletin27_anexo1.xlsx", 2022),
        ("inei2018-2026", "2025-12-31", "inei-poblacion-2018-2026/pob_2018_2026.xlsx", 2026),
    ):
        rows = defaultdict(dict)
        for u, _, *values in sheet(DATA / "raw" / path):
            if u in names:
                for y, n in zip(range(2018, last + 1), values, strict=True):
                    rows[y][u, 0] = (round(n),)
        if any(len(rows[y]) != 116 for y in range(2018, last + 1)):
            raise ValueError(release)
        add(release, day, "projection", rows)
    lookup = {tuple(clean_name(r[c]) for c in ("departamento", "provincia", "distrito")): u
              for u, r in names.items()}
    dep = province = ""
    census = {}
    for label, n, *_ in sheet(DATA / "raw/inei-censo2025-verify/tab_nac_demo.xlsx", "CUADRO N° 1"):
        label = clean_name(str(label))
        if not isinstance(n, (int, float)):
            continue
        if label.startswith("PROVINCIA "):
            province = label.removeprefix("PROVINCIA ")
        elif label.startswith("DISTRITO "):
            if dep in DEPS:
                u = lookup[dep, province, label.removeprefix("DISTRITO ")]
                census[u, 0] = (int(n),)
        else:
            dep = label
    if len(census) != 116:
        raise ValueError("Censo 2025 coverage")
    # The #7 cache was captured 2026-11-22 (Lima). No public release time for this recut.
    add("censo2025-1893", "2026-11-22", "census_observation", {2025: census},
        "imputed_conservative_bound")


def chirps_daily(folder):
    weights = pq.read_table(folder / "weights/weights_chirps_v3.parquet").to_pandas()
    daily = defaultdict(dict)
    for path in sorted((folder / "chirps_v3_peru").glob("*_sat_*.nc")):
        stage = "prelim" if "_prelim_" in path.name else "final"
        with Dataset(path) as ds:
            lat = {round(float(v), 4): i for i, v in enumerate(ds["latitude"][:])}
            lon = {round(float(v), 4): i for i, v in enumerate(ds["longitude"][:])}
            times = num2date(ds["time"][:], ds["time"].units)
            days = [date(t.year, t.month, t.day) for t in times]
            arr = np.ma.filled(ds["precip"][:].astype(float), np.nan)
            arr[arr < 0] = np.nan
            for u, g in weights.groupby("ubigeo"):
                pixels = arr[:, [lat[round(v, 4)] for v in g.lat], [lon[round(v, 4)] for v in g.lon]]
                w = g.w_pop.to_numpy()
                denom = np.isfinite(pixels) @ w
                totals = np.nansum(pixels * w, axis=1)
                for d, n, den in zip(days, totals, denom, strict=True):
                    if den:
                        daily[d, stage][u] = n / den
    return daily


def climate(store):
    folder = DATA / "prototypes/climate-district-week"
    era = pq.read_table(folder / "era5land_tp_pilot_weekly_2023_2025.parquet").to_pandas()
    for (y, w), g in era[era.n_days == 7].groupby(["epi_year", "epi_week"]):
        # Only the final historical extract is archived. Its documented cache
        # date is a reproducible upper bound. Do not pretend to have ERA5T.
        item = Slice("climate", "era5_land", int(y), int(w), "era5-pilot-20261125",
                     dated("2026-11-25"), "imputed_conservative_bound", "final",
                     observed="2026-11-25", geography="14,20,24", publisher_zone="America/Lima")
        store.add(item, {(r.ubigeo, int(w)): (r.e5_lima_pop,) for r in g.itertuples()})
    # A recent file modification can postdate the normal pentad/month cadence.
    # The cached CHC directory gives the date for each exact 2026 input file.
    published = {}
    for stage in ("prelim", "final"):
        listing = DATA / f"raw/chirps-chc-probe/v3_{stage}_sat_2026.html"
        pattern = r'href="chirps-v3.0.\w+\.(\d{4}\.\d{2}\.\d{2})\.tif".*?class="date">(\d{4}-\w{3}-\d{2})'
        for period, modified in re.findall(pattern, listing.read_text()):
            published[date.fromisoformat(period.replace(".", "-")), stage] = datetime.strptime(
                modified, "%Y-%b-%d").date()
    daily = chirps_daily(folder)
    for y, w in sorted({epi(d) for d, _ in daily}):
        revisions = defaultdict(list)
        for offset in range(7):
            d = week(y, w) + timedelta(days=offset)
            for stage in ("prelim", "final"):
                if (d, stage) not in daily:
                    continue
                # Older extracts have no file-specific publication record here.
                # Some carry a date_created years after their observation dates.
                pub = published[d, stage] if d.year == 2026 else date(2026, 11, 25)
                at = dated(pub.isoformat(), AOE)
                revisions[at].append((d, stage, daily[d, stage]))
        known = {}
        for at, updates in sorted(revisions.items()):
            for d, stage, values in updates:
                known[d] = stage, values
            if len(known) < 7:
                continue
            stage = "final/sat" if all(v[0] == "final" for v in known.values()) else "prelim/sat"
            districts = set.intersection(*(set(v) for _, v in known.values()))
            rows = {(u, w): (float(sum(v[u] for _, v in known.values())),) for u in districts}
            store.add(Slice("climate", "chirps_v3", y, w, f"chirps-{y}-{w}-{at.date()}", at,
                            "observed_publication_date" if y == 2026 else "imputed_conservative_bound",
                            stage, geography="14,20,24", observed=(at.date()-timedelta(days=1)).isoformat(),
                            publisher_zone="UTC-12"), rows)
