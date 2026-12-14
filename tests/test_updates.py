"""Synthetic Windows Update records only. No update search or registry writes."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import updates
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
SEARCH, READY, UPDATE, CBS = json.loads(
    (Path(__file__).parent / "fixtures" / "updates.json").read_text(encoding="utf-8")
)


def check(*rows):
    return updates.interpret(Query(list(rows)), SCAN)


class UpdateTests(unittest.TestCase):
    def test_no_clean_claim_even_for_recent_zero(self):
        for count in (0, 2):
            result = check(dict(SEARCH, count=count), READY, UPDATE, CBS)
            self.assertEqual(result.coverage, "Partial")
            self.assertIsNone(result.severity)
            self.assertIn("Pending updates unknown", result.summary)
            self.assertIn(f"Found {count} in this search", str(result.tables))
            self.assertFalse(result.findings)

    def test_stale_boundary_and_offsets(self):
        exact = SCAN - timedelta(days=updates.STALE_DAYS)
        for date, old in ((exact.isoformat(), False), ("2026-12-05T22:00:00+10:00", False),
                          ((exact - timedelta(seconds=1)).isoformat(), True)):
            result = check(dict(SEARCH, utc=date), READY, UPDATE, CBS)
            self.assertEqual("stale" in str(result.tables), old)

    def test_historical_ready_not_current(self):
        for code in (17, 18):
            ready = {"source": "ready", "id": code, "utc": SEARCH["utc"]}
            result = check(SEARCH, ready, UPDATE, CBS)
            self.assertIn("Ready to install at that time", str(result.tables))
            self.assertFalse(result.findings)

    def test_failed_or_absent_search_is_not_zero(self):
        for row, reason in ((dict(SEARCH, id=25), "failed"),
                            ({"source": "search", "empty": True}, "No search data"),
                            ({"source": "search", "error": "denied"}, "administrator")):
            result = check(row, READY, UPDATE, CBS)
            self.assertIn(reason, str(result.gaps))
            self.assertNotIn("Found 0", str(result.tables))

    def test_grouped_restart_markers(self):
        result = check(SEARCH, READY, dict(UPDATE, present=True), dict(CBS, present=True))
        self.assertEqual(len(result.findings), 1)
        finding = result.findings[0]
        self.assertEqual(finding.severity, "Warning")
        self.assertIn("Component servicing", finding.observed)
        self.assertIn("Windows Update", finding.observed)
        self.assertTrue(all(vars(finding).values()))

    def test_denied_marker_retains_other_warning(self):
        result = check(SEARCH, READY, dict(UPDATE, error="denied"), dict(CBS, present=True))
        self.assertEqual(result.severity, "Warning")
        self.assertIn("1 of 1", result.summary)
        self.assertIn("administrator", str(result.gaps))

    def test_invalid_evidence(self):
        for row in (dict(SEARCH, count=-1), dict(SEARCH, count=True), dict(SEARCH, count="<script>"),
                    dict(SEARCH, utc="2026-12-13T00:00:00Z"), dict(SEARCH, utc="2026-12-01"),
                    dict(SEARCH, id=20)):
            result = check(row, READY, dict(UPDATE, present="True"))
            self.assertEqual(result.coverage, "Could not check")
            self.assertNotIn("<script>", str(result))
            self.assertFalse(result.findings)

    def test_no_evidence(self):
        for data in (Query([]), Query([], "timeout"), Query([], "denied")):
            with patch.object(updates, "query", return_value=data) as transport:
                result = updates.run(SCAN)
            transport.assert_called_once_with(updates.UPDATES)
            self.assertEqual(result.coverage, "Could not check")
            self.assertIsNone(result.severity)
