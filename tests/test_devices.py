"""Synthetic records only. Never change device configuration to exercise a fault."""
from datetime import datetime
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import devices
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
DATA = json.loads((Path(__file__).parent / "fixtures" / "devices.json").read_text(encoding="utf-8"))


def check(*codes):
    rows = [dict(DATA[0], code=code) for code in codes]
    return devices.interpret(Query(rows), SCAN)


class DeviceTests(unittest.TestCase):
    def test_present_and_disabled(self):
        with patch.object(devices, "query", return_value=Query(DATA)) as query:
            result = devices.run(SCAN)
        query.assert_called_once_with(devices.DEVICES)
        self.assertEqual(result.coverage, "Complete")
        self.assertEqual(result.tables[0].rows, [["Bluetooth", "1", "22", "Disabled in Windows"]])
        self.assertFalse(result.findings)
        self.assertIn("Disabled devices or drivers · 1", result.summary)

    def test_code_28_grouped_by_category(self):
        rows = [dict(row, code=28) for row in (DATA[0], DATA[0], DATA[2])]
        result = devices.interpret(Query(rows), SCAN)
        self.assertIn("Missing drivers (Code 28) · 3", result.summary)
        self.assertEqual(len(result.findings), 2)
        self.assertIn("2 affected", result.findings[0].observed)
        self.assertEqual(result.findings[0].confidence, "High")
        self.assertNotIn("update available", str(result).lower())

    def test_fault_has_evidence_without_driver_assumption(self):
        result = check(1, 10, 43, 52, 95)
        self.assertEqual(len(result.findings), 5)
        self.assertIn("Code 43", result.findings[2].observed)
        for issue in result.findings:
            self.assertTrue(all(vars(issue).values()))
            self.assertEqual(issue.latest, SCAN)
            self.assertEqual(issue.severity, "Warning")
            self.assertNotIn("Missing device driver", issue.title)

    def test_disconnected_transitional_and_disabled_are_not_failures(self):
        result = check(22, 29, 32, 45, 47, 54)
        self.assertEqual(result.severity, "OK")
        self.assertEqual(len(result.tables[0].rows), 6)

    def test_nonpresent_and_malformed_rows(self):
        bad = [dict(DATA[0], code=code) for code in (None, False, -1, "28", 0xFFFFFFFF)]
        result = devices.interpret(Query(bad + [dict(DATA[0], present=False, code=28), DATA[0]]), SCAN)
        self.assertEqual(result.coverage, "Partial")
        self.assertFalse(result.findings)
        self.assertIn("Present devices · 1.", result.summary)
        self.assertIsNone(devices.interpret(Query(bad), SCAN).severity)

    def test_no_sensitive_fields(self):
        row = dict(DATA[0], name="sensitive", category="<script>", serial="private", code=43)
        result = devices.interpret(Query([row]), SCAN)
        for word in ("script", "sensitive", "private"):
            self.assertNotIn(word, str(result))
        self.assertEqual(result.findings[0].component, "Other devices")

    def test_access_errors(self):
        result = devices.interpret(Query([], "denied"), SCAN)
        self.assertEqual(result.coverage, "Could not check")
        self.assertIsNone(result.severity)
        self.assertIn("administrator", str(result.gaps))
        partial = devices.interpret(Query([dict(DATA[0], code=10)], "timeout"), SCAN)
        self.assertEqual(partial.coverage, "Partial")
        self.assertEqual(partial.severity, "Warning")
