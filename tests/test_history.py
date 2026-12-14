"""History stays local, bounded and opt-in. All snapshots here are synthetic."""
from datetime import timedelta
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from tests.demo import examples, example_pair, SCAN

HAS_GUI = os.name == "nt" and importlib.util.find_spec("PySide6") is not None
if HAS_GUI:
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QComboBox, QMainWindow, QPushButton
    from desktop import history
    from desktop.window import application
    from desktop.widgets import box, scroll


@unittest.skipUnless(HAS_GUI, "Requires Windows and requirements-gui.txt")
class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).absolute()
        env = patch.dict(os.environ, LOCALAPPDATA=str(self.folder))
        env.start()
        self.addCleanup(env.stop)
        self.w = QMainWindow()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.demo = False
        self.w.session = examples(), SCAN, 10
        self.w.navigate = Mock()
        history.setup(self.w)
        self.addCleanup(self.w.close)

    def show(self):
        frame, body = box(pad=20)
        history.page(self.w, body)
        area = scroll(frame)
        self.w.setCentralWidget(area)
        self.w.resize(588, 700)
        self.w.show()
        QTest.qWait(20)
        self.assertEqual(area.horizontalScrollBar().maximum(), 0)
        return area

    def click(self, panel, caption):
        item = next(b for b in panel.findChildren(QPushButton) if b.text().strip() == caption)
        item.click()
        return item

    def test_explicit_session_only(self):
        with patch.object(history, "directory") as folder:
            panel = self.show()
            history.record(self.w)
            folder.assert_not_called()
            self.click(panel, "Enable for this session")
        self.assertTrue(self.w.history_enabled)
        history.record(self.w)
        self.click(self.show(), "Turn off")
        self.assertFalse(self.w.history_enabled)
        history.setup(self.w)
        self.assertFalse(self.w.history_enabled)
        self.assertEqual(len(list(self.folder.rglob("*.phd.json"))), 1)

    def test_demo_never_touches_history(self):
        self.w.history_enabled = self.w.demo = True
        with patch.object(history, "directory") as folder:
            history.record(self.w)
            panel = self.show()
            self.click(panel, "Compare")
            self.assertTrue(self.w.comparison[2])
            self.w.navigate.assert_called_once_with("Compare")
            folder.assert_not_called()
        self.assertFalse(list(self.folder.iterdir()))

    def test_no_personal_text_or_duplicate_timestamps(self):
        self.w.history_enabled = True
        self.w.session[0][0].summary = "private note"
        history.record(self.w)
        history.record(self.w)
        path, = self.folder.rglob("*.phd.json")
        data = path.read_text(encoding="utf8")
        self.assertNotIn("private note", data)
        self.assertNotIn("www.", data)
        self.assertFalse(json.loads(data)["demo"])

    def test_limit_never_deletes_or_overwrites(self):
        self.w.history_enabled = True
        history.record(self.w)
        path, = self.folder.rglob("*.phd.json")
        before = path.read_bytes()
        self.w.session = examples(), SCAN + timedelta(days=1), 11
        with patch.object(history, "CAPACITY", 1):
            history.record(self.w)
        self.assertIn("full", self.w.status)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(list(self.folder.rglob("*.phd.json"))), 1)

    def test_invalid_demo_and_duplicate_files_skipped(self):
        self.w.history_enabled = True
        history.record(self.w)
        path, = self.folder.rglob("*.phd.json")
        for suffix, content in (("invalid", "{"), ("demo", json.dumps(example_pair()[1])),
                                ("duplicate", path.read_text(encoding="utf8"))):
            (path.parent / f"PC-Health-Desk_{suffix}.phd.json").write_text(content, encoding="utf8")
        rows, skipped = history.load(path.parent)
        self.assertEqual((len(rows), skipped), (1, 3))

    def test_storage_refusal_preserves_results(self):
        self.w.history_enabled = True
        initial = self.w.session
        for path in ("", r"\\network\share", str(self.folder / "OneDrive")):
            with patch.dict(os.environ, LOCALAPPDATA=path):
                with patch.object(history, "save") as save:
                    history.record(self.w)
                    save.assert_not_called()
            self.assertIn("could not save", self.w.status)
            self.assertIs(initial, self.w.session)

    def test_interactive_measurements_and_missing_data(self):
        self.w.demo = True
        panel = self.show()
        graph = panel.findChild(history.Trend)
        controls = {item.accessibleName(): item for item in panel.findChildren(QComboBox)}
        self.assertEqual((graph.values[0], graph.values[-1]), (20, 42))
        QTest.mouseClick(graph, Qt.LeftButton, pos=QPoint(58, 40))
        self.assertEqual(controls["Selected scan"].currentIndex(), 0)
        controls["Measurement"].setCurrentText("Findings")
        self.assertEqual((graph.values[0], graph.values[-1]), (2, 1))
        item = example_pair()[0]
        item["checks"]["Disk space"]["metrics"] = {}
        self.assertIsNone(history.reading(item, "Windows free space"))
        graph.values = [None] * 8
        self.assertFalse(graph.grab().isNull())

    def test_compare_sorted_real_snapshots(self):
        self.w.history_enabled = True
        history.record(self.w)
        self.w.session = examples(), SCAN - timedelta(hours=1), 10
        history.record(self.w)
        panel = self.show()
        controls = {item.accessibleName(): item for item in panel.findChildren(QComboBox)}
        controls["First visit"].setCurrentIndex(1)
        self.assertFalse(self.click(panel, "Compare").isEnabled())
        self.w.navigate.assert_not_called()
        controls["Second visit"].setCurrentIndex(0)
        self.click(panel, "Compare")
        self.w.navigate.assert_called_once_with("Compare")
        self.assertFalse(self.w.comparison[2])
