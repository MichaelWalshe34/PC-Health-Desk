"""Live monitor tests use synthetic samples and substitutes for every disk API."""
from collections import deque
import importlib.util
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

HAS_GUI = importlib.util.find_spec("PySide6") is not None and os.name == "nt"
if HAS_GUI:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QComboBox, QMainWindow, QPushButton
    from desktop import live
    from desktop.widgets import box, scroll
    from desktop.window import application


@unittest.skipUnless(HAS_GUI, "Requires Windows and requirements-gui.txt")
class DiskTests(unittest.TestCase):
    def test_rate_units_and_status(self):
        dll = Mock()
        def read(handle, flags, counter_type, value):
            value._obj.value, value._obj.status = handle
            return 0
        dll.PdhGetFormattedCounterValue.side_effect = read
        self.assertEqual(live._rate(dll, (3 * 2**19, 0)), 1.5)
        self.assertEqual(live._rate(dll, (0, 1)), 0)
        for pair in (None, (100, 2), (-1, 0), (float("nan"), 0), (float("inf"), 0)):
            self.assertIsNone(live._rate(dll, pair))

    def test_local_query_baseline_gaps_and_release(self):
        dll = Mock()
        def attach(source, user, out):
            self.assertIsNone(source)
            out._obj.value = 1
            return 0
        def add(query, path, user, out):
            self.assertIn(path, [r"\PhysicalDisk(_Total)\Disk Read Bytes/sec",
                                 r"\PhysicalDisk(_Total)\Disk Write Bytes/sec"])
            out._obj.value = 3 if "Read" in path else 4
            return 0
        dll.PdhOpenQueryW.side_effect = attach
        dll.PdhAddEnglishCounterW.side_effect = add
        dll.PdhCollectQueryData.side_effect = [0, 0, 1, 0, 0]
        reader = live.DiskReader()
        def wait(delay):
            if len(reader.snapshot()) == 5:
                reader.stop.set()
        with patch.object(live, "_pdh", return_value=dll), patch.object(reader.stop, "wait", wait), \
                patch.object(live, "_rate", side_effect=lambda dll, h: h.value):
            reader.run()
        self.assertEqual([pair[1:] for pair in reader.snapshot()],
                         [(None, None), (3, 4), (None, None), (None, None), (3, 4)])
        dll.PdhCloseQuery.assert_called_once()

    def test_missing_provider(self):
        reader = live.DiskReader()
        with patch.object(live, "_pdh", side_effect=OSError):
            reader.run()
        self.assertTrue(reader.unavailable)
        self.assertEqual(reader.snapshot(), [])

    def test_window_excludes_gaps_and_stale_readings(self):
        points = [(0, 89), (2, None), (6, 10), (7, 20), (8, 0)]
        visible = live._window(points, 8, 6)
        self.assertEqual(live._summary(visible, 8), (0, 10, 20))
        self.assertEqual(live._summary(visible, 12), (None, 10, 20))
        self.assertEqual(live._summary([(0, None)], 1), (None, None, None))
        self.assertEqual(live._scale(visible, True), 100)
        self.assertEqual(live._scale([(0, 22)], False), 50)


@unittest.skipUnless(HAS_GUI, "Requires Windows and requirements-gui.txt")
class LivePageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        mock = patch.object(live.DiskReader, "start")
        self.started = mock.start()
        self.addCleanup(mock.stop)
        shell = QMainWindow()
        shell.setAttribute(Qt.WA_DontShowOnScreen)
        shell.resize(675, 610)
        self.shell = shell
        self.addCleanup(shell.close)
        self.window = SimpleNamespace(demo=False, monitoring=True, motion=False,
                                      isMinimized=lambda: False, navigate=self.show_page,
                                      traces=[deque(maxlen=301), deque(maxlen=301)], current="Live monitor")
        live.setup(self.window)
        self.show_page()
        shell.show()
        QTest.qWait(20)

    def show_page(self, name="Live monitor", **kwargs):
        frame, body = box(pad=24, gap=17)
        self.shell.setCentralWidget(scroll(frame))
        live.page(self.window, body)

    def sample(self, cpu, ram):
        self.window.traces[0].append(cpu)
        self.window.traces[1].append(ram)
        live.refresh(self.window)

    def test_range_and_expansion(self):
        self.window.demo = True
        self.show_page()
        self.shell.findChild(QComboBox).setCurrentIndex(2)
        self.assertEqual(len(self.window.live.cards[0].graph.points), 301)
        card = self.window.live.cards[0]
        card.panel.findChild(QPushButton).click()
        self.assertEqual(len(self.window.live.cards), 1)
        self.assertGreater(self.window.live.cards[0].graph.height(), 200)
        self.window.live.cards[0].panel.findChild(QPushButton).click()
        self.assertEqual(len(self.window.live.cards), 4)
        QTest.qWait(40)
        self.assertEqual(self.shell.centralWidget().horizontalScrollBar().maximum(), 0)
        self.started.assert_not_called()

    def test_freeze_and_resume(self):
        self.sample(50, 20)
        self.started.assert_called_once()
        reader = self.window.live.reader
        live._pause(self.window)
        self.assertTrue(reader.stop.is_set())
        self.sample(75, 53)
        self.assertEqual(self.window.live.cards[0].value.text(), "50.0%")
        live._pause(self.window)
        self.assertEqual(self.window.live.cards[0].value.text(), "75.0%")

    def test_no_disk_sampling_away_or_disabled(self):
        w = self.window
        w.current = "Overview"
        self.sample(20, 30)
        self.started.assert_not_called()
        w.current = "Live monitor"
        self.sample(10, 32)
        self.started.assert_called_once()
        reader = w.live.reader
        w.monitoring = False
        live.refresh(w)
        self.assertTrue(reader.stop.is_set())
        self.assertFalse(w.live.timestamps)

    def test_demo_excludes_private_samples(self):
        self.sample(99.94, 12)
        live._pause(self.window)
        self.window.demo = True
        self.show_page()
        self.assertIsNone(self.window.live.frozen)
        self.assertIsNone(self.window.live.reader)
        self.assertNotIn(99.94, [v for _, v in self.window.live.cards[0].graph.points])
