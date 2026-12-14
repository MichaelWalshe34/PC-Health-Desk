"""Synthetic capacities only. All numbers passed into classify are bytes."""

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from checks import disk_space
from checks.disk_space import GIB, classify, interpret
from windows_data import Query

SCAN = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
FIXTURE = Path(__file__).parent / "fixtures" / "disks.json"


class DiskTests(unittest.TestCase):
    def test_standard_volumes_and_units(self):
        volumes = json.loads(FIXTURE.read_text(encoding="utf-8"))
        result = interpret(Query(volumes[::-1]), SCAN)
        self.assertEqual(result.coverage, "Complete")
        self.assertEqual(result.tables[0].rows, [
            ["C: (Windows)", "200.00", "180.00", "20.00", "10.00%", "Warning"],
            ["D:", "512.00", "256.00", "256.00", "50.00%", "OK"],
        ])
        self.assertEqual(len(result.findings), 1)
        self.assertIn("15% and 50 GiB", result.findings[0].interpretation)
        self.assertEqual(result.findings[0].latest, SCAN)

    def test_strict_boundaries(self):
        # Test each threshold and one byte below it, even if display rounding hides the difference.
        cases = [
            (10, 2, "Warning", "Problem"),
            (40, 10, "OK", "Warning"),
            (300, 15, "Warning", "Problem"),   # 5%
            (200, 30, "OK", "Warning"),        # 15%
            (500, 20, "Warning", "Problem"),
            (1000, 50, "OK", "Warning"),
        ]
        for total, free, at, below in cases:
            with self.subTest(total=total, free=free):
                self.assertEqual(classify(total * GIB, free * GIB)[0], at)
                self.assertEqual(classify(total * GIB, free * GIB - 1)[0], below)

    def test_low_percent_with_room_and_absolute_floors(self):
        self.assertEqual(classify(8_000 * GIB, 80 * GIB)[0], "OK")
        self.assertIn("below 10 GiB", classify(15 * GIB, 8 * GIB)[1])
        self.assertIn("below 2 GiB", classify(2 * GIB, GIB)[1])
        self.assertEqual(classify(100 * GIB, 0)[0], "Problem")

    def test_adjust_thresholds(self):
        with patch.object(disk_space, "WARNING", (15, 50, 12)):
            self.assertEqual(classify(40 * GIB, 11 * GIB)[0], "Warning")

    def test_verification_target(self):
        for capacity, target in [(232.09, "34.9"), (200, "30.0"), (1000, "50.0"), (40, "10.0")]:
            total = int(capacity * GIB)
            self.assertIn(target + " GiB", disk_space.free_space_goal(total))
            self.assertEqual(classify(total, int(float(target) * GIB))[0], "OK")
        self.assertIn("smaller", disk_space.free_space_goal(5 * GIB))

    def test_zero_and_inaccessible_keep_other_evidence(self):
        rows = [
            {"letter": "C:", "role": "Windows", "total": 100 * GIB, "free": GIB},
            {"letter": "D:", "role": "Data", "total": 0, "free": 0},
            {"letter": "E:", "role": "Data", "error": "denied"},
            {"letter": "F:", "role": "Data", "total": 1, "free": 2},
            {"letter": "G:", "role": "Data", "total": 1, "free": None},
        ]
        result = interpret(Query(rows), SCAN)
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(len(result.gaps), 4)
        self.assertEqual([f.severity for f in result.findings], ["Problem"])
        self.assertEqual(interpret(Query(rows[1:]), SCAN).coverage, "Could not check")

    def test_dedup_and_protected_roles_independent_of_size(self):
        small = {"role": "Data", "letter": "R:", "total": GIB, "free": 1}
        protected = [dict(small, role="Recovery"), dict(small, role="Reserved"),
                     dict(small, letter=None)]
        self.assertEqual(interpret(Query(protected), SCAN).coverage, "Not applicable")
        result = interpret(Query(protected + [small, small]), SCAN)
        self.assertEqual(len(result.findings), 1)
        self.assertEqual(result.findings[0].severity, "Problem")

    def test_masked_folder_and_untrusted_mount(self):
        folder = {"letter": "C:", "role": "Data", "folder": True, "total": 200 * GIB, "free": 80 * GIB}
        bad = dict(folder, letter="<script>")
        result = interpret(Query([folder, bad]), SCAN)
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(result.tables[0].rows[0][0], "C: folder 1")
        self.assertNotIn("<script>", repr(result))

    def test_query_failures(self):
        denied = interpret(Query([], "denied"), SCAN)
        self.assertEqual(denied.coverage, "Could not check")
        self.assertFalse(denied.findings)
        volumes = json.loads(FIXTURE.read_text(encoding="utf-8"))
        result = interpret(Query([{"partition_error": "denied"}] + volumes), SCAN)
        self.assertEqual(result.coverage, "Partial")
        self.assertTrue(result.findings)
        self.assertIn("Partition", result.gaps[0])
