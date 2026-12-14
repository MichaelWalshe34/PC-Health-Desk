"""Desktop integration tests. No external requests, personal data or settings."""
from importlib.util import find_spec
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HAS_GUI = os.name == "nt" and find_spec("PySide6") is not None
if HAS_GUI:
    from desktop import graphics, releases, history
    from desktop.hardware import Hardware
    from desktop.window import Window, application, QMessageBox, Qt
    from PySide6.QtTest import QTest
    from tests.demo import examples


@unittest.skipUnless(HAS_GUI, "Requires Windows and requirements-gui.txt")
class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        self.w = Window(demo=True)
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.show()
        self.w.timer.stop()
        self.addCleanup(self.w.close)

    def tearDown(self):
        if graphics.light_mode:
            self.w.switch_theme()

    def test_older_release_and_newer_minor(self):
        for tag, expected in [("v5.0.0", ""), ("v5.10.1", "v5.10.1")]:
            body = json.dumps(dict(draft=False, prerelease=False, tag_name=tag))
            self.assertEqual(releases.parse(body), expected)

    def test_reject_unsafe_tags_and_incomplete_metadata(self):
        data = dict(draft=False, prerelease=False, tag_name="v6.0.0")
        for change in [dict(draft=True), dict(prerelease=True), dict(tag_name="https://example.org"),
                       dict(tag_name="v6.0.0-preview"), dict(tag_name="6.5")]:
            with self.assertRaises(ValueError):
                releases.parse(json.dumps(data | change))
        with self.assertRaises(ValueError):
            releases.parse("x" * (releases.LIMIT+1))

    def test_decline_does_not_query(self):
        with patch.object(releases, "Thread") as worker, patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.w.navigate("Settings")
            self.w.ask_updates(True)
            self.w.ask_updates()
            worker.assert_not_called()
            self.assertFalse(self.w.releases.repeat.isActive())

    def test_session_notification_and_stop(self):
        w = self.w
        with patch.object(releases, "fetch", return_value="v6.0.0") as fetch, patch.object(
                QMessageBox, "question", return_value=QMessageBox.Yes):
            w.navigate("Settings")
            w.ask_updates(True)
            for _ in range(20):
                QTest.qWait(25)
                if w.notified:
                    break
            self.assertEqual(w.notified, "v6.0.0")
            self.assertTrue(w.releases.repeat.isActive())
            w.ask_updates(True)
            self.assertFalse(w.releases.repeat.isActive())
            fetch.assert_called_once()

    def test_timeout_ignores_late_result(self):
        with patch.object(releases, "Thread"):
            self.w.releases.start()
            result = self.w.releases.queue
            self.w.releases.remaining = 1
            self.w.releases.poll()
            result.put("v6.0.0")
            self.assertIn("unavailable", self.w.releases.status)
            self.assertFalse(self.w.releases.available)

    def test_light_hardware_and_reduced_motion(self):
        w = self.w
        w.motion = False
        w.resize(810, 590)
        w.switch_theme()
        self.assertTrue(graphics.light_mode)
        self.assertNotEqual(graphics.theme_color(graphics.TEXT), graphics.TEXT)
        for i in [0, 1, 3, 4, 5, 6, 14]:
            w.navigate("Diagnostics", i)
            QTest.qWait(20)
            art = w.page.findChild(Hardware)
            self.assertEqual(art.phase, 0)
            self.assertFalse(art.grab().isNull())
            self.assertEqual(w.page.horizontalScrollBar().maximum(), 0)

    def test_pdf_save_is_exclusive(self):
        with tempfile.TemporaryDirectory(dir=".") as folder, patch.object(QMessageBox, "exec"):
            self.w.location = folder
            self.w.export("pdf")
            self.w.export("pdf")
            files = list(Path(folder).glob("*.pdf"))
            self.assertEqual(len(files), 2)
            self.assertTrue(all(f.read_bytes().startswith(b"%PDF-") for f in files))

    def test_history_only_after_opt_in(self):
        w = self.w
        with patch.object(history, "record") as record, patch("main.collect", return_value=examples()):
            w.toggle_demo()
            for enabled in [False, True]:
                w.history_enabled = enabled
                w.start_scan()
                for _ in range(60):
                    QTest.qWait(20)
                    if not w.worker:
                        break
                self.assertIsNone(w.worker)
                self.assertEqual(record.call_count, int(enabled))
