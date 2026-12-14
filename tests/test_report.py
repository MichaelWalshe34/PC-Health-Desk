"""Exercise failure paths without modifying real volumes, logs or permissions."""
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import timedelta
from io import StringIO
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import destination
import main
from report import DEMO, EMPTY, html_report, terminal
from results import Check, Table, ranked, redact
from tests.demo import SCAN, examples
import windows_data
from windows_data import Query, decode


class ReportTests(unittest.TestCase):
    def test_demo_both_views(self):
        data = examples()
        for render in (html_report, terminal):
            text = render(data, SCAN, 1.5, demo=True)
            self.assertIn(DEMO, text)
            self.assertLess(text.index("Repeated Windows"), text.index("Low free space"))
            self.assertIn("0x0000009F", text)
            self.assertIn("14 of 16 complete · 2 partial", text)
            self.assertIn("Physical disk health", text)
            self.assertIn("Current integrity is unknown", text)
            self.assertIn("Verify", text)
        page = html_report(data, SCAN, 1.5, demo=True)
        for marker in ("@media print", 'charset="utf-8"', "default-src 'none'", "<ol>"):
            self.assertIn(marker, page)
        for marker in ("<script", "http:", "https:", "src="):
            self.assertNotIn(marker, page)
        self.assertEqual(page.count('href="#check-'), 16)
        self.assertNotIn("href=", page.replace('href="#check-', ""))

    def test_priority(self):
        sample = ranked(examples())[1]
        older = replace(sample, latest=SCAN-timedelta(days=1))
        more = replace(older, recurrence=2)
        weak = replace(more, confidence="Low", recurrence=10)
        problem = replace(weak, severity="Problem")
        checks = [Check("Order", "", "Complete", [older, weak, sample, problem, more])]
        self.assertEqual(ranked(checks), [problem, more, sample, older, weak])

    def test_required_fields_across_issue_types(self):
        from checks import battery, crash_events, disk_space, physical_disks
        from tests.demo import fixture
        history = fixture("crashes.json")
        checks = examples()
        for row in history["events"] + [dict(history["events"][0], code=None)]:
            checks.append(crash_events.interpret(Query([row]), Query([]), SCAN))
        checks.append(crash_events.interpret(Query([]), Query(history["dumps"]), SCAN))
        critical = dict(fixture("disks.json")[0], free=1)
        checks.append(disk_space.interpret(Query([critical]), SCAN))
        pack = fixture("battery.json")
        pack[2]["value"] = 37_000
        checks.append(battery.interpret(Query(pack), SCAN))
        disk = fixture("physical_disks.json")[0]
        checks.append(physical_disks.interpret(Query([dict(disk, predicted=True)]), SCAN))
        checks.append(physical_disks.interpret(Query([dict(disk, health=1)]), SCAN))
        self.assertEqual(len(ranked(checks)), 11)
        for finding in ranked(checks):
            self.assertIn(finding.severity, ("Warning", "Problem"))
            self.assertIn(finding.confidence, ("Low", "Medium", "High"))
            self.assertGreaterEqual(len(finding.steps), 1)
            for field, value in vars(finding).items():
                self.assertTrue(value, field)

    def test_unknown_has_no_severity(self):
        for status in ("Could not check", "Not applicable"):
            result = Check("Unreadable", "No result", status)
            self.assertIsNone(result.severity)
            for render in (html_report, terminal):
                text = render([result], SCAN, 0)
                self.assertIn(EMPTY, text)
                self.assertIn(status, text)
                self.assertIn("1 skipped", text)
                self.assertNotIn(">OK<", text)
                self.assertNotIn("[OK", text)

    def test_untrusted_text_and_unicode(self):
        bad = """München 東京 <script>alert("x")</script> & '"""
        finding = replace(ranked(examples())[0], title=bad, steps=[bad], verify=bad)
        result = Check(bad, bad, "Partial", [finding], [bad], [Table(bad, [bad], [[bad]])], [bad])
        text = html_report([result], SCAN, 0)
        self.assertNotIn("<script", text)
        self.assertGreaterEqual(text.count("München 東京 &lt;script&gt;"), 10)
        self.assertIn("&amp; &#x27;", text)
        self.assertIn("&quot;", text)

    def test_privacy_both_views(self):
        secret = (r"LAB-TERMINAL demo-user demo@example.invalid 192.0.2.34 2001:db8::123 "
                  r"DOMAIN\alice C:\Users\Other Name\personal")
        result = Check(secret, secret, "Partial", gaps=[secret], tables=[Table(secret, [secret], [[secret]])])
        with patch.dict(os.environ, USERNAME="demo-user", COMPUTERNAME="LAB-TERMINAL"):
            for render in (html_report, terminal):
                text = render([result], SCAN, 0)
                for item in ("demo-user", "LAB-TERMINAL", "example.invalid", "192.0.", "db8",
                             "alice", "Other Name", "personal"):
                    self.assertNotIn(item, text)
            self.assertNotIn("secretvalue", redact("Password=secretvalue"))
            self.assertNotIn("\x1b", redact("\x1b[2J"))
            self.assertNotIn("private", redact(r"\\server\private"))

    def test_collision_and_utf8(self):
        with tempfile.TemporaryDirectory(dir=".") as folder:
            first = destination.save(Path(folder), "測試", SCAN)
            second = destination.save(Path(folder), "Second", SCAN)
            self.assertNotEqual(first, second)
            self.assertEqual(first.read_bytes(), "測試".encode())
            self.assertEqual(second.read_text(encoding="utf-8"), "Second")

    def test_reject_remote_before_touching_files(self):
        with patch.object(destination, "attributes") as probe, \
                patch.object(destination, "local_drive", return_value=False) as local:
            for path in (r"\\server\share", r"\\?\UNC\server\share", r"Z:folder", "//host/files"):
                with self.assertRaises(destination.DestinationError):
                    destination.destination(path)
            local.assert_not_called()
            with patch.object(destination, "desktop", return_value=r"Z:\Desktop"):
                with self.assertRaises(destination.DestinationError):
                    destination.destination(None)
            local.assert_called_once_with("Z:")
            probe.assert_not_called()

    def test_no_follow_redirecting_ancestor(self):
        with patch.object(destination, "local_drive", return_value=True), \
                patch.object(destination, "attributes", return_value=0x410) as probe:
            with self.assertRaises(destination.DestinationError):
                destination.destination(r"C:\link\child")
            probe.assert_called_once_with(r"C:\link")

    def test_cloud_warning_and_missing_directory(self):
        with patch.object(destination, "local_drive", return_value=True), \
                patch.object(destination, "desktop", return_value=r"C:\OneDrive\Desktop"), \
                patch.object(destination, "attributes", return_value=0x10) as probe:
            self.assertTrue(destination.destination(None)[1])
            probe.return_value = 0xFFFFFFFF
            with self.assertRaises(destination.DestinationError):
                destination.destination(r"C:\absent")

    @unittest.skipUnless(os.name == "nt", "Windows CLI")
    def test_unwritable_preserves_terminal_and_recovery(self):
        stream = StringIO()
        with patch.object(main, "collect", return_value=examples()), \
                patch.object(main, "destination", return_value=(Path("."), False)), \
                patch.object(Path, "open", side_effect=PermissionError("private detail")), \
                redirect_stdout(stream):
            self.assertEqual(main.main(["--output-dir", "."]), 1)
        text = stream.getvalue()
        self.assertLess(text.index("Most likely issues"), text.index("Could not save"))
        self.assertIn("--output-dir", text)
        self.assertNotIn("private detail", text)
        self.assertNotIn("Saved ·", text)


class TransportTests(unittest.TestCase):
    def test_json_shapes(self):
        for data in (b"", b"bad", b"\xff", b"null", b"{}", b'{"rows":[null],"error":""}',
                     b'{"rows":[],"error":"raw message"}'):
            self.assertEqual(decode(data).error, "malformed")
        for rows in ("[]", "[{}]", "[{},{}]"):
            self.assertFalse(decode(('{"rows":'+rows+',"error":""}').encode()).error)

    @unittest.skipUnless(os.name == "nt", "Windows transport")
    def test_failures_do_not_cancel_other_checks(self):
        timeout = subprocess.TimeoutExpired("PowerShell", 25)
        malformed = subprocess.CompletedProcess([], 0, stdout=b"{")
        empty = subprocess.CompletedProcess([], 0, stdout=b'{"rows":[],"error":""}')
        with patch("windows_data.subprocess.run", side_effect=[timeout, malformed] + [empty] * 16) as run:
            checks = main.collect(SCAN)
        self.assertEqual(run.call_count, 18)
        self.assertEqual([c.coverage for c in checks[:3]], ["Could not check", "Could not check", "Complete"])
        self.assertEqual([c.coverage for c in checks[3:7]], ["Could not check"] * 4)
        self.assertEqual(checks[7].coverage, "Complete")
        self.assertEqual([c.coverage for c in checks[8:15]], ["Could not check"] * 7)
        self.assertEqual(checks[15].coverage, "Not applicable")
        self.assertNotIn("Unexpected check error", str(checks))
        self.assertIn("timed out", str(checks[0].gaps))
        self.assertIn("unexpected format", str(checks[1].gaps))
        for call in run.call_args_list:
            self.assertEqual(call.kwargs["timeout"], windows_data.TIMEOUT)
            self.assertFalse(call.kwargs.get("shell"))
            self.assertIn("-NonInteractive", call.args[0])

    def test_unexpected_exception_isolated(self):
        broken = Mock(side_effect=ValueError("private detail"))
        working = Mock(return_value=examples()[1])
        with patch.object(main, "CHECKS", [("First", broken), ("Second", working)]):
            checks = main.collect(SCAN)
        working.assert_called_once_with(SCAN)
        self.assertIsNone(checks[0].severity)
        self.assertNotIn("private detail", str(checks))
        self.assertEqual(checks[1].severity, "Warning")
