# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.64.1", "openpyxl==3.1.5"]
# ///
"""Compare the six Gate 3 districts to a staged Observatorio snapshot at the same cut."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

from archive import (
    JS_INPUT,
    JS_SET_SELECT,
    OBSERVATORIO_CASE_CLASSES,
    UA_IDENTIFIED,
    _html_text,
    _one_match,
    _page_text,
    _wait_idle,
    check,
    epi_week,
    now_stamps,
)
from openpyxl import load_workbook

METAXENICAS_URL = "https://app7.dge.gob.pe/maps2/shiny_metaxenicas_web/"
SENTINELS = {
    "200101": ("PIURA", "PIURA", "PIURA"),
    "200104": ("PIURA", "PIURA", "CASTILLA"),
    "200114": ("PIURA", "PIURA", "TAMBO GRANDE"),
    "140101": ("LAMBAYEQUE", "CHICLAYO", "CHICLAYO"),
    "140308": ("LAMBAYEQUE", "LAMBAYEQUE", "OLMOS"),
    "240101": ("TUMBES", "TUMBES", "TUMBES"),
}
CHART = "echarts.getInstanceByDom(document.getElementById('ten-fig02a-echart'))"


def dates(text):
    date = _one_match(r"Fecha de corte: \*? ?([\d-]+) \(SE \d+\)", text)
    week = int(_one_match(r"Fecha de corte: \*? ?[\d-]+ \(SE (\d+)\)", text))
    updated = _one_match(r"Fecha de actualización: ([\d-]+)", text)
    day = dt.datetime.strptime(date, "%d-%m-%Y").date()
    year, se = epi_week(day)
    check(se == week, f"Metaxénicas: {date} disagrees with SE {week}")
    return {"fecha_corte": day.isoformat(), "cut_epi_year": year, "cut_epi_week": week,
            "actualizacion": dt.datetime.strptime(updated, "%d-%m-%Y").date().isoformat()}


def metaxenicas_counts(cut):
    from playwright.sync_api import sync_playwright

    counts = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=UA_IDENTIFIED)
        page.goto(METAXENICAS_URL, wait_until="domcontentloaded", timeout=180_000)
        page.wait_for_function("window.Shiny?.shinyapp?.config?.sessionId", timeout=180_000)
        check(dates(_html_text(page.content())) == cut,
              "Metaxénicas session opened on another cut")
        for ub, names in SENTINELS.items():
            inputs = {"ten-fyear": str(cut["cut_epi_year"]), "ten-fenfe": "DENGUE",
                      "ten-tog02a": "1", "ten-tog02b": "1"}
            for level, name in zip(("depa", "prov", "dist"), names):
                control = f"ten-f{level}-filter"
                page.wait_for_function("([id,v]) => document.getElementById(id).selectize.options[v]",
                                       arg=[control, name], timeout=90_000)
                page.evaluate(JS_SET_SELECT, [control, name])
                _wait_idle(page)
                inputs[control] = name
            check(all(page.evaluate(JS_INPUT, k) == v for k, v in inputs.items()), f"{ub}: filters changed")
            title = "DENGUE - " + ", ".join(names)
            page.click("#ten-run")
            page.wait_for_function(f"name => {CHART}?.getOption().title[0].subtext === name",
                                   arg=title, timeout=120_000)
            option = page.evaluate(f"{CHART}.getOption()")
            check(any(f"(SE {cut['cut_epi_week']})" in t.get("subtext", "") for t in option["title"]),
                  f"{ub}: chart cut disagrees with page")
            for series in option["series"]:
                case_class = series["name"]
                check(case_class in OBSERVATORIO_CASE_CLASSES, f"{ub}: unexpected series {case_class}")
                for point in series["data"]:
                    onset, raw = point["value"]
                    year, week = map(int, onset.split("-"))
                    if year == cut["cut_epi_year"]:
                        key = (ub, week, case_class)
                        check(key not in counts, f"duplicate chart cell {key}")
                        counts[key] = int(str(raw).strip())
        browser.close()
    return counts


def observatorio_counts(meta_path, meta):
    counts = {}
    departments = {names[0] for names in SENTINELS.values()}
    for f in meta["files"]:
        case_class = f["case_class"]
        if case_class not in OBSERVATORIO_CASE_CLASSES or f["department"] not in departments:
            continue
        asset = meta_path.parent / f["asset"]
        check(hashlib.sha256(asset.read_bytes()).hexdigest() == f["sha256"], f"{asset}: snapshot hash mismatch")
        wb = load_workbook(asset, read_only=True)
        rows = wb["Distrito"].values
        header = list(next(rows))
        columns = [header.index(k) for k in ("UBIGEO", "Ano", "Semana", "Casos")]
        for row in rows:
            ub, year, week, value = (row[i] for i in columns)
            ub = str(ub)
            if ub in SENTINELS and year == meta["summary"]["cut_epi_year"] and week <= meta["summary"]["cut_epi_week"]:
                check(SENTINELS[ub][0] == f["department"], f"{ub} in unexpected department {f['department']}")
                key = (ub, week, case_class)
                check(key not in counts, f"duplicate workbook cell {key}")
                counts[key] = value
        wb.close()
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot_meta", type=Path)
    parser.add_argument("output", type=Path, help="path for the comparison JSON, outside git")
    args = parser.parse_args()
    meta = json.loads(args.snapshot_meta.read_text())
    check(meta.get("completed_at_utc") and meta.get("source") in ("observatorio", "observatorio-total-check"),
          "expected metadata from a completed Observatorio snapshot or TOTAL check")
    started = now_stamps()["fetched_at_utc"]
    cut = dates(_page_text(METAXENICAS_URL))
    for key in ("fecha_corte", "cut_epi_year", "cut_epi_week"):
        check(meta["summary"][key] == cut[key], f"no shared cut: {key} differs")
    met = metaxenicas_counts(cut)
    check(dates(_page_text(METAXENICAS_URL)) == cut, "Metaxénicas cut or publication date changed")
    finished = now_stamps()["fetched_at_utc"]
    obs = observatorio_counts(args.snapshot_meta, meta)
    expected = {(ub, week, c) for ub in SENTINELS for week in range(1, cut["cut_epi_week"] + 1)
                for c in OBSERVATORIO_CASE_CLASSES}
    check(obs.keys() == met.keys() == expected, "incomplete or unexpected district/epi-week/case class coverage")
    rows = [{"ubigeo": ub, "epi_week": week, "case_class": c, "observatorio": obs[ub, week, c],
             "metaxenicas": met[ub, week, c]} for ub, week, c in sorted(expected)]
    mismatches = sum(r["observatorio"] != r["metaxenicas"] for r in rows)
    obs_actualizacion = meta["summary"].get("actualizacion")
    result = {"observatorio_meta": args.snapshot_meta.name,
              "observatorio_fecha_corte": meta["summary"].get("fecha_corte"),
              "observatorio_actualizacion": obs_actualizacion,
              "metaxenicas": cut,
              "actualizacion_differs": obs_actualizacion != cut["actualizacion"],
              "started_at_utc": started, "completed_at_utc": finished, "mismatches": mismatches, "rows": rows}
    args.output.write_text(json.dumps(result, indent=2))
    print(f"{len(rows)} cells, {mismatches} differences: {args.output}")
    return int(mismatches > 0)


if __name__ == "__main__":
    raise SystemExit(main())
