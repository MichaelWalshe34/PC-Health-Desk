"""Synthetic event and dump records only. No OS queries or real log changes."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from checks import crash_events as crash
from results import local_time
from windows_data import Query

NOW = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
FIXTURE = Path(__file__).parent / "fixtures" / "crashes.json"
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))
BUGCHECK, RESTART, EARLIER = DATA["events"]
DUMP = DATA["dumps"][0]


def check(events=(), dumps=()):
    return crash.interpret(Query(list(events)), Query(list(dumps)), NOW)


class TestCrashHistory(unittest.TestCase):
    def test_empty_sources(self):
        result = check([], [{"status": "empty"}])
        self.assertEqual(result.coverage, "Complete")
        self.assertEqual(result.severity, "OK")
        self.assertIn("no .dmp files", " ".join(result.notes))
        self.assertIn("readable sources", " ".join(result.notes))

    def test_power_records_only_describe_shutdown(self):
        for events in ([RESTART], [RESTART, {**RESTART, "utc": EARLIER["utc"]}]):
            result = check(events)
            self.assertEqual(result.severity, "Warning")
            self.assertEqual(result.findings[0].confidence, "Low")
            self.assertEqual(result.findings[0].recurrence, len(events))

    def test_one_verified_stop_error(self):
        result = check([BUGCHECK])
        self.assertEqual(result.severity, "Warning")
        self.assertIn("0x0000009F", result.findings[0].observed)

    def test_repeated_verified_stop_errors_and_overlap(self):
        result = check(DATA["events"], DATA["dumps"])
        self.assertEqual(result.severity, "Problem")
        self.assertEqual(len(result.findings), 1)
        self.assertEqual(result.findings[0].recurrence, 2)
        self.assertEqual(len(result.tables[0].rows), 4)
        self.assertIn("262,144 bytes", str(result.tables))
        self.assertIn("overlap", " ".join(result.notes))

    def test_reject_unrelated_providers_and_event_numbers(self):
        result = check([{**BUGCHECK, "provider": "Other"}, {**BUGCHECK, "id": 41},
                        {**RESTART, "provider": "Other"}])
        self.assertEqual(result.findings, [])
        self.assertEqual(result.tables, [])

    def test_unknown_code_is_never_a_verified_recurrence(self):
        for code in (None, "0x0", "0x123456789", "<script>", "0x1 extra", 1234):
            result = check([BUGCHECK, {**EARLIER, "code": code}])
            self.assertEqual(result.coverage, "Partial")
            self.assertEqual(result.severity, "Warning")
            self.assertIn("unknown stop code", str(result.tables))
            self.assertNotIn("<script>", str(result))

    def test_unverified_system_error_is_not_a_clean_history(self):
        result = check([{"status": "denied"}, {**BUGCHECK, "code": None}])
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(result.severity, "Warning")
        self.assertEqual(result.findings[0].confidence, "Low")
        self.assertIn("Verified bugchecks · 0", result.summary)
        self.assertIn("administrator", str(result.gaps))

    def test_inclusive_cutoff_with_offset_and_future_filter(self):
        cutoff = NOW - timedelta(days=30)
        result = check([
            {**BUGCHECK, "utc": (cutoff - timedelta(microseconds=1)).isoformat()},
            {**BUGCHECK, "utc": "2026-11-12T22:00:00+10:00"},
            {**BUGCHECK, "utc": (NOW + timedelta(seconds=1)).isoformat()},
        ], [{**DUMP, "utc": NOW.isoformat()}, {**DUMP, "utc": "2026-11-12T11:59:59Z"}])
        self.assertEqual(result.findings[0].latest, cutoff)
        self.assertEqual(result.findings[0].recurrence, 1)
        self.assertIn(local_time(cutoff), result.findings[0].observed)
        self.assertRegex(local_time(cutoff), r"[+-]\d\d:\d\d$")
        self.assertEqual(len(result.tables[0].rows), 2)

    def test_dump_only_and_safe_names(self):
        result = check([], [{**DUMP, "name": "unsafe <script>.dmp"}])
        self.assertEqual(result.severity, "Warning")
        self.assertIn("redacted.dmp", str(result.tables))
        self.assertNotIn("unsafe", str(result))
        self.assertEqual(result.findings[0].confidence, "Low")

    def test_missing_denied_and_failed_folder_keep_real_findings(self):
        messages = set()
        for reason in ("missing", "denied", "failed"):
            result = crash.interpret(Query([RESTART]), Query([], reason), NOW)
            self.assertEqual(result.coverage, "Partial")
            self.assertEqual(result.severity, "Warning")
            self.assertIn("Minidumps · unavailable", result.summary)
            messages.add(result.gaps[0])
        self.assertEqual(len(messages), 3)

    def test_independent_queries_despite_timeout(self):
        with patch.object(crash, "query", side_effect=[Query([], "timeout"), Query([DUMP])]) as run:
            result = crash.run(NOW)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(result.severity, "Warning")
        self.assertIn("Restarts · unavailable", result.summary)

    def test_no_usable_source(self):
        for events in (Query([], "denied"), Query([], "malformed"),
                       Query([{**RESTART, "utc": None}]), Query([{"utc": "2026-12-11"}])):
            result = crash.interpret(events, Query([], "denied"), NOW)
            self.assertEqual(result.coverage, "Could not check")
            self.assertIsNone(result.severity)
            self.assertNotIn("Nothing matching", str(result))

    def test_retention_truncation_and_link_limits(self):
        result = check([{"status": "oldest", "utc": EARLIER["utc"]}, RESTART,
                        {"status": "truncated"}], [{"status": "link"}])
        self.assertEqual(result.coverage, "Partial")
        self.assertEqual(len(result.gaps), 3)
        self.assertIn("500", str(result.gaps))
        self.assertEqual(result.severity, "Warning")


if __name__ == "__main__":
    unittest.main()
