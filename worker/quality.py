"""Quality gates for a live district × epi-week capture."""

from __future__ import annotations

from .archive import NATIONAL_DEPARTMENTS, weeks

SOURCES = ("sala_diaria", "metaxenicas", "observatorio")
JUMP_FLOOR = 50
JUMP_FACTOR = 5


def department_codes():
    return set(NATIONAL_DEPARTMENTS.values())


def _sala_failures(capture: dict) -> list[str]:
    """Sala Diaria is a national and departmental advance. District-week cells are not required."""
    problems = []
    if not capture.get("fecha_corte"):
        problems.append("missing cut")
    cut = capture.get("cut")
    if not (isinstance(cut, tuple) and len(cut) == 2):
        problems.append("missing cut week")
    if capture.get("layer") == "page_cut":
        # The initial HTML carries the cut. KPI totals render only after Shiny connects.
        problems.append("page cut only: #tab-kpi_row is empty until the Shiny session renders")
        return problems
    total = capture.get("national_total")
    reset = _epi_year_opening(str(capture.get("fecha_corte") or ""))
    if not isinstance(total, int) or total < 0 or (total == 0 and not reset):
        problems.append("national total must be > 0")
    values = capture.get("department_values") or capture.get("department_totals") or {}
    status = capture.get("department_status") or {}
    for department in NATIONAL_DEPARTMENTS:
        state = status.get(department)
        value = values.get(department)
        if state == "sin_reporte_dia":
            if value == 0:
                problems.append(f"{department}: sin_reporte_dia cannot publish 0")
            elif value is not None:
                problems.append(f"{department}: sin_reporte_dia must stay NULL")
            continue
        if department not in values and department not in status:
            problems.append(f"{department}: department missing and not excluded")
        elif value is None:
            problems.append(f"{department}: reported department must carry a total")
    return problems


def _epi_year_opening(fecha_corte: str) -> bool:
    """A recorded national zero is allowed only in the first seven days of an epi year."""
    from datetime import date, timedelta

    try:
        day = date.fromisoformat(fecha_corte)
    except ValueError:
        return False
    for year in (day.year - 1, day.year, day.year + 1):
        jan4 = date(year, 1, 4)
        start = jan4 - timedelta(days=(jan4.weekday() + 1) % 7)
        if start <= day < start + timedelta(days=7):
            return True
    return False


def failures(capture: dict, *, previous: dict | None = None) -> list[str]:
    """Return human-readable defects. An empty list means the capture may publish."""
    problems = []
    source = capture.get("source")
    if source not in SOURCES:
        problems.append(f"unknown source {source!r}")
    if source == "sala_diaria" or capture.get("layer") == "daily_advance":
        return _sala_failures(capture)
    values = capture.get("values") or {}
    if not values:
        problems.append("capture has no district-week cells")
        return problems
    cut = capture.get("cut")
    if not (isinstance(cut, tuple) and len(cut) == 2):
        problems.append("missing cut week")
        return problems
    year, last = cut
    districts = set(capture.get("roster") or {ubigeo for ubigeo, _, _ in values})
    prefixes = {ubigeo[:2] for ubigeo in districts}
    missing = sorted(department_codes() - prefixes)
    if missing:
        problems.append(f"missing departments {missing}")
    expected = {
        (ubigeo, y, w)
        for ubigeo in districts
        for y in (year,)
        for w in range(1, last + 1)
    }
    if set(values) != expected and all(k[1] == year for k in values):
        problems.append("incomplete district-week coverage through the cut")
    for key, pair in values.items():
        ubigeo, epi_year, epi_week = key
        if not (isinstance(ubigeo, str) and len(ubigeo) == 6 and ubigeo.isdigit()):
            problems.append(f"invalid ubigeo {ubigeo!r}")
            break
        if not (1 <= epi_week <= weeks(epi_year)):
            problems.append(f"invalid epi-week {key}")
            break
        if (
            not isinstance(pair, tuple)
            or len(pair) != 2
            or any(type(n) is not int or n < 0 for n in pair)
        ):
            problems.append(f"negative or invalid count at {key}")
            break
    if previous and previous.get("values"):
        problems.extend(_jumps(previous, capture))
    return problems


def _jumps(previous: dict, current: dict) -> list[str]:
    prev_tot = _department_week_totals(previous["values"])
    curr_tot = _department_week_totals(current["values"])
    problems = []
    for key, now in curr_tot.items():
        before = prev_tot.get(key)
        if before is None:
            continue
        if now > before + max(JUMP_FLOOR, JUMP_FACTOR * before):
            problems.append(
                f"anomalous jump in department {key[0]} week {key[1]}-{key[2]}: {before} -> {now}"
            )
    return problems


def _department_week_totals(values):
    totals = {}
    for (ubigeo, year, week), (confirmed, probable) in values.items():
        key = (ubigeo[:2], year, week)
        totals[key] = totals.get(key, 0) + confirmed + probable
    return totals


def source_label(capture: dict) -> str:
    source = capture.get("source") or "observatorio"
    year, week = capture["cut"]
    names = {
        "sala_diaria": "Sala Diaria",
        "metaxenicas": "Metaxénicas",
        "observatorio": "Observatorio",
    }
    return f"{names.get(source, source)}, corte SE {week}"
