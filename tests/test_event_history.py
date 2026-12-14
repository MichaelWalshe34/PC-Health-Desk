"""Grouped synthetic event headers only. No real logs are changed or opened."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import unittest
from unittest.mock import call, patch

from checks import event_history as history
from results import local_time
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")
DATA = json.loads((Path(__file__).parent / "fixtures" / "event_history.json").read_text(encoding="utf-8"))
ERROR, OLDER = DATA["application"]
WER, POWER, EARLIER_WER = DATA["system"]


def check(system=(), application=()):
    return history.interpret(Query(list(system)), Query(list(application)), SCAN)


@patch.dict("os.environ", USERNAME="test-user", COMPUTERNAME="test-host")
class EventHistoryTests(unittest.TestCase):
    def test_separate_references_and_latest_example(self):
        result = check(DATA["system"], [OLDER, ERROR])
        self.assertEqual(result.coverage, "Complete")
        self.assertFalse(result.findings)
        self.assertIn("2 records", result.summary)
        groups, linked = result.tables
        self.assertEqual(len(groups.rows), 1)
        log, provider, number, count, latest, example = groups.rows[0]
        self.assertEqual((log, provider, number, count), ("Application", "Demo Application", "123", "2"))
        self.assertEqual(latest, local_time(datetime.fromisoformat(ERROR["utc"])))
        self.assertIn("0x80070002", example)
        self.assertNotIn("0x80070005", example)
        self.assertEqual([(row[2], row[3]) for row in linked.rows], [("1001", "2"), ("41", "1")])

    def test_keys_respect_log_provider_and_id(self):
        result = check([ERROR, dict(ERROR, provider="DEMO APPLICATION"), dict(ERROR, provider="Other"),
                        dict(ERROR, id=124)], [ERROR])
        rows = result.tables[0].rows
        self.assertEqual(len(rows), 4)
        self.assertEqual([row[3] for row in rows], ["2", "1", "1", "1"])

    def test_only_exact_crash_keys_are_linked(self):
        result = check([POWER, dict(POWER, provider="Other"), dict(WER, provider="Other")], [POWER, WER])
        self.assertEqual([len(t.rows) for t in result.tables], [4, 1])
        self.assertEqual(result.tables[1].rows[0][2], "41")

    def test_no_crash_duplicate_even_when_critical_recurs(self):
        result = check([POWER, dict(POWER, utc=OLDER["utc"])])
        self.assertFalse(result.findings)
        self.assertIn("0 records", result.summary)
        self.assertEqual(len(result.tables), 1)
        self.assertIn("crash and shutdown history", result.tables[0].title)

    def test_filter_levels_and_inclusive_utc_window(self):
        cutoff = SCAN - timedelta(days=30)
        rows = [dict(ERROR, utc="2026-11-12T22:00:00+10:00"),
                dict(ERROR, utc=(cutoff - timedelta(microseconds=1)).isoformat()),
                dict(ERROR, utc=SCAN.isoformat()),
                dict(ERROR, utc=(SCAN + timedelta(microseconds=1)).isoformat())]
        rows.extend(dict(ERROR, level=level) for level in (0, 3, 4, 5))
        result = check(rows)
        self.assertEqual(result.tables[0].rows[0][3:5], ["2", local_time(SCAN)])
        self.assertEqual(result.coverage, "Complete")

    def test_critical_rule_requires_24_hours_and_both_critical(self):
        latest = dict(ERROR, utc=SCAN.isoformat(), level=1)
        day_ago = dict(ERROR, utc=(SCAN - timedelta(days=1)).isoformat(), level=1)
        burst = dict(ERROR, utc=(SCAN - timedelta(hours=23)).isoformat(), level=1)
        self.assertFalse(check([latest, burst, OLDER]).findings)
        self.assertFalse(check([latest], [day_ago]).findings)
        result = check([day_ago, latest, burst])
        self.assertEqual(len(result.findings), 1)
        item = result.findings[0]
        self.assertEqual((item.severity, item.confidence, item.latest, item.recurrence),
                         ("Warning", "Low", SCAN, 3))
        self.assertTrue(all(vars(item).values()))

    def test_examples_and_provider_names_are_untrusted(self):
        private = r"test-host test-user C:\Users\Other\private <script>123</script>"
        rows = [dict(ERROR, provider=value, message=private, task=private, version=private, code=private)
                for value in (private, "test-user source", "test-host", "192.0.2.1", "<img>")]
        result = check(rows)
        self.assertEqual(len(result.tables[0].rows), 5)
        self.assertEqual(len({row[1] for row in result.tables[0].rows}), 5)
        for token in ("test-host", "test-user", "192.0.2.1", "private", "script", "img"):
            self.assertNotIn(token, str(result))
        self.assertEqual(result.tables[0].rows[0][-1], "Error")

    def test_malformed_records_do_not_discard_real_evidence(self):
        bad = [dict(ERROR, id=True), dict(ERROR, utc=None), dict(ERROR, provider=None),
               dict(ERROR, utc="2026-12-10"), dict(ERROR, level=False), {}]
        mixed = check(bad + [ERROR])
        self.assertEqual(mixed.coverage, "Partial")
        self.assertEqual(mixed.tables[0].rows[0][3], "1")
        unusable = check(bad, bad)
        self.assertEqual(unusable.coverage, "Could not check")
        self.assertIsNone(unusable.severity)

    def test_retention_and_truncation(self):
        result = check([{"status": "oldest", "utc": ERROR["utc"]}, {"status": "truncated"}, ERROR],
                       [{"status": "retention", "error": "denied"}])
        self.assertEqual(result.coverage, "Partial")
        self.assertIn("10,000", str(result.gaps))
        self.assertIn("Oldest", str(result.gaps))
        self.assertIn("administrator", str(result.gaps))
        self.assertEqual(len(result.tables[0].rows), 1)
        self.assertIn("Empty log", str(check([{"status": "empty"}]).gaps))

    def test_no_matches_distinct_from_no_access(self):
        self.assertEqual(check().coverage, "Complete")
        result = history.interpret(Query([], "denied"), Query([], "timeout"), SCAN)
        self.assertEqual(result.coverage, "Could not check")
        self.assertIsNone(result.severity)
        self.assertNotIn("0 records", result.summary)
        self.assertIn("administrator", str(result.gaps))

    def test_each_log_has_its_own_timeout(self):
        with patch.object(history, "query", side_effect=[Query([], "timeout"), Query([ERROR])]) as query:
            result = history.run(SCAN)
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(result.tables[0].rows[0][0], "Application")
        self.assertEqual(query.call_args_list, [call(history.SYSTEM, SCAN), call(history.APPLICATION, SCAN)])
