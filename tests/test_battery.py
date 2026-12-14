"""Only synthetic inputs. No battery discharge or hardware changes."""
from datetime import datetime
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import battery
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
FIXTURE = Path(__file__).parent / "fixtures" / "battery.json"
INVENTORY, DESIGN, FULL, CYCLES = json.loads(FIXTURE.read_text(encoding="utf-8"))


def check(*rows):
    return battery.interpret(Query(list(rows)), SCAN)


class BatteryTests(unittest.TestCase):
    def test_demo(self):
        result = check(INVENTORY, DESIGN, FULL, CYCLES)
        self.assertEqual(result.coverage, "Complete")
        self.assertEqual(result.severity, "OK")
        self.assertEqual(result.tables[0].rows, [["Battery 1", "60,000 mWh", "55,200 mWh", "8.0%", "118"]])

    def test_pack_numbers_survive_unordered_input(self):
        result = check(dict(INVENTORY, count=2), dict(FULL, slot=2, value=25000),
                       DESIGN, CYCLES, dict(DESIGN, slot=2, value=50000),
                       FULL, dict(CYCLES, slot=2, value=900))
        self.assertEqual(result.coverage, "Complete")
        self.assertEqual(result.tables[0].rows[0][-2:], ["8.0%", "118"])
        self.assertEqual(result.tables[0].rows[1][-2:], ["50.0%", "900"])
        self.assertEqual(len(result.findings), 1)
        finding = result.findings[0]
        self.assertEqual(finding.component, "Battery 2")
        self.assertEqual(finding.latest, SCAN)
        self.assertTrue(all(vars(finding).values()))

    def test_threshold_uses_unrounded_values(self):
        for full, severity in [(48001, "OK"), (48000, "Warning"), (47999, "Warning")]:
            result = check(INVENTORY, DESIGN, dict(FULL, value=full), CYCLES)
            self.assertEqual(result.severity, severity)

    def test_unmatched_and_duplicate_rows(self):
        result = check(INVENTORY, DESIGN, dict(FULL, slot=2), CYCLES)
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(len(result.tables[0].rows), 2)
        self.assertFalse(result.findings)
        self.assertIn("counts differ", str(result.gaps))
        duplicate = check(INVENTORY, DESIGN, FULL, dict(FULL, value=1), CYCLES)
        self.assertEqual(duplicate.tables[0].rows[0][3], "Unavailable")
        self.assertIn("Duplicate", str(duplicate.gaps))
        self.assertFalse(duplicate.findings)

    def test_design_or_full_invalid_or_exceeds_design(self):
        for invalid in (0, -1, 0xFFFFFFFF, None, "1", 2.5, True):
            for design, full in [(dict(DESIGN, value=invalid), FULL), (DESIGN, dict(FULL, value=invalid))]:
                result = check(INVENTORY, design, full, CYCLES)
                self.assertEqual(result.coverage, "Partial")
                self.assertEqual(result.tables[0].rows[0][3], "Unavailable")
                self.assertFalse(result.findings)
        over = check(INVENTORY, DESIGN, dict(FULL, value=61000), CYCLES)
        self.assertIn("exceeds design", str(over.gaps))
        self.assertEqual(over.tables[0].rows[0][3], "Unavailable")

    def test_units_are_required_for_wear(self):
        for flags, text in [(0xC0000000, "relative units"), (None, "unit unknown"),
                            (True, "unit unknown"), (0xFFFFFFFF, "unit unknown")]:
            result = check(INVENTORY, dict(DESIGN, flags=flags), dict(FULL, value=1), CYCLES)
            self.assertEqual(result.coverage, "Partial")
            self.assertIn(text, result.tables[0].rows[0][2])
            self.assertEqual(result.tables[0].rows[0][3], "Unavailable")
            self.assertFalse(result.findings)

    def test_missing_and_zero_cycles(self):
        for value, expected in [(0, "0 (unconfirmed)"), (None, "Unavailable"),
                                (0xFFFFFFFF, "Unavailable"), (False, "Unavailable")]:
            result = check(INVENTORY, DESIGN, FULL, dict(CYCLES, value=value))
            self.assertEqual(result.coverage, "Partial")
            self.assertEqual(result.tables[0].rows[0][-2:], ["8.0%", expected])

    def test_missing_portable_telemetry_vs_confirmed_desktop(self):
        desktop = dict(INVENTORY, desktop=True, count=0)
        result = check(desktop)
        self.assertEqual(result.coverage, "Not applicable")
        self.assertIsNone(result.severity)
        for data in [[], [INVENTORY], [dict(INVENTORY, count=0)],
                     [dict(INVENTORY, error="denied")], [dict(DESIGN, value=0)]]:
            result = check(*data)
            self.assertEqual(result.coverage, "Could not check")
            self.assertIsNone(result.severity)

    def test_denial_preserves_capacity_finding(self):
        result = check(INVENTORY, DESIGN, dict(FULL, value=30000), {"source": "cycles", "error": "denied"})
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(result.severity, "Warning")
        self.assertIn("administrator", str(result.gaps))
        self.assertIn("Cycle count", str(result.gaps))

    def test_fallback_is_independent(self):
        backup = {"source": "fallback", "design": 50000, "full": 25000}
        fallback = check(INVENTORY, backup, {"source": "design", "error": "unsupported"})
        self.assertEqual(fallback.tables[0].rows[0][3], "50.0%")
        self.assertEqual(fallback.coverage, "Partial")
        self.assertIn("Win32_Battery", str(fallback.gaps))
        self.assertFalse(check(INVENTORY, backup, DESIGN, FULL, CYCLES).findings)

    def test_no_untrusted_source_or_identity_in_report(self):
        result = check(INVENTORY, {"source": "<script>alert(1)</script>"}, dict(DESIGN, slot="private"),
                       dict(FULL, value="<script>"), {"source": ["other"]})
        self.assertNotIn("<script>", repr(result))
        self.assertNotIn("private", repr(result))
        self.assertEqual(result.coverage, "Could not check")

    def test_query_failure(self):
        with patch.object(battery, "query", return_value=Query([], "timeout")):
            result = battery.run(SCAN)
        self.assertEqual(result.coverage, "Could not check")
        self.assertIn("timed out", str(result.gaps))
        self.assertIsNone(result.severity)
