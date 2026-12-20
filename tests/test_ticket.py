"""Ticket summaries derived from fictional snapshots only."""
from copy import deepcopy
import unittest

import snapshots
from tests.demo import example_pair


class TicketSummaryTests(unittest.TestCase):
    def setUp(self):
        self.earlier, self.later = example_pair()

    def test_demo_pair_fictional_label_disk_change_and_bugcheck_caution(self):
        text = snapshots.comparison_details(self.earlier, self.later)[3]
        self.assertIn("DEMO", text)
        self.assertIn("20.00 GiB → 42.00 GiB", text)
        self.assertIn("30 days: 2 → 2", text)
        self.assertIn("cannot establish recurrence", text)
        self.assertIn("Still flagged", text)
        self.assertIn("Physical disk health: Partial", text)
        self.earlier["demo"] = self.later["demo"] = False
        self.assertNotIn("DEMO", snapshots.comparison_details(self.earlier, self.later)[3])

    def test_rejects_invalid_order_and_mismatched_snapshots(self):
        with self.assertRaises(ValueError):
            snapshots.comparison_details(self.later, self.earlier)
        with self.assertRaises(ValueError):
            snapshots.comparison_details(self.later, self.later)

        mixed = deepcopy(self.later)
        mixed["demo"] = False
        with self.assertRaises(ValueError):
            snapshots.comparison_details(self.earlier, mixed)

    def test_missing_coverage_reported_honestly(self):
        for coverage in ("Could not check", "Partial", "Not applicable"):
            with self.subTest(coverage=coverage):
                later = deepcopy(self.later)
                later["checks"]["Disk space"].update(
                    coverage=coverage, severity=None, alerts=0, metrics={})
                text = snapshots.comparison_details(self.earlier, later)[3]
                self.assertIn("Unconfirmed", text)
                self.assertIn(coverage, text)
                self.assertNotIn("Resolved", text)
