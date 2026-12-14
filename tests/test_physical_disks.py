"""All hardware faults are synthetic. Never send commands to a real disk."""
from datetime import datetime
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import physical_disks as physical
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
ATA, USB = json.loads((Path(__file__).parent / "fixtures" / "physical_disks.json").read_text(encoding="utf-8"))


def check(*rows):
    return physical.interpret(Query(list(rows)), SCAN)


class PhysicalDiskTests(unittest.TestCase):
    def test_demo_keeps_generic_health_separate_from_smart(self):
        result = check(ATA, USB)
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(result.severity, "OK")
        self.assertEqual(result.tables[0].rows[1][-2:], ["Healthy", "Unknown"])
        self.assertEqual(result.tables[1].rows, [["Disk 0", "ID 5 = 100 · ID 9 = 96"]])
        self.assertIn("USB", str(result.notes))
        self.assertIn("NVMe", str(result.notes))
        self.assertIn("RAID", str(result.notes))
        self.assertIn("virtual", str(result.notes))

    def test_clear_ata_source(self):
        result = check(ATA)
        self.assertEqual(result.coverage, "Complete")
        self.assertEqual(result.tables[0].rows[0][-1], "No failure predicted")
        self.assertEqual(result.tables[-1].rows[0], ["Disk 0", "1680", "4%", "0", "0"])
        self.assertFalse(result.findings)

    def test_healthy_generic_status_cannot_override_driver_alarm(self):
        result = check(dict(ATA, predicted=True, read=7, write=2), USB)
        self.assertEqual(len(result.findings), 1)
        finding = result.findings[0]
        self.assertEqual(finding.component, "Disk 0")
        self.assertEqual(finding.severity, "Problem")
        self.assertEqual(finding.latest, SCAN)
        self.assertIn("backup", finding.steps[0])
        self.assertTrue(finding.reason and finding.verify and finding.alternatives)

    def test_independent_health_and_error_signals(self):
        for field, value, expected in (("health", 1, "Warning"), ("health", 2, "Problem"),
                                       ("read", 1, "Warning"), ("write", 1, "Warning")):
            result = check({**ATA, field: value})
            self.assertEqual(result.severity, expected)

    def test_denied_queries_preserve_each_device(self):
        row = dict(ATA, counter_error="denied", predict_error="denied", smart_error="denied")
        for key in ("predicted", "attributes", "wear", "hours", "read", "write"):
            del row[key]
        result = check(row, dict(USB, health=1))
        self.assertEqual(len(result.tables[0].rows), 2)
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(result.findings[0].component, "Disk 1")
        self.assertIn("administrator", str(result.gaps))

    def test_no_trustworthy_assessment(self):
        for data in (Query([]), Query([], "timeout"), Query([], "denied"), Query([{}]),
                     Query([dict(USB, health=5)])):
            result = physical.interpret(data, SCAN)
            self.assertEqual(result.coverage, "Could not check")
            self.assertIsNone(result.severity)

    def test_unknown_and_ambiguous_values_never_become_passes(self):
        row = dict(ATA, predicted=0, health=True, hours=-1, wear=101, read=-1,
                   write="7", attributes=[{"id": 9, "current": 99}] * 2)
        result = check(row)
        self.assertIsNone(result.severity)
        self.assertEqual(len(result.tables), 1)
        self.assertEqual(result.tables[0].rows[0][-2:], ["Unknown", "Unknown"])

    def test_nvme_is_not_ata_smart(self):
        result = check(dict(ATA, bus=17, predicted=None, predict_error="unmatched"))
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(result.tables[0].rows[0][1], "NVMe")
        self.assertNotIn("ID 5", str(result.tables))
        self.assertIn("4%", str(result.tables))

    def test_only_numeric_measurements_and_fixed_labels_escape_collection(self):
        bad = "<script>alert(0)</script>"
        row = {key: bad for key in ("health", "bus", "number", "size", "predicted", "read", "write",
                                     "smart_error", "counter_error", "predict_error", "serial")}
        self.assertNotIn(bad, str(check(row)))
        self.assertFalse(physical.attributes([{"id": 9, "current": bad}]))

    def test_wrapper_uses_the_fixed_query(self):
        with patch.object(physical, "query", return_value=Query([ATA])) as query:
            self.assertEqual(physical.run(SCAN), check(ATA))
            query.assert_called_once_with(physical.STORAGE)
