"""Simulate prior records only. No test invokes SFC, DISM or a Windows log."""
from datetime import datetime
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import integrity
from report import html_report, terminal
from windows_data import Query

NOW = datetime.fromisoformat("2026-12-12T12:00:00Z")
SAMPLE = json.loads((Path(__file__).parent / "fixtures" / "integrity.json").read_text(encoding="utf-8"))
RESULT = SAMPLE["store"][0]
SFC = SAMPLE["sfc"]


def check(store, sfc=SFC):
    return integrity.interpret(Query(store), Query(sfc), NOW)


class IntegrityTests(unittest.TestCase):
    def test_prior_success_is_never_health_clearance(self):
        result = check([RESULT])
        self.assertEqual(result.coverage, "Complete")
        self.assertIsNone(result.severity)
        self.assertFalse(result.findings)
        for render in (terminal, html_report):
            text = render([result], NOW, 1.0)
            self.assertIn("Current integrity is unknown", text)
            self.assertNotIn("[OK", text)
            self.assertNotIn(">OK<", text)
        self.assertIn("History only", html_report([result], NOW, 1.0))

    def test_missing_records_are_not_a_pass(self):
        result = check([], [])
        self.assertEqual(result.coverage, "Could not check")
        self.assertEqual(len(result.gaps), 2)
        self.assertIsNone(result.severity)

    def test_newer_incomplete_run_does_not_overwrite_previous(self):
        start = {"id": 1013, "utc": "2026-12-11T21:30:00Z"}
        result = check([start, RESULT])
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(len(result.tables[0].rows), 2)
        self.assertIn("start record", str(result.gaps))
        self.assertIsNone(result.severity)

    def test_older_repaired_issue_does_not_reappear(self):
        result = check([dict(RESULT, found=2, fixed=2), dict(RESULT, id=1015, found=3)])
        self.assertFalse(result.findings)
        self.assertEqual(len(result.tables[0].rows), 1)

    def test_outstanding_count_is_one_historical_warning(self):
        record = dict(RESULT, id=1015, found=4, fixed=1, code="0x800f081f")
        result = check([record, dict(record, id=1014)])
        self.assertEqual(len(result.findings), 1)
        finding = result.findings[0]
        self.assertEqual(finding.severity, "Warning")
        self.assertEqual(finding.confidence, "Low")
        self.assertIn("0x800f081f", finding.observed)
        self.assertTrue(all(vars(finding).values()))
        self.assertEqual(result.coverage, "Partial")

    def test_malformed_records_and_sensitive_text_are_discarded(self):
        for changes in ({"utc": None}, {"utc": "2026-12-11"}, {"utc": "2027-01-01T00:00:00Z"},
                        {"found": -1}, {"fixed": True}, {"fixed": 1}, {"id": 1001}):
            result = check([{**RESULT, **changes}], [])
            self.assertEqual(result.coverage, "Could not check")
        result = check([dict(RESULT, code="secret text")], [dict(SFC[0], marker="secret text")])
        self.assertNotIn("secret text", str(result))
        self.assertEqual(result.coverage, "Partial")

    def test_isolated_source_failure(self):
        with patch.object(integrity, "query", side_effect=[Query([], "denied"), Query(SFC)]) as read:
            result = integrity.run(NOW)
        self.assertEqual(read.call_count, 2)
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("administrator", str(result.gaps))
        self.assertIsNone(result.severity)
        result = integrity.interpret(Query([RESULT]), Query([], "timeout"), NOW)
        self.assertIn("timed out", str(result.gaps))
        self.assertEqual(len(result.tables), 1)

    def test_log_tail_limits_and_repeat_markers(self):
        result = check([RESULT], [{"marker": "truncated"},
                                  dict(SFC[0], marker="cannot repair member file", count=12)])
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("8 MiB", str(result.gaps))
        self.assertFalse(result.findings)
        self.assertIn("12", result.tables[1].rows[0])
        self.assertIn("redirected", str(check([], [{"marker": "link"}]).gaps))
