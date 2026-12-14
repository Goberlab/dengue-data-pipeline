"""Offline Gate 3 Check B tests. The fixtures use one epi-week and six districts."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import openpyxl

import archive as a
import check_sentinels as cs
import sentinel_archive as sa

PAGE = "Fecha de corte: * 09-01-2027 (SE 1) Fecha de actualización: 12-01-2027"
DATE = "2027-01-09"


def charts():
    return {
        ub: {"title": [{"subtext": "DENGUE - " + ", ".join(names)}, {"subtext": "(SE 1)"}],
             "series": [{"name": c, "data": [{"value": ["2027-01", "0"]}]}
                        for c in a.OBSERVATORIO_CASE_CLASSES]}
        for ub, names in cs.SENTINELS.items()
    }


class SentinelTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = self.root / "output"
        self.summary = self.root / "summary"
        self.enterContext(patch.dict(os.environ, GITHUB_OUTPUT=str(self.output),
                                     GITHUB_STEP_SUMMARY=str(self.summary)))
        self.page = self.enterContext(patch.object(cs, "_page_text", return_value=PAGE))
        self.download = self.enterContext(patch.object(cs, "download_charts", return_value=charts()))
        self.met = a.Store(sa.MET, self.root, None)
        self.check = a.Store(sa.CHECK, self.root, None)

    def national(self, value=0):
        def download(store, departments, cut, check_total):
            for dep in a.PILOT_DEPARTMENT_DISTRICT_COUNTS:
                for case in a.OBSERVATORIO_CASE_CLASSES:
                    book = openpyxl.Workbook()
                    sheet = book.active
                    sheet.title = "Distrito"
                    sheet.append(["UBIGEO", "Ano", "Semana", "Casos"])
                    for ub, names in cs.SENTINELS.items():
                        if names[0] == dep:
                            count = value if (ub, case) == ("200101", "PROBABLE") else 0
                            sheet.append([ub, 2027, 1, count])
                    data = io.BytesIO()
                    book.save(data)
                    store.add(f"{dep}_{case}.xlsx", data.getvalue(), {"department": dep, "case_class": case})
            return list(a.PILOT_DEPARTMENT_DISTRICT_COUNTS), [2018, 2027], 6, {}

        store = a.Store("observatorio", self.root, None)
        page = "Semana de corte 1 Fecha de corte: 09-01-2027 (SE1) Actualización: 13-01-2027"
        with patch.object(a, "_page_text", return_value=page), patch.object(a, "_download_observatorio", download):
            a.observatorio(store, None, True)
        return store

    def test_probe_then_capture_once(self):
        sa.probe(self.met)
        self.assertEqual(self.output.read_text(), "check_due=false\nsentinels_due=true\n")
        self.download.assert_not_called()
        sa.capture(self.met)
        sa.capture(self.met)
        self.download.assert_called_once()
        meta = json.loads(self.met.files[-1].read_text())
        self.assertEqual(len(meta["files"]), 6)
        self.assertEqual(meta["summary"], cs.dates(PAGE))
        self.assertEqual(meta["completed_at_utc"], self.met.load_state()["completed_at_utc"])
        self.assertEqual(sa.run_check(self.check), 0)
        self.assertFalse(self.summary.exists())
        self.national()
        sa.probe(self.met)
        self.assertTrue(self.output.read_text().endswith("check_due=true\nsentinels_due=false\n"))

    def test_mid_capture_publication_change_leaves_no_state(self):
        self.page.side_effect = [PAGE, PAGE.replace("12-01", "13-01")]
        with self.assertRaisesRegex(a.ArchiveError, "publication date changed"):
            sa.capture(self.met)
        self.assertEqual(self.met.load_state(), {})

    def test_temporary_error_on_final_read_retries_only_the_get(self):
        self.page.side_effect = [PAGE, a.ArchiveError("HTTP 502"), PAGE]
        with patch.object(cs.time, "sleep") as sleep:
            sa.capture(self.met)
        sleep.assert_called_once_with(5)
        self.download.assert_called_once()
        self.assertIn(DATE, self.met.load_state()["snapshots"])

    def test_invalid_district_count_or_coverage_never_commits(self):
        for problem in ("wrong title", "null", "missing", "duplicate"):
            with self.subTest(problem=problem):
                data = charts()
                chart = data["200101"]
                points = chart["series"][0]["data"]
                if problem == "wrong title":
                    chart["title"][0]["subtext"] = "DENGUE - PIURA"
                elif problem == "null":
                    points[0]["value"][1] = None
                elif problem == "missing":
                    points.clear()
                else:
                    points.extend(points)
                self.download.return_value = data
                with self.assertRaises(a.ArchiveError):
                    sa.capture(self.met)
                self.assertEqual(self.met.load_state(), {})

    def test_earlier_shared_cut_still_matches_once_when_both_advance(self):
        obs = self.national()
        sa.capture(self.met)
        for store in (obs, self.met):
            state = store.load_state()
            state["fecha_corte"] = "2027-01-16" if store is obs else "2027-01-23"
            state["snapshots"][state["fecha_corte"]] = "20270127T000000Z"
            a.Store(store.source, self.root, None).commit(state, {})
        self.page.side_effect = a.ArchiveError("unavailable")
        with self.assertRaises(a.ArchiveError):
            sa.probe(self.met)
        self.assertEqual(self.output.read_text(), "check_due=true\n")
        self.assertEqual(sa.run_check(self.check), 0)
        self.assertIn("Pass", self.summary.read_text())
        result = json.loads(self.check.files[0].read_text())
        self.assertEqual(len(result["rows"]), 12)
        self.assertTrue(result["actualizacion_differs"])
        self.assertEqual(self.check.load_state()["pairs"][DATE]["observatorio"], obs.stamps["stamp"])
        with patch.object(sa, "compare_snapshots") as compare:
            self.assertEqual(sa.run_check(self.check), 0)
            compare.assert_not_called()

    def test_mismatch_saved_before_reporting_retry_and_nonzero_exit(self):
        sa.capture(self.met)
        self.national(1)
        with patch.object(sa, "report", side_effect=a.ArchiveError("issue unavailable")), \
                self.assertRaises(a.ArchiveError):
            sa.run_check(self.check)
        state = self.check.load_state()
        self.assertEqual(state["pending"], DATE)
        self.assertEqual(state["pairs"][DATE]["mismatches"], 1)
        with patch.object(sa, "compare_snapshots") as compare:
            self.assertEqual(sa.run_check(self.check), 1)
            self.assertIn("1 of 12", self.summary.read_text())
            self.assertNotIn("pending", self.check.load_state())
            self.assertEqual(sa.run_check(self.check), 0)
            compare.assert_not_called()

    def test_issue_links_private_asset_and_retry_finds_existing_issue(self):
        store = a.Store(sa.CHECK, self.root, sa.ARCHIVE)
        summary = {"fecha_corte": DATE, "mismatches": 0, "cells": 12, "observatorio_actualizacion": DATE,
                   "metaxenicas_actualizacion": DATE, "release": "sentinel-check-2027-01", "asset": "result.json"}
        store.gh = Mock(return_value=Mock(stdout="[]"))
        sa.report(store, summary)
        args = store.gh.call_args.args
        self.assertEqual(args[:2], ("issue", "create"))
        self.assertIn(f"/{sa.ARCHIVE}/releases/download/sentinel-check-2027-01/result.json", args[-1])
        store.gh.reset_mock()
        store.gh.return_value.stdout = json.dumps([{"title": args[3]}])
        sa.report(store, summary)
        self.assertEqual(store.gh.call_count, 1)
        self.assertEqual(store.gh.call_args.args[:2], ("issue", "list"))

    def test_public_archive_blocks_publication_before_fetching(self):
        with patch("sys.argv", ["sentinel_archive.py", "capture", "--publish", sa.ARCHIVE]), \
                patch.object(sa.subprocess, "check_output", return_value="false\n"), \
                self.assertRaisesRegex(a.ArchiveError, "private archive"):
            sa.main()
        self.page.assert_not_called()

    def test_missing_workbook_count_and_tampered_chart_are_errors(self):
        sa.capture(self.met)
        self.national(None)
        with self.assertRaisesRegex(a.ArchiveError, "invalid workbook count"):
            sa.run_check(self.check)
        self.met.files[0].write_text("{}")
        with self.assertRaisesRegex(a.ArchiveError, "hash mismatch"):
            sa.run_check(self.check)
        self.assertEqual(self.check.load_state(), {})

    def test_only_identical_cut_dates_can_match(self):
        self.national()
        self.assertIsNone(sa.next_pair(self.check, {"2027-01-08": "other"}, {}))
        with self.assertRaisesRegex(a.ArchiveError, "no shared cut"):
            cs.require_shared_cut({"summary": {**cs.dates(PAGE), "fecha_corte": "2027-01-08"}}, cs.dates(PAGE))


class ChartSessionRetryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(a.time, "sleep"))
        playwright = self.enterContext(patch("playwright.sync_api.sync_playwright"))
        self.browser = playwright.return_value.__enter__.return_value.chromium.launch.return_value

    def test_failed_session_retries_on_a_fresh_page(self):
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        read = self.enterContext(patch.object(cs, "_read_charts",
                                              side_effect=[PlaywrightTimeout("Timeout 180000ms exceeded."), charts()]))
        self.assertEqual(cs.download_charts(cs.dates(PAGE)), charts())
        self.assertEqual(read.call_count, 2)
        self.assertEqual(self.browser.new_page.call_count, 2)
        self.assertEqual(self.browser.new_page.return_value.close.call_count, 2)
        self.browser.close.assert_called_once()

    def test_server_error_on_open_is_retried_then_fails(self):
        page = self.browser.new_page.return_value
        page.goto.return_value = Mock(status=503)
        with self.assertRaisesRegex(a.ShinyTimeout, "HTTP 503"):
            cs.download_charts(cs.dates(PAGE))
        self.assertEqual(page.goto.call_count, 3)
        page.wait_for_function.assert_not_called()

    def test_wrong_cut_is_not_retried(self):
        page = self.browser.new_page.return_value
        page.goto.return_value = Mock(status=200)
        page.content.return_value = PAGE.replace("09-01-2027", "16-01-2027").replace("(SE 1)", "(SE 2)")
        with self.assertRaisesRegex(a.ArchiveError, "another cut"):
            cs.download_charts(cs.dates(PAGE))
        self.assertEqual(page.goto.call_count, 1)
