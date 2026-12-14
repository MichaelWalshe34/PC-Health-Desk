"""Synthetic sensor providers. No firmware or monitor access is needed."""
from datetime import datetime
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import sensors
from windows_data import Query


SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
FIXTURE = Path(__file__).parent / "fixtures" / "sensors.json"
ZONE, TEMP, FAN = json.loads(FIXTURE.read_text(encoding="utf-8"))


def check(*rows):
    return sensors.interpret(Query(list(rows)), SCAN)


class SensorTests(unittest.TestCase):
    def test_identified_temperature_and_tachometer(self):
        result = check(ZONE, TEMP, FAN)
        self.assertEqual(result.coverage, "Complete")
        rows = result.tables[0].rows
        self.assertEqual(len(rows), 3)
        self.assertIn("Thermal zone", rows[0][0])
        self.assertNotIn("CPU", rows[0][0])
        self.assertIn("CPU Package", rows[1][0])
        self.assertEqual(rows[1][1:], ["LibreHardwareMonitor", "51.5 °C"])
        self.assertEqual(rows[2][1:], ["LibreHardwareMonitor", "1,820 RPM"])

    def test_kelvin_and_decikelvin(self):
        whole = {"source": "Windows", "kelvin": 300, "decikelvin": 0}
        tenths = {"source": "ACPI", "decikelvin": 3002}
        self.assertAlmostEqual(sensors.reading(whole)[1], 26.85)
        self.assertAlmostEqual(sensors.reading(tenths)[1], 27.05)
        result = check(tenths)
        self.assertNotIn("CPU", str(result.tables))
        self.assertIn("ACPI firmware", str(result.tables))
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("fan speed", str(result.gaps))

    def test_zero_rpm_is_not_a_failure(self):
        result = check(dict(FAN, source="OpenHardwareMonitor", value=0))
        self.assertIn("0 RPM", str(result.tables))
        self.assertFalse(result.findings)
        self.assertIn("temperature", str(result.gaps))

    def test_bad_values_and_control_targets_are_rejected(self):
        invalid = [
            {"source": "Windows", "kelvin": 0}, {"source": "ACPI", "decikelvin": 42},
            dict(FAN, kind="Control"), dict(FAN, kind="DesiredSpeed"),
            dict(FAN, value=-1), dict(FAN, value=65535), dict(FAN, value=1_000_000),
            dict(TEMP, value=3000), dict(TEMP, value=float("inf")),
            dict(TEMP, value=float("nan")), dict(TEMP, value=True),
            dict(TEMP, value="51.5"), dict(TEMP, value=None),
        ]
        for row in invalid:
            with self.subTest(row=row):
                result = check(row)
                self.assertEqual(result.coverage, "Could not check")
                self.assertIsNone(result.severity)
                self.assertFalse(result.tables)

    def test_denied_does_not_erase_valid_fan(self):
        result = check({"source": "ACPI", "error": "denied"}, FAN)
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("administrator", str(result.gaps))
        self.assertIn("ACPI", str(result.gaps))
        self.assertIn("1,820 RPM", str(result.tables))

    def test_unrecognised_source_and_raw_labels_are_never_echoed(self):
        result = check(dict(FAN, label="<script>"), dict(TEMP, source="Unknown Provider"))
        self.assertNotIn("script", str(result))
        self.assertNotIn("Unknown Provider", str(result))
        self.assertEqual(len(result.tables[0].rows), 1)
        self.assertEqual(result.coverage, "Partial")

    def test_empty_or_failed_query(self):
        for error in ("", "timeout", "unsupported", "denied", "malformed"):
            with patch.object(sensors, "query", return_value=Query([], error)):
                result = sensors.run(SCAN)
                self.assertEqual(result.coverage, "Could not check")
                self.assertIsNone(result.severity)
                self.assertFalse(result.tables)
