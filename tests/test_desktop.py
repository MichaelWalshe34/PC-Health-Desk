"""GUI interaction tests, isolated from Windows scans and external traffic."""
from datetime import timezone, datetime
import importlib.util
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import main
from desktop.monitor import cpu_load
from tests.demo import examples, SCAN


class ScanTests(unittest.TestCase):
    def test_cpu_counter_guards(self):
        self.assertEqual(cpu_load((5, 10), (6, 14)), 75)
        for last in (None, (1, 100), (6, 10), (9, 11)):
            self.assertIsNone(cpu_load((5, 10), last))

    def test_stop_at_boundary(self):
        events = []
        called = []
        def read(stamp):
            called.append(stamp)
            return examples()[0]
        with patch.object(main, "CHECKS", [("A", read), ("B", read)]):
            result = main.collect(SCAN, progress=lambda *args: events.append(args),
                                  cancelled=lambda: bool(called))
        self.assertEqual(events, [(0, "A")])
        self.assertEqual(len(result), 1)


HAS_GUI = importlib.util.find_spec("PySide6") is not None and os.name == "nt"
if HAS_GUI:
    from desktop.window import Window, application, QMessageBox, PAGES, GROUPS, Qt, monitor
    from desktop.graphics import Chip
    from PySide6.QtTest import QTest


@unittest.skipUnless(HAS_GUI, "Requires Windows and requirements-gui.txt")
class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        for field, result in [("storage", ("C:", 42, 200)), ("ram", (50, 16)), ("counters", (100, 200))]:
            mock = patch.object(monitor, field, return_value=result)
            mock.start()
            self.addCleanup(mock.stop)
        self.window = Window()
        self.window.setAttribute(Qt.WA_DontShowOnScreen)
        self.window.show()
        self.window.motion = False
        self.addCleanup(self.window.close)
        self.addCleanup(self.window.timer.stop)

    def wait_scan(self):
        for _ in range(120):
            QTest.qWait(10)
            if not self.window.worker:
                return
        self.fail("The worker did not return")

    def test_copy_ticket_and_invalidate_on_edit(self):
        from PySide6.QtWidgets import QLineEdit, QPushButton
        w = self.window
        w.read_pair(True)
        copy = next(b for b in w.page.findChildren(QPushButton) if b.text() == "Copy ticket summary")
        with patch("desktop.window.QApplication.clipboard") as get_clipboard:
            clipboard = get_clipboard.return_value
            clipboard.text.return_value = ""
            with patch.object(QMessageBox, "warning") as warning:
                copy.click()
                warning.assert_called_once()
            clipboard.text.return_value = w.comparison[3]
            copy.click()
            clipboard.setText.assert_called_with(w.comparison[3])
            self.assertIn("copied", copy.text())
            w.page.findChild(QLineEdit).setText("different.phd.json")
            self.assertIsNone(w.comparison)
            clipboard.reset_mock()
            copy.click()
            clipboard.setText.assert_not_called()

    def test_example_restore_and_no_live_scan(self):
        w = self.window
        prior = (examples(), SCAN, 1)
        w.session = prior
        with patch.object(main, "collect") as collect:
            w.demo_btn.click()
            self.assertTrue(w.demo)
            w.start_scan()
            self.assertEqual(len(w.checks), 16)
            w.demo_btn.click()
            self.assertIs(w.session, prior)
            collect.assert_not_called()

    def test_navigation_and_compact_layout(self):
        self.assertEqual(sorted(i for _, _, group in GROUPS for i in group), list(range(16)))
        w = self.window
        w.toggle_demo()
        for width in [810, 1200]:
            w.resize(width, 680)
            for page in PAGES:
                w.links[page].click()
                QTest.qWait(12)
                self.assertEqual(w.current, page)
                self.assertEqual(w.page.horizontalScrollBar().maximum(), 0, page)
            for index in range(16):
                w.navigate("Diagnostics", index, False)
                QTest.qWait(8)
                self.assertEqual(w.page.horizontalScrollBar().maximum(), 0, str(index))

    def test_motion_and_static_mode(self):
        w = self.window
        w.motion = True
        w.navigate("Overview")
        chip = w.page.findChild(Chip)
        QTest.qWait(100)
        self.assertGreater(chip.phase, 0)
        w.motion = False
        w.navigate("Overview")
        self.assertEqual(w.page.findChild(Chip).phase, 0)

    def test_offline_default_and_progress(self):
        w = self.window
        def fake(scan, approved, progress, cancelled):
            self.assertFalse(approved)
            progress(3, "Performance sample")
            return examples()
        with patch.object(main, "collect", side_effect=fake), patch.object(QMessageBox, "question") as ask:
            w.start_scan()
            self.wait_scan()
            ask.assert_not_called()
            self.assertEqual(w.step, (3, "Performance sample"))
            self.assertEqual(len(w.checks), 16)

    def test_consent_is_single_use(self):
        w = self.window
        with patch.object(main, "collect", return_value=examples()) as collect:
            for choice in [QMessageBox.Cancel, QMessageBox.No, QMessageBox.Yes]:
                w.network = True
                with patch.object(QMessageBox, "question", return_value=choice):
                    w.start_scan()
                self.wait_scan()
                if choice == QMessageBox.Cancel:
                    collect.assert_not_called()
                else:
                    self.assertEqual(collect.call_args.kwargs["approved"], choice == QMessageBox.Yes)
                    self.assertFalse(w.network)
            w.start_scan()
            self.wait_scan()
            self.assertFalse(collect.call_args.kwargs["approved"])

    def test_stop_preserves_last_result(self):
        w = self.window
        def wait_for_stop(scan, **kwargs):
            for _ in range(80):
                if kwargs["cancelled"]():
                    break
                time.sleep(.005)
            return []
        prior = (examples(), SCAN, 1)
        w.session = prior
        with patch.object(main, "collect", side_effect=wait_for_stop):
            w.start_scan()
            w.stop_scan()
            self.wait_scan()
        self.assertIs(w.session, prior)
        self.assertIn("stopped", w.status)

    def test_synthetic_exports(self):
        w = self.window
        with tempfile.TemporaryDirectory(dir=".") as tmp, patch.object(QMessageBox, "exec"):
            w.location = tmp
            w.toggle_demo()
            self.assertFalse(list(Path(tmp).iterdir()))
            w.export()
            w.export("snapshot")
            w.read_pair(True)
            w.export("comparison")
            self.assertEqual(len(list(Path(tmp).glob("*.html"))), 2)
            for page in Path(tmp).glob("*.html"):
                self.assertIn("DEMO — simulated data", page.read_text(encoding="utf8"))
            self.assertIn('"demo": true', next(Path(tmp).glob("*.json")).read_text())

    def test_invalid_file_input(self):
        with patch.object(QMessageBox, "warning") as message:
            self.window.read_pair()
            message.assert_called_once()
            self.assertIsNone(self.window.comparison)
