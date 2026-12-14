"""Only synthetic inventory enters these tests. No Windows calls are required."""

import json
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from checks.system_info import interpret
from windows_data import Query


SCAN_TIME = datetime.fromisoformat("2026-12-12T12:00:00Z")
FIXTURE = Path(__file__).parent / "fixtures" / "system.json"


# Keep redaction deterministic even on a PC or account named "Demo".
@patch.dict("os.environ", USERNAME="demo-account", COMPUTERNAME="demo-machine")
class SystemInfoTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_complete_inventory_and_multiple_graphics_adapters(self):
        result = interpret(Query(self.rows), SCAN_TIME)
        self.assertEqual(result.coverage, "Complete")
        self.assertFalse(result.gaps)
        self.assertFalse(result.findings)
        values = dict(result.tables[0].rows)
        self.assertEqual(values["Windows edition"], "Microsoft Windows 11 Pro")
        self.assertEqual(values["Display version"], "24H2")
        self.assertEqual(values["Build"], "26100")
        self.assertEqual(values["OS architecture"], "64-bit")
        self.assertEqual(values["CPU model"], "Example 8-Core Processor")
        self.assertEqual(values["Graphics adapter 1"], "Example Integrated Graphics")
        self.assertEqual(values["Graphics adapter 2"], "Example Discrete Graphics")
        self.assertEqual(values["Physical RAM reported by Windows"], "16.00 GiB")
        self.assertEqual(values["Motherboard manufacturer"], "Demo Computing")
        self.assertEqual(values["Motherboard model"], "Sample Board A")
        self.assertIn("2d 5h 15m", values["Last kernel boot"])
        self.assertIn("Fast Startup", " ".join(result.notes))

    def test_missing_or_generic_model_is_a_gap_only(self):
        for model in [None, "", "To Be Filled By O.E.M.", "Default string", "N/A", "Unknown"]:
            with self.subTest(model=model):
                self.rows[-1]["model"] = model
                result = interpret(Query(self.rows), SCAN_TIME)
                self.assertEqual(result.coverage, "Partial")
                self.assertFalse(result.findings)
                self.assertIn("Motherboard model", result.gaps[0])
                self.assertIn(["Motherboard manufacturer", "Demo Computing"], result.tables[0].rows)

    def test_denied_cim_source_preserves_others(self):
        self.rows[2] = {"source": "CPU", "error": "denied"}
        result = interpret(Query(self.rows), SCAN_TIME)
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("CPU", result.gaps[0])
        self.assertIn("admin", result.gaps[0].lower())
        self.assertIn(["Build", "26100"], result.tables[0].rows)

    def test_missing_adapter_query_preserves_processor(self):
        self.rows = [row for row in self.rows if row["source"] != "Graphics"]
        result = interpret(Query(self.rows), SCAN_TIME)
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("Graphics", result.gaps[0])
        self.assertIn("CPU model", dict(result.tables[0].rows))

    def test_identical_graphics_cards_and_private_device_text(self):
        self.rows[3]["gpu"] = self.rows[4]["gpu"]
        self.rows[-1]["model"] = "Board Ω demo-account demo-machine 192.0.2.1"
        result = interpret(Query(self.rows), SCAN_TIME)
        values = dict(result.tables[0].rows)
        self.assertEqual(values["Graphics adapter 1"], values["Graphics adapter 2"])
        self.assertIn("Board Ω", values["Motherboard model"])
        for token in ("demo-account", "demo-machine", "192.0.2.1"):
            self.assertNotIn(token, values["Motherboard model"])

    def test_future_naive_or_invalid_boot_and_invalid_ram(self):
        for boot in ["2026-12-13T12:00:00Z", "2026-12-12T08:00:00", "bad time", None]:
            with self.subTest(boot=boot):
                self.rows[0]["boot"] = boot
                self.rows[-2]["ram"] = -1
                result = interpret(Query(self.rows), SCAN_TIME)
                self.assertEqual(result.coverage, "Partial")
                values = dict(result.tables[0].rows)
                self.assertEqual(values["Last kernel boot"], "Unavailable")
                self.assertEqual(values["Physical RAM reported by Windows"], "Unavailable")

    def test_whole_query_unavailable(self):
        malformed = Query([{"source": "CPU", "error": ["invalid"]}])
        for data in [Query([]), Query([], "timeout"), Query([], "failed"), Query([{}]), malformed]:
            with self.subTest(data=data):
                result = interpret(data, SCAN_TIME)
                self.assertEqual(result.coverage, "Could not check")
                self.assertFalse(result.findings)
                self.assertTrue(result.gaps)
