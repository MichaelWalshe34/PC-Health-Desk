"""Registry, folder and startup history examples injected in memory."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import startup
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
DATA = json.loads((Path(__file__).parent / "fixtures" / "startup.json").read_text(encoding="utf-8"))
ITEMS, DELAY = DATA[:-1], DATA[-1]


def check(*rows):
    return startup.interpret(Query(list(rows)), SCAN)


@patch.dict("os.environ", USERNAME="test-account", COMPUTERNAME="test-machine")
class StartupTests(unittest.TestCase):
    def test_inventory_and_history_are_separate(self):
        result = check(*DATA)
        self.assertEqual(result.coverage, "Complete")
        self.assertEqual(result.metrics, {"entries": 4})
        self.assertFalse(result.findings)
        inventory, timing = result.tables
        self.assertEqual(len(inventory.rows), 4)
        self.assertNotIn("ExampleApp.exe", str(inventory))
        self.assertEqual(timing.rows[0][1:], ["ExampleApp.exe", "2,100", "550", "Below threshold"])

    def test_no_time_data_is_not_a_low_impact_result(self):
        result = check(*ITEMS)
        self.assertIsNone(result.severity)
        self.assertIn("Could not check", result.summary)
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(len(result.tables), 1)
        self.assertEqual(result.metrics, {"entries": 4})

    def test_no_registration_is_distinct_from_no_data(self):
        empty = check(*(dict(row, entries=[]) for row in ITEMS))
        self.assertEqual(empty.metrics, {"entries": 0})
        unavailable = check()
        self.assertEqual(unavailable.coverage, "Could not check")
        self.assertFalse(unavailable.metrics)
        self.assertIsNone(unavailable.severity)

    def test_heavy_threshold_on_measured_degradation_only(self):
        threshold = startup.HEAVY_MS
        below = check(*ITEMS, dict(DELAY, total=50000, delay=threshold - 1))
        self.assertFalse(below.findings)
        heavy = check(*ITEMS, dict(DELAY, delay=threshold), dict(DELAY, delay=threshold + 1))
        self.assertEqual(len(heavy.findings), 1)
        item = heavy.findings[0]
        self.assertEqual(item.severity, "Warning")
        self.assertTrue(all(vars(item).values()))
        self.assertIn("ms degradation", item.observed)

    def test_reject_impossible_or_invalid_measurements(self):
        for changes in ({"delay": -1}, {"delay": 2101}, {"delay": False}, {"delay": 0},
                        {"total": "10000"}, {"total": 0xFFFFFFFF}, {"utc": "2026-12-01"}):
            result = check(*ITEMS, {**DELAY, **changes})
            self.assertEqual(result.coverage, "Partial")
            self.assertFalse(result.findings)
            self.assertIn("Could not check", result.summary)

    def test_inclusive_cutoff_and_future_records(self):
        cutoff = SCAN - timedelta(days=30)
        timestamps = [cutoff - timedelta(seconds=1), cutoff, SCAN, SCAN + timedelta(seconds=1)]
        result = check(*ITEMS, *(dict(DELAY, utc=d.isoformat()) for d in timestamps))
        self.assertEqual(len(result.tables[1].rows), 2)

    def test_denied_impact_keeps_inventory(self):
        result = check(*ITEMS, {"source": "impact", "error": "denied"})
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("administrator", str(result.gaps))
        self.assertEqual(result.metrics, {"entries": 4})
        self.assertIn("Could not check", result.summary)

    def test_failed_location_withholds_total_for_comparison(self):
        result = check(*ITEMS[1:], {"source": "user_run", "error": "denied"}, DELAY,
                       {"source": "impact", "truncated": True})
        self.assertFalse(result.metrics)
        self.assertIn("administrator", str(result.gaps))
        self.assertIn("50 matches", str(result.gaps))
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(len(result.tables), 2)

    def test_labels_never_reveal_paths_or_arguments(self):
        unsafe = [r"C:\Users\Alice\app.exe", "cmd.exe private", "<script>", "test-machine",
                  "test-accountUpdater", "App_0123456789abcdef", "password myvalue",
                  "192.0.2.1", "App --hidden", "x" * 100, "DOMAIN\\name", "0043212222"]
        for name in unsafe:
            result = check(dict(ITEMS[0], entries=[name]), *ITEMS[1:], dict(DELAY, name=name, delay=2000))
            self.assertNotIn(name, str(result))
            self.assertIn("[masked name]", str(result))

    def test_remote_and_cloud_folders_are_skipped(self):
        with patch("checks.startup.os.scandir") as scan, patch("destination.local_drive", return_value=False):
            for remote in (r"\\server\share", r"Z:\Startup"):
                self.assertEqual(startup.folder_entries(remote), {"error": "skipped"})
            with patch.object(startup, "destination", return_value=(Path("."), True)):
                self.assertEqual(startup.folder_entries(r"C:\Startup"), {"error": "skipped"})
            scan.assert_not_called()

    def test_only_fixed_source_is_queried(self):
        with patch.object(startup, "query", return_value=Query([], "timeout")) as transport:
            result = startup.run(SCAN)
        self.assertEqual(result.coverage, "Could not check")
        transport.assert_called_once_with(startup.STARTUP, SCAN)
        self.assertIn("GetValueNames()", startup.STARTUP)
        self.assertNotIn(".GetValue(", startup.STARTUP)
