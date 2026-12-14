"""Synthetic link states only. No network access or Wi-Fi scans."""
from datetime import datetime
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import adapters
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
WIFI, CABLE = json.loads((Path(__file__).parent / "fixtures" / "adapters.json").read_text(encoding="utf-8"))


def check(*rows):
    return adapters.interpret(Query(list(rows)), SCAN)


class AdapterTests(unittest.TestCase):
    def test_demo_wifi_and_disconnected_cable(self):
        result = check(WIFI, CABLE)
        self.assertEqual(result.coverage, "Complete")
        self.assertEqual(result.label, "Local only")
        self.assertEqual(result.tables[0].rows, [
            ["Wi-Fi 1", "Connected", "4 of 5 bars"],
            ["Ethernet 1", "Disconnected", "Not applicable"],
        ])
        self.assertFalse(result.findings)

    def test_signal_limits_and_multiple_radios(self):
        result = check(dict(WIFI, bars=0), dict(WIFI, bars=5))
        self.assertEqual(result.coverage, "Complete")
        self.assertEqual(result.tables[0].rows[0][-1], "0 of 5 bars")
        self.assertEqual(result.tables[0].rows[1], ["Wi-Fi 2", "Connected", "5 of 5 bars"])

    def test_disconnected_vs_disabled_vs_absent(self):
        self.assertIn("No visible Wi-Fi", check(CABLE).summary)
        result = check(dict(CABLE, kind="wifi", bars=3), dict(WIFI, admin=2))
        self.assertEqual(result.coverage, "Complete")
        self.assertIn("No connected Wi-Fi", result.summary)
        self.assertEqual(result.tables[0].rows[0][1:], ["Disconnected", "Not applicable"])
        self.assertEqual(result.tables[0].rows[1][1:], ["Disabled", "Not applicable"])
        self.assertFalse(result.findings)

    def test_missing_or_bad_signals_keep_link_state(self):
        for bars in (-1, 6, True, None, 3.2, "4"):
            result = check(dict(WIFI, bars=bars))
            self.assertEqual(result.coverage, "Partial")
            self.assertEqual(result.tables[0].rows[0][1:], ["Connected", "Could not check"])
            self.assertIn("signal unavailable", result.summary)

    def test_denied_signal_is_separate_from_denied_inventory(self):
        result = check(dict(WIFI, signal_error="denied"), CABLE)
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("Access denied", str(result.gaps))
        self.assertEqual(len(result.tables[0].rows), 2)
        for data in (Query([]), Query([], "denied"), Query([], "unsupported"), Query([], "timeout")):
            result = adapters.interpret(data, SCAN)
            self.assertEqual(result.coverage, "Could not check")
            self.assertIsNone(result.severity)
            self.assertTrue(result.gaps)

    def test_unknown_states_never_claim_a_link(self):
        for bad in (dict(WIFI, media=2), dict(WIFI, state=True), dict(WIFI, admin=None), {}):
            result = check(bad)
            self.assertEqual(result.coverage, "Could not check")
            self.assertIsNone(result.severity)
            self.assertNotIn("Connected links", result.summary)
            self.assertEqual(check(bad, CABLE).coverage, "Partial")

    def test_private_fields_and_untrusted_text_are_not_exported(self):
        bad = "<img> private-label 192.0.2.1"
        result = check(dict(WIFI, alias=bad, ssid=bad, address=bad), dict(CABLE, kind=bad),
                       dict(CABLE, kind=[]), dict(WIFI, signal_error=bad))
        for text in ("private-label", "192.0.2.1", "<img>"):
            self.assertNotIn(text, str(result))

    def test_fixed_query(self):
        with patch.object(adapters, "query", return_value=Query([WIFI])) as read:
            self.assertEqual(adapters.run(SCAN), check(WIFI))
        read.assert_called_once_with(adapters.ADAPTERS)
