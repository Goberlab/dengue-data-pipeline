# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.64.1", "openpyxl==3.1.5"]
# ///
"""Compare the six Gate 3 districts to a staged Observatorio snapshot at the same cut."""
import argparse
import datetime as dt
import hashlib
import json
import time
from pathlib import Path

from archive import (
    ArchiveError,
    JS_INPUT,
    JS_SET_SELECT,
    OBSERVATORIO_CASE_CLASSES,
    ShinyTimeout,
    UA_IDENTIFIED,
    _html_text,
    _one_match,
    _page_text,
    _remaining_ms,
    _retry_shiny,
    _wait_idle,
    check,
    epi_week,
    now_stamps,
)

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


def read_cut(*, retry=False):
    # The page can return HTTP 502 even after all six charts loaded. Retry the GET
    # during capture, but never retry away a conflicting date or a changed cut.
    for delay in ((5, 10, None) if retry else (None,)):
        try:
            text = _page_text(METAXENICAS_URL)
        except (ArchiveError, OSError) as exc:
            if delay is None:
                raise
            print(f"Metaxénicas: {exc} (retry in {delay}s)")
            time.sleep(delay)
        else:
            return dates(text)


def download_charts(cut):
    """Read the six charts, retrying a failed Shiny session within a 20-minute budget.

    The server answers 502 or 503 in bursts, and a session can then hang before it connects.
    Each retry opens a fresh page and starts the six charts again.
    """
    from playwright.sync_api import sync_playwright

    deadline = time.monotonic() + 20 * 60
    with sync_playwright() as p:
        browser = p.chromium.launch()

        def session():
            page = browser.new_page(user_agent=UA_IDENTIFIED)
            try:
                return _read_charts(page, cut, deadline)
            finally:
                page.close()

        try:
            return _retry_shiny("Metaxénicas", deadline, session)
        finally:
            browser.close()


def _read_charts(page, cut, deadline):
    response = page.goto(METAXENICAS_URL, wait_until="domcontentloaded", timeout=_remaining_ms(deadline, 180))
    if response is None or response.status >= 500:
        raise ShinyTimeout(f"Metaxénicas: HTTP {response.status if response else 'no response'}")
    page.wait_for_function("window.Shiny?.shinyapp?.config?.sessionId", timeout=_remaining_ms(deadline, 180))
    check(dates(_html_text(page.content())) == cut, "Metaxénicas session opened on another cut")
    charts = {}
    for ub, names in SENTINELS.items():
        inputs = {"ten-fyear": str(cut["cut_epi_year"]), "ten-fenfe": "DENGUE",
                  "ten-tog02a": "1", "ten-tog02b": "1"}
        for level, name in zip(("depa", "prov", "dist"), names):
            control = f"ten-f{level}-filter"
            page.wait_for_function("([id,v]) => document.getElementById(id).selectize.options[v]",
                                   arg=[control, name], timeout=_remaining_ms(deadline, 90))
            page.evaluate(JS_SET_SELECT, [control, name])
            _wait_idle(page, deadline=deadline)
            inputs[control] = name
        check(all(page.evaluate(JS_INPUT, k) == v for k, v in inputs.items()), f"{ub}: filters changed")
        title = "DENGUE - " + ", ".join(names)
        page.click("#ten-run")
        page.wait_for_function(f"name => {CHART}?.getOption().title[0].subtext === name",
                               arg=title, timeout=_remaining_ms(deadline, 120))
        option = page.evaluate(f"{CHART}.getOption()")
        charts[ub] = {"title": option["title"], "series": option["series"]}
    return charts


def expected_cells(cut):
    return {(ub, week, c) for ub in SENTINELS for week in range(1, cut["cut_epi_week"] + 1)
            for c in OBSERVATORIO_CASE_CLASSES}


def chart_counts(charts, cut):
    check(charts.keys() == SENTINELS.keys(), "expected all six sentinel charts")
    counts = {}
    for ub, option in charts.items():
        title = "DENGUE - " + ", ".join(SENTINELS[ub])
        check(option["title"][0]["subtext"] == title, f"{ub}: wrong district chart")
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
                    check(str(raw).strip().isdecimal(), f"invalid chart count {raw!r} at {key}")
                    counts[key] = int(raw)
    check(counts.keys() == expected_cells(cut), "incomplete or unexpected chart coverage")
    return counts


def fetch_charts(cut):
    charts = download_charts(cut)
    counts = chart_counts(charts, cut)
    check(read_cut(retry=True) == cut, "Metaxénicas cut or publication date changed")
    return charts, counts


def pilot_workbooks(meta):
    departments = {names[0] for names in SENTINELS.values()}
    return [f for f in meta["files"] if f["case_class"] in OBSERVATORIO_CASE_CLASSES
            and f["department"] in departments]


def verified_asset(meta_path, record):
    asset = meta_path.parent / record["asset"]
    check(hashlib.sha256(asset.read_bytes()).hexdigest() == record["sha256"], f"{asset}: snapshot hash mismatch")
    return asset


def observatorio_counts(meta_path, meta):
    from openpyxl import load_workbook

    counts = {}
    for f in pilot_workbooks(meta):
        case_class = f["case_class"]
        asset = verified_asset(meta_path, f)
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
                if isinstance(value, float) and value.is_integer():
                    value = int(value)
                check(type(value) is int and value >= 0, f"invalid workbook count {value!r} at {key}")
                counts[key] = value
        wb.close()
    return counts


def require_shared_cut(meta, cut):
    for key in ("fecha_corte", "cut_epi_year", "cut_epi_week"):
        check(meta["summary"][key] == cut[key], f"no shared cut: {key} differs")


def compare(meta_path, meta, cut, met, started):
    require_shared_cut(meta, cut)
    obs = observatorio_counts(meta_path, meta)
    expected = expected_cells(cut)
    check(obs.keys() == met.keys() == expected, "incomplete or unexpected district/epi-week/case class coverage")
    rows = [{"ubigeo": ub, "epi_week": week, "case_class": c, "observatorio": obs[ub, week, c],
             "metaxenicas": met[ub, week, c]} for ub, week, c in sorted(expected)]
    mismatches = sum(r["observatorio"] != r["metaxenicas"] for r in rows)
    obs_actualizacion = meta["summary"].get("actualizacion")
    return {"observatorio_meta": meta_path.name,
            "observatorio_fecha_corte": meta["summary"].get("fecha_corte"),
            "observatorio_actualizacion": obs_actualizacion,
            "metaxenicas": cut,
            "actualizacion_differs": obs_actualizacion != cut["actualizacion"],
            "started_at_utc": started, "completed_at_utc": now_stamps()["fetched_at_utc"],
            "mismatches": mismatches, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot_meta", type=Path)
    parser.add_argument("output", type=Path, help="path for the comparison JSON, outside git")
    args = parser.parse_args()
    meta = json.loads(args.snapshot_meta.read_text())
    check(meta.get("completed_at_utc") and meta.get("source") in ("observatorio", "observatorio-total-check"),
          "expected metadata from a completed Observatorio snapshot or TOTAL check")
    started = now_stamps()["fetched_at_utc"]
    cut = read_cut(retry=True)
    require_shared_cut(meta, cut)
    _, met = fetch_charts(cut)
    result = compare(args.snapshot_meta, meta, cut, met, started)
    mismatches = result["mismatches"]
    args.output.write_text(json.dumps(result, indent=2))
    print(f"{len(result['rows'])} cells, {mismatches} differences: {args.output}")
    return int(mismatches > 0)


if __name__ == "__main__":
    raise SystemExit(main())
