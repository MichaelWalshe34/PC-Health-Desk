"""Sanitisation, local file constraints and meaningful changes. No live scans."""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import timedelta
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import main
from destination import save
from report import comparison_html, comparison_text, DEMO
from results import Table
import snapshots
from tests.demo import SCAN, examples, example_pair


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.earlier, self.later = example_pair()

    def test_demo_condition_clears_and_other_issue_remains(self):
        tables = snapshots.compare(self.earlier, self.later)
        self.assertIn("Resolved · Windows space rule cleared", str(tables))
        self.assertIn("Still flagged", str(tables))
        self.assertIn(["Windows free space", "20.00 GiB", "42.00 GiB"], tables[1].rows)
        for render in (comparison_text, comparison_html):
            output = render(tables, snapshots.period(self.earlier, self.later), True)
            self.assertIn(DEMO, output)
            self.assertIn("Still flagged", output)

    def test_lost_evidence_never_means_repaired(self):
        record = self.later["checks"]["Disk space"]
        for coverage in ("Could not check", "Partial", "Not applicable"):
            record.update(coverage=coverage, severity=None, metrics={})
            changes = snapshots.compare(self.earlier, self.later)
            self.assertNotIn("Resolved", str(changes))
            self.assertIn("Unconfirmed", str(changes))
            self.assertIn("Coverage changes", str(changes))

    def test_restart_markers_clear_only_with_both_read(self):
        self.earlier["checks"]["Windows Update and restart"].update(
            severity="Warning", alerts=1, metrics={"restart_flags": 2})
        self.assertIn("both markers clear", str(snapshots.compare(self.earlier, self.later)))
        self.later["checks"]["Windows Update and restart"]["metrics"] = {}
        self.assertIn("Unconfirmed", str(snapshots.compare(self.earlier, self.later)))

    def test_rolling_history_expiry(self):
        self.later["checks"]["Crash and shutdown history"].update(
            severity="OK", alerts=0, metrics={"bugchecks": 0, "restarts": 0})
        self.assertIn("history can expire", str(snapshots.compare(self.earlier, self.later)))

    def test_free_space_noise_and_severity_changes(self):
        a, b = self.earlier["checks"]["Disk space"], self.later["checks"]["Disk space"]
        b.update(deepcopy(a))
        b["metrics"]["free_mib"] += 511
        self.assertNotIn("Windows free space", str(snapshots.compare(self.earlier, self.later)))
        b["metrics"]["free_mib"] += 1
        self.assertIn("Windows free space", str(snapshots.compare(self.earlier, self.later)))
        b.update(severity="Problem")
        self.assertIn("Severity changed", str(snapshots.compare(self.earlier, self.later)))

    def test_no_private_text_or_arbitrary_metrics_saved(self):
        batch = examples()
        private = "private text <script> 192.0.2.123"
        for check in batch:
            check.summary = private
            check.gaps = [private]
            check.metrics[private] = 123
            check.tables = [Table(private, [private], [[private]])]
            for alert in check.findings:
                alert.title = private
                alert.component = private
        result = json.dumps(snapshots.capture(batch, SCAN))
        self.assertNotIn(private, result)
        self.assertNotIn("www.", result)
        self.assertNotIn("Demo Notes", result)
        self.assertNotIn("0x0000009F", result)

    def test_reject_mixed_or_wrong_order(self):
        with self.assertRaises(ValueError):
            snapshots.compare(self.later, self.earlier)
        with self.assertRaises(ValueError):
            snapshots.compare(self.later, self.later)
        self.later["demo"] = False
        with self.assertRaises(ValueError):
            snapshots.compare(self.earlier, self.later)

    def test_invalid_schemas(self):
        for key, value in (("format","bad"), ("demo", "yes"), ("utc","2026-01-01"),
                           ("checks", {}), ("user","Alice")):
            with self.assertRaises(ValueError):
                snapshots.validate(dict(self.earlier, **{key: value}))
        for key, value in (("metrics", {"command": "bad"}), ("metrics", {"space_level": 7}),
                           ("coverage","bad"), ("severity", "<script>"), ("alerts", True),
                           ("alerts", 0), ("metrics", {"free_mib": -1})):
            invalid = deepcopy(self.earlier)
            invalid["checks"]["Disk space"][key] = value
            with self.assertRaises(ValueError):
                snapshots.validate(invalid)
        with self.assertRaises(ValueError):
            json.loads('{"demo":true,"demo":false}', object_pairs_hook=snapshots.unique_fields)

    def test_prevent_nonlocal_input_and_unsafe_filenames(self):
        with patch("destination.local_drive", return_value=False), patch.object(Path, "open") as opened:
            for path in (r"\\server\share\a.phd.json", r"Z:\a.phd.json", "NUL.phd.json", "personal.txt",
                         "a.phd.json:alternate.phd.json", r"\\?\UNC\example\a.phd.json"):
                with self.assertRaises((ValueError, OSError)):
                    snapshots.load_snapshot(path)
            opened.assert_not_called()

    def test_link_and_cloud_refused(self):
        with patch.object(Path, "open") as opened:
            for cloud, flags in [(True, 0x20), (False, 0x400), (False, 0x1000)]:
                with patch.object(snapshots, "destination", return_value=(Path("."), cloud)), \
                        patch.object(snapshots, "attributes", return_value=flags):
                    with self.assertRaises(ValueError):
                        snapshots.load_snapshot("earlier.phd.json")
            opened.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows destination validation")
    def test_snapshot_files_and_offline_comparison(self):
        with tempfile.TemporaryDirectory(dir=".") as folder:
            path = Path(folder)
            old = save(path, json.dumps(self.earlier), SCAN, kind="snapshot")
            new = save(path, json.dumps(self.later), SCAN, kind="snapshot")
            self.assertNotEqual(old, new)
            self.assertEqual(snapshots.load_snapshot(str(old)), self.earlier)
            with patch.object(main, "collect") as collect, redirect_stdout(StringIO()):
                args = ["--compare", str(old), str(new)]
                self.assertEqual(main.main(args), 0)
                self.assertFalse(list(path.glob("*.html")))
                self.assertEqual(main.main(args + ["--output-dir", folder]), 0)
                self.assertEqual(main.main(args + ["--connectivity"]), 2)
                collect.assert_not_called()
            output, = path.glob("*.html")
            self.assertIn(DEMO, output.read_text(encoding="utf-8"))
            new.write_bytes(b"x" * (snapshots.LIMIT + 1))
            with self.assertRaises(ValueError):
                snapshots.load_snapshot(str(new))

    @unittest.skipUnless(os.name == "nt", "Windows CLI")
    def test_snapshot_opt_in_and_prompt(self):
        with tempfile.TemporaryDirectory(dir=".") as folder, \
                patch.object(main, "collect", return_value=examples()) as run, \
                patch("builtins.input", side_effect=["no", "YES", EOFError()]) as ask, \
                redirect_stdout(StringIO()) as stream:
            args = ["--output-dir", folder]
            self.assertEqual(main.main(["--save-snapshot"]), 2)
            run.assert_not_called()
            self.assertEqual(main.main(args), 0)
            ask.assert_not_called()
            self.assertFalse(run.call_args.kwargs["approved"])
            self.assertFalse(list(Path(folder).glob("*.phd.json")))
            for approved in (False, True, False):
                self.assertEqual(main.main(args + ["--connectivity"]), 0)
                self.assertIs(run.call_args.kwargs["approved"], approved)
            for target in main.connectivity.TARGETS:
                self.assertIn(target, stream.getvalue())
            self.assertEqual(main.main(args + ["--save-snapshot"]), 0)
            self.assertFalse(run.call_args.kwargs["approved"])
            self.assertEqual(len(list(Path(folder).glob("*.phd.json"))), 1)

    def test_new_findings_and_unchanged_followup(self):
        batch = examples()
        for check in batch:
            check.findings = []
        old = snapshots.capture(batch, SCAN)
        new = snapshots.capture(batch, SCAN + timedelta(hours=1))
        self.assertEqual(snapshots.compare(old, new), [])
        new["checks"]["Windows services"].update(alerts=1, severity="Warning")
        self.assertIn("New alert", str(snapshots.compare(old, new)))
