"""Local Defender evidence is injected. Security settings never change."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import defender
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
STATUS, PROVIDERS = json.loads(
    (Path(__file__).parent / "fixtures" / "defender.json").read_text(encoding="utf-8")
)


def check(*rows):
    return defender.interpret(Query(list(rows)), SCAN)


class DefenderTests(unittest.TestCase):
    def test_normal(self):
        result = check(STATUS, PROVIDERS)
        self.assertEqual(result.coverage, "Complete")
        self.assertEqual(result.severity, "OK")
        self.assertIn("0d 4h", result.summary)
        self.assertIn("Real-time protection · On", result.summary)

    def test_normal_off_or_outdated(self):
        for key, value in (("antivirus", False), ("realtime", False), ("outdated", True)):
            result = check({**STATUS, key: value}, PROVIDERS)
            self.assertEqual(result.severity, "Warning")
            self.assertTrue(all(vars(result.findings[0]).values()))
        combined = check(dict(STATUS, realtime=False, antivirus=False, outdated=True), PROVIDERS)
        self.assertEqual(len(combined.findings), 1)

    def test_signature_threshold(self):
        boundary = SCAN - timedelta(days=defender.REVIEW_DAYS)
        for seconds, severity in ((0, "Warning"), (1, "OK")):
            updated = (boundary + timedelta(seconds=seconds)).isoformat()
            result = check(dict(STATUS, updated=updated), PROVIDERS)
            self.assertEqual(result.severity, severity)

    def test_fallback_and_unknown_age(self):
        for days in (65535, 4294967295, -1, None, True, "0"):
            result = check(dict(STATUS, days=days, updated=None), PROVIDERS)
            self.assertIn("Signature age · Unknown", result.summary)
            self.assertEqual(result.coverage, "Partial")
            self.assertFalse(result.findings)
        result = check(dict(STATUS, days=8, updated=None), PROVIDERS)
        self.assertIn("8 days reported", result.summary)
        self.assertEqual(result.severity, "Warning")

    def test_future_and_malformed_dates(self):
        for stamp in ("2099-10-10T12:00:00Z", "2026-12-01", "1601-01-01T00:00:00Z", ["fake"]):
            result = check(dict(STATUS, updated=stamp, days=None), PROVIDERS)
            self.assertIn("invalid", str(result.gaps))
            self.assertFalse(result.findings)

    def test_passive_or_alternate_provider(self):
        for mode in ("Passive", "Passive Mode", "EDR Block Mode", "SxS Passive Mode"):
            result = check(dict(STATUS, mode=mode, realtime=False, antivirus=False), PROVIDERS)
            self.assertEqual(result.coverage, "Partial")
            self.assertIn("primary provider", str(result.gaps))
            self.assertFalse(result.findings)
            self.assertIsNone(result.severity)
            self.assertEqual(result.label, "Verify provider")
        other = check(dict(STATUS, realtime=False), dict(PROVIDERS, others=1))
        self.assertIn("Other registrations", str(other.gaps))
        self.assertFalse(other.findings)

    def test_denied_sources(self):
        result = check(STATUS, dict(PROVIDERS, error="denied"))
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("administrator", str(result.gaps))
        self.assertIn("Normal", result.summary)
        result = check(dict(STATUS, error="denied"), dict(PROVIDERS, others=1))
        self.assertIsNone(result.severity)
        self.assertEqual(result.coverage, "Could not check")
        self.assertIn(["Other antivirus registrations", "1"], result.tables[0].rows)

    def test_malicious_or_ambiguous_values(self):
        result = check(dict(STATUS, mode="<script>", realtime="False"), dict(PROVIDERS, others=-1))
        self.assertNotIn("<script>", str(result))
        self.assertFalse(result.findings)
        self.assertIn("Unknown", result.summary)
        self.assertIsNone(check(STATUS, STATUS, PROVIDERS).severity)

    def test_transport_failure(self):
        for data in [Query([]), Query([], "denied"), Query([], "timeout")]:
            with patch.object(defender, "query", return_value=data) as transport:
                result = defender.run(SCAN)
            transport.assert_called_once_with(defender.DEFENDER)
            self.assertIsNone(result.severity)
            self.assertEqual(result.coverage, "Could not check")
