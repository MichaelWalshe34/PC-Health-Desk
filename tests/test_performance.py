"""Short counter examples. No live processes are opened or changed by the tests."""
import os
import unittest
from unittest.mock import patch

from checks import performance
from tests.demo import SCAN, fixture
from windows_data import Query


def check(rows):
    return performance.interpret(Query(rows), SCAN)


def row_for(rows, kind, slot=0, phase=1):
    return next(r for r in rows if r["kind"] == kind and r["round"] == phase
                and r.get("slot", 0) == slot)


@patch.dict(os.environ, USERNAME="test-user", COMPUTERNAME="test-machine")
class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.rows = fixture("performance.json")

    def test_two_snapshots_and_top_five(self):
        result = check(self.rows[::-1])
        self.assertEqual(result.coverage, "Complete")
        self.assertFalse(result.findings)
        load, disks, cpu, memory, io = result.tables
        self.assertEqual(load.rows, [["CPU", "35.0% busy", "3.00 s"],
                                     ["RAM", "9.50 of 16.00 GiB used", "3.00 s"]])
        self.assertEqual(disks.rows[0], ["Disk 0", "18.0%", "8.000", "2.000", "10.000", "3.00 s"])
        self.assertEqual(cpu.rows[0], ["Studio", "11.25%", "3.00 s"])
        self.assertEqual(memory.rows[0], ["Browser", "963.0", "3.00 s"])
        self.assertEqual(io.rows[0], ["Editor.exe", "4.000", "1.000", "5.000", "5.00 s"])
        for table in [cpu, memory, io]:
            self.assertEqual(len(table.rows), 5)
        self.assertIn("network", str(result.notes))

    def test_reused_pid_or_exited_process(self):
        # A different start time assigns a fresh slot even if Windows reused its PID.
        for kind in ("process", "io"):
            row_for(self.rows, kind, 1)["slot"] = 1000
            self.rows.remove(row_for(self.rows, kind, 2))
        result = check(self.rows)
        self.assertNotIn("Studio", str(result.tables))
        self.assertNotIn("Browser", str(result.tables))
        self.assertEqual(len(result.tables[-1].rows), 4)

    def test_resets_are_not_rates_and_memory_survives(self):
        row_for(self.rows, "io", 3)["read"] = 0
        row_for(self.rows, "process", 2)["cpu"] = 100
        row_for(self.rows, "disk", 0)["write"] = 0
        result = check(self.rows)
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("reset", str(result.gaps))
        self.assertNotIn("Editor.exe", str(result.tables[-1]))
        self.assertNotIn("Browser", str(result.tables[2]))
        self.assertIn("Browser", str(result.tables[3]))
        self.assertEqual(len(result.tables[1].rows), 1)

    def test_denied_io_keeps_system_metrics(self):
        rows = [r for r in self.rows if r["kind"] != "io"]
        rows.append({"kind": "io", "error": "denied"})
        result = check(rows)
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("administrator", str(result.gaps))
        self.assertIn("CPU 35.0%", result.summary)
        self.assertNotIn("Top five by disk I/O", str(result.tables))

    def test_invalid_time_size_and_denominator(self):
        row_for(self.rows, "cpu")["t"] = performance.TICKS
        row_for(self.rows, "ram")["total"] = 0
        row_for(self.rows, "process", 1)["cores"] = 0
        result = check(self.rows)
        self.assertEqual(result.coverage, "Partial")
        self.assertNotIn("System load", str(result.tables))
        self.assertNotIn("Studio", str(result.tables[1]))

    def test_inconsistent_idle_or_ram_counters(self):
        row_for(self.rows, "cpu")["idle"] = 90_000_000
        row_for(self.rows, "ram")["free"] = 20 * 2**30
        self.assertNotIn("System load", str(check(self.rows).tables))

    def test_duplicate_readings_excluded(self):
        result = check(self.rows + [row_for(self.rows, "io", 3)])
        self.assertEqual(result.coverage, "Partial")
        self.assertNotIn("Editor.exe", str(result.tables[-1]))

    def test_high_load_is_not_a_diagnosis(self):
        row_for(self.rows, "cpu")["idle"] = 1_000_000
        result = check(self.rows)
        self.assertIn("100.0%", result.summary)
        self.assertIn("weak evidence", str(result.notes))
        self.assertFalse(result.findings)

    def test_untrusted_labels(self):
        for name in ("<script>", "test-user", "test-machine", r"C:\Users\private", "192.0.2.1", "x"*150):
            row_for(self.rows, "process", 1)["name"] = name
            row_for(self.rows, "io", 3)["name"] = name
            result = check(self.rows)
            self.assertNotIn(name, str(result.tables))

    def test_no_evidence(self):
        for data in [Query([]), Query([], "timeout"), Query([{"kind": []}]), Query(self.rows[:1])]:
            with patch.object(performance, "query", return_value=data):
                result = performance.run(SCAN)
            self.assertIsNone(result.severity)
            self.assertEqual(result.coverage, "Could not check")

    def test_cpu_fallback_uses_its_own_pair_only(self):
        other = [
            dict(kind="cpu_alt", round=0, t=0, kernel=0, user=0, idle=0),
            dict(kind="cpu_alt", round=1, t=30_000_000, kernel=45_000_000,
                 user=15_000_000, idle=30_000_000),
        ]
        self.assertIn("CPU 35.0%", check(self.rows + other).summary)
        self.rows.remove(row_for(self.rows, "cpu"))
        result = check(self.rows + other)
        self.assertIn("CPU 50.0% over 3.00 s", result.summary)
        self.assertIn("primary pair", str(result.gaps))
        other[1].update(kernel=0, user=0)
        self.assertNotIn("CPU ", check(self.rows + other).summary)
