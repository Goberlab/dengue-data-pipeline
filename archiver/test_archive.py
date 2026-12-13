"""Run with uv run --with openpyxl==3.1.5 python -m unittest discover -s archiver."""
import csv
import datetime as dt
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import archive as a
import check_sentinels as cs
import openpyxl


def page(week=52, fecha="02-01-2027", updated="06-01-2027"):
    return f"Semana de corte {week} Fecha de corte: {fecha} (SE{week}) Actualización: {updated}"


def workbook(rows):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Distrito"
    sheet.append(["Departamento", "UBIGEO", "Ano", "Semana", "Tipo caso", "Casos"])
    for year, week, tipo, count in rows:
        sheet.append(["PIURA", "200101", year, week, tipo, count])
    data = io.BytesIO()
    book.save(data)
    return data.getvalue()


class CalendarTests(unittest.TestCase):
    def test_minsa_year_boundary(self):
        for day, expected in [
            ("2025-12-28", (2025, 53)), ("2026-01-03", (2025, 53)), ("2026-01-04", (2026, 1)),
            ("2026-12-27", (2026, 52)), ("2027-01-02", (2026, 52)), ("2027-01-03", (2027, 1)),
        ]:
            with self.subTest(day=day):
                self.assertEqual(a.epi_week(dt.date.fromisoformat(day)), expected)

    def test_cut_from_repeated_page_labels(self):
        self.assertEqual(a._parse_cut(page() + " " + page()).metadata(), {
            "fecha_corte": "2027-01-02", "semana_corte": 52, "cut_epi_week": 52, "cut_epi_year": 2026,
            "actualizacion": "2027-01-06", "published_on": "2027-01-06"})

    def test_inconsistent_or_missing_page_labels(self):
        for text in [page().replace("corte 52", "corte 1"), page().replace("(SE52)", "(SE1)"),
                     page() + " " + page(updated="07-01-2027"), page().split("Actualización")[0]]:
            with self.subTest(text=text), self.assertRaises(a.ArchiveError):
                a._parse_cut(text)


class WorkbookTests(unittest.TestCase):
    def validate(self, *rows):
        return a._validate_observatorio(workbook(rows), "PIURA", "CONFIRMADO", a._parse_cut(page()))

    def test_padding_and_no_reported_week(self):
        self.assertIsNone(self.validate((2027, 1, None, 0))["last_week_with_tipo"])
        result = self.validate((2026, 52, "CONFIRMADO", 1), (2027, 1, "NULL", 0))
        self.assertEqual(result["last_week_with_tipo"], "2026-SE52")

    def test_week_with_case_class_beyond_cut(self):
        for count in [0, 1]:
            with self.subTest(count=count), self.assertRaisesRegex(a.ArchiveError, "beyond cut"):
                self.validate((2027, 1, "CONFIRMADO", count))

    def test_positive_count_requires_case_class(self):
        for tipo in [None, "", "  ", "NULL", "None"]:
            with self.subTest(tipo=tipo), self.assertRaisesRegex(a.ArchiveError, "positive Casos"):
                self.validate((2026, 1, tipo, 1))

    def test_missing_count_is_not_zero(self):
        with self.assertRaisesRegex(a.ArchiveError, "invalid Casos"):
            self.validate((2026, 1, "CONFIRMADO", None))

    def test_malformed_year_or_week_raises_archive_error(self):
        for row in [(None, 1, "CONFIRMADO", 1), (2026, None, "CONFIRMADO", 1), ("bad", 1, "CONFIRMADO", 1),
                    (2026, 52.5, "CONFIRMADO", 1), (2026, 0, "CONFIRMADO", 1), (2026, True, "CONFIRMADO", 1)]:
            with self.subTest(row=row), self.assertRaisesRegex(a.ArchiveError, "invalid Ano/Semana"):
                self.validate(row)

    def test_department_mismatch_raises_wrong_export(self):
        with self.assertRaisesRegex(a.WrongExport, "row for 'PIURA'"):
            a._validate_observatorio(workbook([(2026, 1, "CONFIRMADO", 1)]), "TUMBES", "CONFIRMADO", a._parse_cut(page()))

    def test_lima_metropolitana_rejects_a_stale_department(self):
        with self.assertRaisesRegex(a.WrongExport, "row for 'PIURA'"):
            a._validate_observatorio(workbook([(2026, 1, "CONFIRMADO", 1)]),
                                     "LIMA METROPOLITANA", "CONFIRMADO", a._parse_cut(page()))

    def test_compare_totals_preserves_cell_residuals_and_coverage(self):
        cut = a._parse_cut(page(1, "09-01-2027", "12-01-2027"))
        c, p = {("200101", 1): 3, ("200104", 1): 0}, {("200101", 1): 1, ("200104", 1): 1}
        cells = {"CONFIRMADO": c, "PROBABLE": p, "TOTAL": {("200101", 1): 3, ("200104", 1): 2}}
        self.assertEqual([r["residual"] for r in a._compare_totals("fixture", cells, cut)["residuals"]], [-1, 1])
        cells["TOTAL"] = {key: val + p[key] for key, val in c.items()}
        self.assertEqual(a._compare_totals("fixture", cells, cut)["residuals"], [])
        del cells["TOTAL"]["200104", 1]
        with self.assertRaisesRegex(a.ArchiveError, "keys differ"):
            a._compare_totals("fixture", cells, cut)

    def test_duplicate_cell_fails_spot_check(self):
        row = (2026, 52, "CONFIRMADO", 1)
        with self.assertRaisesRegex(a.ArchiveError, "duplicate"):
            a._validate_observatorio(workbook([row, row]), "PIURA", "CONFIRMADO", a._parse_cut(page()), {})


class CaptureTests(unittest.TestCase):
    def setUp(self):
        staging = tempfile.TemporaryDirectory()
        self.addCleanup(staging.cleanup)
        self.root = Path(staging.name)
        start = {"fetched_at_utc": "2027-01-06T12:00:00Z", "fetched_at_lima": "2027-01-06T07:00:00-05:00",
                 "stamp": "20270106T120000Z", "month": "2027-01"}
        with patch.object(a, "now_stamps", return_value=start):
            self.store = a.Store("observatorio", self.root, None)
        self.completed = "2027-01-06T12:30:00Z"

    def download(self, store, departments, cut, check_total):
        store.add("test.xlsx", b"fixture", {})
        return ["PIURA"], [2018, 2026], 1, {}

    def test_metadata_and_completion_order(self):
        events = []

        def download(*args):
            result = self.download(*args)
            events.append("validated")
            return result

        def read(url):
            events.append("read")
            return page()

        def clock():
            events.append("clock")
            return {"fetched_at_utc": self.completed}

        started = self.store.stamps["fetched_at_utc"]
        with patch.object(a, "_page_text", read), patch.object(a, "_download_observatorio", download), \
                patch.object(a, "now_stamps", clock), patch.dict(os.environ, ARCHIVER_COMMIT="pipeline", GITHUB_SHA="archive"):
            a.observatorio(self.store, None, True)
        self.assertEqual(events, ["read", "validated", "read", "clock"])
        meta = json.loads(next(self.store.dir.glob("*_meta.json")).read_text())
        self.assertEqual(meta["archiver"]["commit"], "pipeline")
        self.assertEqual(meta["fetched_at_utc"], started)
        self.assertEqual(meta["completed_at_utc"], self.completed)
        self.assertLess(meta["fetched_at_utc"], meta["completed_at_utc"])
        state = self.store.load_state()
        self.assertEqual(state["completed_at_utc"], self.completed)
        self.assertEqual(state["captured_at_utc"], self.completed)
        for key, value in a._parse_cut(page()).metadata().items():
            self.assertEqual(meta["summary"][key], value)
            self.assertEqual(state[key], value)

    def test_mid_run_changes_do_not_commit_then_clean_retry_succeeds(self):
        for after in [page(updated="07-01-2027"), page(fecha="01-01-2027"), page(1, "09-01-2027")]:
            with self.subTest(after=after), patch.object(a, "_page_text", side_effect=[page(), after]), \
                    patch.object(a, "_download_observatorio", self.download), \
                    patch.object(self.store, "commit") as commit, self.assertRaisesRegex(a.ArchiveError, "cut changed"):
                try:
                    a.observatorio(self.store, None, True)
                finally:
                    commit.assert_not_called()
        self.assertEqual(self.store.load_state(), {})
        with patch.object(a, "_page_text", return_value=page()), patch.object(a, "_download_observatorio", self.download):
            fresh_store = a.Store("observatorio", self.root, None)
            self.assertTrue(a.observatorio(fresh_store, None, True)["changed"])

    def test_spot_check_difference_leaves_residuals_without_committing(self):
        comparisons = {"PIURA": {"residuals": [{"ubigeo": "200101", "epi_week": 1, "residual": 2}]}}
        result = (["PIURA"], [2026, 2026], 3, comparisons)
        with patch.object(a, "_page_text", return_value=page()), \
                patch.object(a, "_download_observatorio", return_value=result), \
                patch.object(self.store, "commit") as commit, self.assertRaisesRegex(a.ArchiveError, "TOTAL differs"):
            a.observatorio(self.store, ["PIURA"], True, check_total=True)
        commit.assert_not_called()
        diagnostic = json.loads(next(self.store.dir.glob("*total-check.json")).read_text())
        self.assertEqual(diagnostic["total_check"], comparisons)

    def test_shiny_stale_response_is_reprocessed(self):
        fake = Mock()
        cut = a._parse_cut(page())
        slider = [2026, 2026]
        wanted = {"tendencias-sel_enfermedad": "dengue", "tendencias-sel_tipodx": "CONFIRMADO",
                  "tendencias-sel_depa": "PIURA", "tendencias-sel_ano": slider}
        fake.evaluate.side_effect = lambda js, key: wanted[key]
        response = fake.request.get.return_value
        response.status = 200
        response.headers = {"content-type": "spreadsheetml"}
        response.body.side_effect = [workbook([(2026, 1, "PROBABLE", 1)]), workbook([(2026, 1, "CONFIRMADO", 2)])]
        with patch.object(a, "_set_inputs"), patch.object(a, "_wait_idle"):
            _, _, counts = a._fetch_observatorio(fake, "url", "PIURA", "CONFIRMADO", slider, cut, True)
        self.assertEqual(fake.click.call_count, 2)
        self.assertEqual(counts, {("200101", 1): 2})

    def test_national_sheet_instead_of_department_is_retryable(self):
        book = openpyxl.Workbook()
        book.active.title = "Pais"
        data = io.BytesIO()
        book.save(data)
        with self.assertRaisesRegex(a.WrongExport, "no Distrito sheet"):
            a._validate_observatorio(data.getvalue(), "AMAZONAS", "CONFIRMADO", a._parse_cut(page()))

    def test_shiny_stale_response_exhausts_retries(self):
        fake = Mock()
        cut = a._parse_cut(page())
        slider = [2026, 2026]
        wanted = {"tendencias-sel_enfermedad": "dengue", "tendencias-sel_tipodx": "CONFIRMADO",
                  "tendencias-sel_depa": "PIURA", "tendencias-sel_ano": slider}
        fake.evaluate.side_effect = lambda js, key: wanted[key]
        response = fake.request.get.return_value
        response.status = 200
        response.headers = {"content-type": "spreadsheetml"}
        response.body.return_value = workbook([(2026, 1, "PROBABLE", 1)])
        with patch.object(a, "_set_inputs"), patch.object(a, "_wait_idle"), \
                self.assertRaises(a.WrongExport):
            a._fetch_observatorio(fake, "url", "PIURA", "CONFIRMADO", slider, cut, True)
        self.assertEqual(fake.click.call_count, 3)

    def test_skip_reads_page_but_does_not_start_a_download(self):
        state = {**a._parse_cut(page()).metadata(), "all_departments": True,
                 "captured_at_utc": a.now_stamps()["fetched_at_utc"]}
        self.store.commit(state, {})
        with patch.object(a, "_page_text", return_value=page()), patch.object(a, "_download_observatorio") as download:
            self.assertFalse(a.observatorio(self.store, None, False)["changed"])
        download.assert_not_called()
        self.assertFalse(list(self.store.dir.glob("*meta.json")))

    def test_subset_does_not_overwrite_national_fingerprint(self):
        self.store.commit({"semana_corte": 45, "all_departments": True}, {})
        with patch.object(a, "_page_text", return_value=page()), patch.object(a, "_download_observatorio", self.download):
            a.observatorio(self.store, ["PIURA"], True)
        state = self.store.load_state()
        self.assertEqual(state["semana_corte"], 45)
        self.assertEqual(state["last_subset"]["cut_epi_week"], 52)

    def test_heartbeat_and_legacy_upgrade(self):
        cut = a._parse_cut(page())
        last = dt.datetime.fromisoformat(self.completed)
        state = {**cut.metadata(), "all_departments": True, "captured_at_utc": self.completed}
        self.assertTrue(a._recent_snapshot(state, cut, last + dt.timedelta(days=7, seconds=-1)))
        self.assertFalse(a._recent_snapshot(state, cut, last + dt.timedelta(days=7)))
        for change in [{"cut_epi_year": 2025}, {"cut_epi_week": 51}, {"fecha_corte": "2027-01-01"},
                       {"all_departments": False}]:
            self.assertFalse(a._recent_snapshot({**state, **change}, cut, last))
        legacy = {k: state[k] for k in ("semana_corte", "all_departments", "captured_at_utc")}
        self.assertFalse(a._recent_snapshot(legacy, cut, last))


class CutLogTests(unittest.TestCase):
    def test_append_existing_csv_and_emit_after_logging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "output"
            with patch.dict(os.environ, GITHUB_OUTPUT=str(output)), \
                    patch.object(a, "_page_text", side_effect=[page(), page(), page(1, "09-01-2027")]), \
                    patch.object(a, "http", return_value=(200, {}, b"")), \
                    patch.object(a, "_sala_pdf_head", return_value=("url", 200, {})):
                advanced = [a.cut_log(a.Store("cut-log", root, None))["cut_advanced"] for _ in range(3)]
            self.assertEqual(advanced, [False, False, True])
            self.assertEqual(output.read_text().splitlines(),
                             ["cut_advanced=false", "cut_advanced=false", "cut_advanced=true"])
            with (root / "cut-log.csv").open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(rows[-1]["fecha_corte"], "09-01-2027")

    def test_ambiguous_or_inconsistent_csv_dates_are_not_a_baseline(self):
        row = {"semana_corte": "52", "fecha_corte": "02-01-2027",
               "fecha_corte_se": "52", "actualizacion": "06-01-2027"}
        self.assertEqual(a._logged_cut(row), a._parse_cut(page()))
        for change in [{"fecha_corte": ""}, {"fecha_corte": "01-01-2027|02-01-2027"},
                       {"semana_corte": "51"}, {"fecha_corte_se": "1"}, {"actualizacion": None}]:
            with self.subTest(change=change):
                self.assertIsNone(a._logged_cut({**row, **change}))

    def test_failed_reads_do_not_hide_the_next_advance(self):
        new = page(1, "09-01-2027", "12-01-2027")
        conflict = new + " " + page(1, "09-01-2027", "13-01-2027")
        with tempfile.TemporaryDirectory() as tmp, patch.object(a, "http", return_value=(200, {}, b"")), \
                patch.object(a, "_sala_pdf_head", return_value=("url", 200, {})), \
                patch.object(a, "_page_text", side_effect=[page(), conflict, page(fecha="32-12-2026"), new, new]):
            store = a.Store("cut-log", Path(tmp), None)
            self.assertFalse(a.cut_log(store)["cut_advanced"])
            for _ in range(2):
                with self.assertRaises(a.ArchiveError):
                    a.cut_log(store)
            self.assertTrue(a.cut_log(store)["cut_advanced"])
            self.assertFalse(a.cut_log(store)["cut_advanced"])

    def test_sala_outages_leave_probes_blank_and_preserve_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(a, "http", side_effect=TimeoutError("offline")), \
                patch.object(a, "_sala_pdf_head", side_effect=a.ArchiveError("HTTP 503")), \
                patch.object(a, "_page_text", side_effect=[page(fecha="01-01-2027"), page(),
                                                         page(updated="07-01-2027"), page(fecha="01-01-2027")]), \
                patch("sys.stderr", new_callable=io.StringIO) as warnings:
            store = a.Store("cut-log", Path(tmp), None)
            rows = [a.cut_log(store) for _ in range(4)]
            self.assertEqual([r["cut_advanced"] for r in rows], [False, True, False, False])
            self.assertIsNone(rows[1]["sala_diaria_last_modified"])
            self.assertIsNone(rows[1]["sala_pdf_latest_week"])
            self.assertIn("HTTP 503", warnings.getvalue())

    def test_disagreeing_page_still_logs_row_and_emits_false_before_failing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "output"
            conflicting = page() + " " + page(updated="07-01-2027")
            with patch.dict(os.environ, GITHUB_OUTPUT=str(output)), \
                    patch.object(a, "_page_text", return_value=conflicting), \
                    patch.object(a, "http", return_value=(200, {"Last-Modified": "Mon, 07 Dec 2026 12:00:00 GMT"}, b"")), \
                    patch.object(a, "_sala_pdf_head", return_value=("url", 200, {"Last-Modified": "Mon, 07 Dec 2026 11:00:00 GMT"})):
                with self.assertRaises(a.ArchiveError):
                    a.cut_log(a.Store("cut-log", root, None))
            self.assertEqual(output.read_text().splitlines(), ["cut_advanced=false"])
            with (root / "cut-log.csv").open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["actualizacion"], "06-01-2027|07-01-2027")
            self.assertEqual(rows[0]["sala_diaria_last_modified"], "Mon, 07 Dec 2026 12:00:00 GMT")


class SentinelOfflineTests(unittest.TestCase):
    def test_dates_and_observatorio_counts(self):
        text = "Fecha de corte: * 28-11-2026 (SE 47) Fecha de actualización: 03-12-2026"
        self.assertEqual(cs.dates(text), {
            "fecha_corte": "2026-11-28", "cut_epi_year": 2026,
            "cut_epi_week": 47, "actualizacion": "2026-12-03",
        })
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wb_bytes = workbook([(2026, 46, "CONFIRMADO", 10), (2026, 47, "CONFIRMADO", 4), (2026, 48, None, 0)])
            asset = root / "piura_confirmado.xlsx"
            asset.write_bytes(wb_bytes)
            meta_path = root / "meta.json"
            meta = {
                "summary": {"cut_epi_year": 2026, "cut_epi_week": 47},
                "files": [{
                    "asset": asset.name, "department": "PIURA", "case_class": "CONFIRMADO",
                    "sha256": hashlib.sha256(wb_bytes).hexdigest(),
                }],
            }
            counts = cs.observatorio_counts(meta_path, meta)
            self.assertEqual(counts, {("200101", 46, "CONFIRMADO"): 10, ("200101", 47, "CONFIRMADO"): 4})


if __name__ == "__main__":
    unittest.main()
