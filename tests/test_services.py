"""Simulated service snapshots. No Windows service is started or stopped."""
from datetime import datetime
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import services
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
DATA = json.loads((Path(__file__).parent / "fixtures" / "services.json").read_text(encoding="utf-8"))


def stopped(**values):
    row = dict(DATA[0], state="Stopped", uptime=1200)
    row.update(values)
    return services.interpret(Query([row, *DATA[1:]]), SCAN)


class ServiceTests(unittest.TestCase):
    def test_demo_and_optional_absence(self):
        with patch.object(services, "query", return_value=Query(DATA)) as query:
            result = services.run(SCAN)
        query.assert_called_once_with(services.SERVICES, SCAN)
        self.assertEqual(result.coverage, "Complete")
        self.assertFalse(result.findings)
        self.assertEqual(len(result.tables[0].rows), len(DATA))
        self.assertIn("Optional feature", str(result.tables))
        self.assertIn("Manual · trigger", str(result.tables))

    def test_grace_period_boundaries(self):
        for delayed, boundary in ((False, 300), (True, 600)):
            self.assertFalse(stopped(delayed=delayed, uptime=boundary-1).findings)
            result = stopped(delayed=delayed, uptime=boundary, exit=1067)
            self.assertEqual(result.severity, "Warning")
            finding = result.findings[0]
            self.assertTrue(all(vars(finding).values()))
            self.assertIn("1067", finding.observed)
            self.assertIn("No trigger", finding.interpretation)
            self.assertEqual(finding.latest, SCAN)

    def test_no_fault_from_stopped_or_transition_alone(self):
        for values in ({"mode": "Manual"}, {"trigger": True}, {"state": "Start Pending"},
                       {"state": "Paused"}, {"state": "Running", "exit": 1067}):
            self.assertFalse(stopped(**values).findings)

    def test_disabled_core_is_reviewed_not_changed(self):
        result = stopped(mode="Disabled", trigger=True)
        self.assertEqual(result.severity, "Warning")
        self.assertIn("policy", result.findings[0].interpretation)

    def test_ambiguous_timing_or_trigger_reduces_coverage(self):
        for values in ({"trigger": None, "trigger_error": "denied"}, {"delayed": None},
                       {"uptime": -1}, {"uptime": None}, {"uptime": True}):
            result = stopped(**values)
            self.assertEqual(result.coverage, "Partial")
            self.assertFalse(result.findings)
        self.assertIn("administrator", str(stopped(trigger=None, trigger_error="denied").gaps))

    def test_missing_core_or_duplicate_preserves_others(self):
        for rows in (DATA[1:], [*DATA, DATA[0]]):
            result = services.interpret(Query(rows), SCAN)
            self.assertEqual(result.coverage, "Partial")
            self.assertIn("RpcSs", str(result.gaps))
            self.assertFalse(result.findings)
            self.assertEqual(len(result.tables[0].rows), len(DATA)-1)

    def test_unknown_data_never_exposed_or_marked_ok(self):
        for field in ("name", "state", "mode"):
            result = services.interpret(Query([{**DATA[0], field: "<script>"}]), SCAN)
            self.assertIsNone(result.severity)
            self.assertNotIn("<script>", str(result))
        self.assertNotIn("<script>", str(stopped(exit="<script>")))

    def test_inventory_error_and_empty(self):
        for data in (Query([]), Query([], "denied"), Query([], "timeout")):
            result = services.interpret(data, SCAN)
            self.assertEqual(result.coverage, "Could not check")
            self.assertIsNone(result.severity)
            self.assertTrue(result.gaps)
