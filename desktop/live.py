"""Session-only monitoring. No diagnostic findings are inferred from these charts."""
from collections import deque
import ctypes as c
from ctypes import wintypes as wt
import math
from threading import Event, Lock, Thread
from time import monotonic

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QGridLayout, QSizePolicy

from desktop.graphics import AMBER, BLUE, BORDER, DIM, MINT, RED, TEXT, Animated, theme_color, transition
from desktop.widgets import box, button, label, row, symbol, title


METRICS = (
    ("CPU usage", "cpu", MINT, "Busy share of Windows processor time between consecutive samples."),
    ("Memory in use", "ram", BLUE, "Share of total physical memory currently in use."),
    ("Disk reads", "disk", AMBER, "Data read per second across physical disks exposed by Windows."),
    ("Disk writes", "disk", RED, "Data written per second across physical disks exposed by Windows."),
)
RANGES = {30: "30 seconds", 60: "1 minute", 300: "5 minutes"}


class _Formatted(c.Structure):
    # PDH_FMT_COUNTERVALUE with the double member of its union selected.
    _fields_ = [("status", wt.DWORD), ("value", c.c_double)]


def _pdh():
    """Load the local performance data helper, with pointer-sized handles on x64."""
    dll = c.WinDLL("pdh.dll", winmode=0x800)
    dll.PdhOpenQueryW.argtypes = [wt.LPCWSTR, c.c_size_t, c.POINTER(wt.HANDLE)]
    dll.PdhAddEnglishCounterW.argtypes = [wt.HANDLE, wt.LPCWSTR, c.c_size_t, c.POINTER(wt.HANDLE)]
    dll.PdhCollectQueryData.argtypes = dll.PdhCloseQuery.argtypes = [wt.HANDLE]
    dll.PdhGetFormattedCounterValue.argtypes = [wt.HANDLE, wt.DWORD, c.POINTER(wt.DWORD),
                                                c.POINTER(_Formatted)]
    return dll


def _rate(dll, handle):
    # Return unscaled bytes/sec as a double, then convert to binary MiB/sec.
    # A missing, invalid or reset counter must never look like an idle disk.
    value = _Formatted()
    if not handle or dll.PdhGetFormattedCounterValue(handle, 0x0200 | 0x1000, None, c.byref(value)):
        return None
    if value.status in (0, 1) and math.isfinite(value.value) and value.value >= 0:
        return value.value / 2**20
    return None


class DiskReader:
    """Own PDH on a worker so that a slow provider cannot block the Qt event loop."""
    def __init__(self):
        self.stop = Event()
        self.lock = Lock()
        self.samples = deque(maxlen=301)
        self.unavailable = False

    def start(self):
        Thread(target=self.run, daemon=True, name="Local disk rates").start()

    def snapshot(self):
        with self.lock:
            return list(self.samples)

    def run(self):
        query = wt.HANDLE()
        try:
            dll = _pdh()
            if dll.PdhOpenQueryW(None, 0, c.byref(query)):
                self.unavailable = True
                return
            counters = []
            for direction in ("Read", "Write"):
                path = rf"\PhysicalDisk(_Total)\Disk {direction} Bytes/sec"
                handle = wt.HANDLE()
                error = dll.PdhAddEnglishCounterW(query, path, 0, c.byref(handle))
                counters.append(None if error else handle)
            if not any(counters):
                self.unavailable = True
                return
            # Rate counters need a baseline and a successful second collection.
            primed = False
            while not self.stop.is_set():
                success = dll.PdhCollectQueryData(query) == 0
                if success and primed:
                    rates = tuple(_rate(dll, counter) for counter in counters)
                else:
                    rates = (None, None)
                with self.lock:
                    self.samples.append((monotonic(), *rates))
                primed = success
                self.stop.wait(1)
        except (AttributeError, OSError):
            self.unavailable = True
        finally:
            if query:
                dll.PdhCloseQuery(query)


def _format(value, percent):
    if value is None:
        return "—"
    if percent:
        return f"{value:.1f}%"
    if 0 < value < .01:
        return "<0.01 MiB/s"
    return f"{value:,.2f} MiB/s"


def _scale(points, percent):
    if percent:
        return 100
    largest = max((y for _, y in points if y is not None), default=0)
    # 1, 2, 5, 10, 20... makes the top axis legible across slow and fast storage.
    step = 10 ** math.floor(math.log10(max(1, largest)))
    return next(unit * step for unit in (1, 2, 5, 10) if unit * step >= largest)


def _window(data, end, seconds):
    return [(t, y) for t, y in data if end - seconds <= t <= end]


def _summary(points, end):
    valid = [value for _, value in points if value is not None]
    if not valid:
        return None, None, None
    latest = points[-1][1] if end - points[-1][0] <= 2.5 else None
    return latest, sum(valid) / len(valid), max(valid)


def _example():
    """A fixed fictional trace for the labelled example. Never read device counters."""
    series = [[], [], [], []]
    for t in range(301):
        burst = math.exp(-((t % 60 - 35) / 5)**2)
        rates = (25 + 7 * math.sin(t*.53) + 6 * math.sin(t*.17) + burst*48,
                 57 + 4 * math.sin(t*.12) + 2 * burst,
                 5 + 7 * math.sin(t*.36)**8 + 32 * burst,
                 1 + 4 * math.sin(t*.27)**4 + 12 * burst)
        for trace, value in zip(series, rates):
            trace.append((t, value))
    return series


class Plot(Animated):
    """Time-based plot with a cursor for inspecting individual measured samples."""
    def __init__(self, index, expanded):
        super().__init__()
        self.percent = index < 2
        self.color = QColor(theme_color(METRICS[index][2]))
        self.points = []
        self.hover = None
        self.end = 0
        self.span = 60
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(290 if expanded else 114)
        self.setAccessibleName(METRICS[index][0] + " history")

    def plot(self, points, end, span, motion):
        self.points, self.end, self.span = points, end, span
        if motion and len(points) >= 2:
            transition(self, self, b"phase", 0.0, 1.0, 220)
        else:
            self.set_phase(1.0)

    def mouseMoveEvent(self, event):
        self.hover = event.position().x()
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = p.font()
        font.setPixelSize(11)
        p.setFont(font)
        dim = QColor(theme_color(DIM))
        ceiling = _scale(self.points, self.percent)
        # Time runs left to right. Leave the unsampled part of the window empty.
        width, height = max(1, self.width() - 53), self.height() - 34
        p.translate(45, 10)
        grid = QPen(QColor(theme_color(BORDER)), 1, Qt.DotLine)
        for k in range(5):
            y = height * k / 4
            p.setPen(grid)
            p.drawLine(QPointF(0, y), QPointF(width, y))
            if k % 2 == 0:
                p.setPen(dim)
                amount = f"{ceiling * (1 - k / 4):g}" + ("%" if self.percent else "")
                p.drawText(QRectF(-45, y-9, 39, 18), Qt.AlignRight | Qt.AlignVCenter, amount)
        for k in range(3):
            x = width * k / 2
            p.setPen(grid)
            p.drawLine(QPointF(x, 0), QPointF(x, height))
            p.setPen(dim)
            elapsed = int(self.span * (1 - k / 2))
            text = f"−{elapsed} s" if elapsed else "0 s"
            align = (Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignRight)[k]
            p.drawText(QRectF(0, height+4, width, 18), align | Qt.AlignVCenter, text)

        fill = QLinearGradient(0, 0, 0, height)
        tint = QColor(self.color)
        tint.setAlpha(92)
        fill.setColorAt(0, tint)
        tint.setAlpha(6)
        fill.setColorAt(1, tint)
        shape = QPainterPath()
        samples = []
        previous = None
        first_x = 0

        def finish_segment():
            p.setPen(QPen(self.color, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(shape)
            area = QPainterPath(shape)
            area.lineTo(shape.currentPosition().x(), height)
            area.lineTo(first_x, height)
            p.fillPath(area, fill)
            if shape.elementCount() == 1:
                p.drawPoint(shape.currentPosition())

        for i, (time, value) in enumerate(self.points):
            if value is None or (previous is not None and time - previous > 2.5):
                if previous is not None:
                    finish_segment()
                    shape = QPainterPath()
                previous = None
            if value is None:
                continue
            x = width * (1 - (self.end-time) / self.span)
            y = height * (1 - value / ceiling)
            samples.append((x, y, time, value))
            if previous is not None:
                if i == len(self.points)-1:
                    y = self.phase*y + (1-self.phase)*shape.currentPosition().y()
                shape.lineTo(x, y)
            else:
                shape.moveTo(x, y)
                first_x = x
            previous = time
        if previous is not None:
            finish_segment()
            if self.end - previous <= 2.5:
                p.setPen(Qt.NoPen)
                p.setBrush(self.color)
                p.drawEllipse(shape.currentPosition(), 3.5, 3.5)
        if self.hover is not None and samples:
            x, y, stamp, value = min(samples, key=lambda pt: abs(pt[0] - self.hover + 45))
            if abs(x - self.hover + 45) < max(12, width/self.span):
                p.setPen(QPen(self.color, 1))
                p.drawLine(QPointF(x, 0), QPointF(x, height))
                p.setBrush(self.color)
                p.drawEllipse(QPointF(x, y), 3, 3)
                text = f"−{self.end-stamp:.0f} s   ·   {_format(value, self.percent)}"
                size = p.fontMetrics().horizontalAdvance(text) + 18
                bounds = QRectF(min(max(0, x-size/2), width-size), 0 if y > 31 else height-26, size, 26)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(theme_color(TEXT)))
                p.drawRoundedRect(bounds, 6, 6)
                p.setPen(QColor(theme_color("#0f151f")))
                p.drawText(bounds, Qt.AlignCenter, text)
        p.end()


class MetricCard:
    def __init__(self, window, index, expanded):
        name, glyph, color, hint = METRICS[index]
        self.index = index
        self.panel, layout = box(kind="card", pad=(16, 10, 16, 14), gap=5)
        toggle = button("Collapse" if expanded else "Expand",
                        lambda: _expand(window, None if expanded else index),
                        "back" if expanded else "arrow", "quiet")
        toggle.setAccessibleName(toggle.text().strip() + " " + name)
        row(layout, symbol(glyph, color), label(name, 15, TEXT, 600), None, toggle)
        self.value = label("—", 23, TEXT, 600)
        layout.addWidget(self.value)
        self.graph = Plot(index, expanded)
        layout.addWidget(self.graph)
        self.summary = label("", 12, DIM, wrap=True)
        layout.addWidget(self.summary)
        if expanded:
            layout.addWidget(label(hint, 13, DIM, wrap=True))

    def refresh(self, data, end, span, motion, unavailable):
        points = _window(data[self.index], end, span)
        current, average, peak = _summary(points, end)
        self.graph.plot(points, end, span, motion)
        percent = self.index < 2
        if current is not None:
            value = _format(current, percent)
        elif unavailable or len(points) > 1:
            value = "Unavailable"
        else:
            value = "Sampling…"
        self.value.setText(value)
        self.summary.setText(f"Average   {_format(average, percent)}     ·     Peak   {_format(peak, percent)}")
        self.graph.setAccessibleDescription(self.value.text() + ". " + self.summary.text())


class ViewState:
    def __init__(self):
        self.timestamps = deque(maxlen=301)
        self.reader = None
        self.cards = []
        self.frozen = None
        self.span = 60
        self.expanded = None

    def stop(self):
        if self.reader:
            self.reader.stop.set()
            self.reader = None

    def samples(self, window):
        if window.demo:
            return _example(), 300, False
        if self.frozen is not None:
            return self.frozen
        cpu, ram = (list(zip(self.timestamps, trace)) for trace in window.traces)
        disk = self.reader.snapshot() if self.reader else []
        reads = [(t, r) for t, r, _ in disk]
        writes = [(t, w) for t, _, w in disk]
        return (cpu, ram, reads, writes), monotonic(), bool(self.reader and self.reader.unavailable)

    def draw(self, window, animate=False):
        data, end, unavailable = self.samples(window)
        for card in self.cards:
            card.refresh(data, end, self.span, animate and window.motion, unavailable and card.index >= 2)


def setup(window):
    window.live = ViewState()


def reset(window):
    """Discard timestamps alongside the overview's samples on pause or minimisation."""
    state = window.live
    state.stop()
    state.timestamps.clear()
    if not window.monitoring or window.demo:
        state.frozen = None


def refresh(window):
    state = window.live
    if window.demo or not window.monitoring or window.isMinimized():
        reset(window)
        return
    state.timestamps.append(monotonic())
    if window.current != "Live monitor" or state.frozen:
        state.stop()
        return
    if not state.reader:
        state.reader = DiskReader()
        state.reader.start()
    state.draw(window, animate=True)


def _expand(window, index):
    window.live.expanded = index
    window.navigate("Live monitor")


def _pause(window):
    state = window.live
    if not state.frozen:
        state.frozen = state.samples(window)
        state.stop()
    else:
        state.frozen = None
    window.navigate("Live monitor", animate=False)


def page(window, body):
    state = window.live
    state.cards = []
    if window.demo:
        state.stop()
        state.frozen = None
    elif not window.monitoring:
        title(body, "Live monitoring is off", "Turn on local sampling to view CPU, memory and physical disk throughput.")
        def resume():
            window.set_option("monitoring", True)
            window.navigate("Live monitor")
        row(body, button("Enable monitoring", resume, "play", "primary"), None)
        body.addStretch()
        return

    span = QComboBox()
    span.setAccessibleName("Chart time range")
    for seconds, caption in RANGES.items():
        span.addItem(caption, seconds)
    span.setCurrentIndex(span.findData(state.span))

    def change_range():
        state.span = span.currentData()
        state.draw(window)

    span.currentIndexChanged.connect(change_range)
    if window.demo:
        status, color = "Simulated activity", AMBER
    elif state.frozen:
        status, color = "Charts paused", AMBER
    else:
        status, color = "Live   /   1 s refresh", MINT
    controls = row(body, label("●", 12, color), label(status, 14, TEXT, 600), None, span)
    if not window.demo:
        controls.addWidget(button("Resume charts" if state.frozen else "Pause charts", lambda: _pause(window)))
    grid = QGridLayout()
    grid.setSpacing(13)
    body.addLayout(grid)
    indexes = range(4) if state.expanded is None else [state.expanded]
    for slot, i in enumerate(indexes):
        card = MetricCard(window, i, state.expanded is not None)
        state.cards.append(card)
        grid.addWidget(card.panel, slot // 2, slot % 2)
        grid.setColumnStretch(slot % 2, 1)
    state.draw(window)
    if window.demo:
        help_text = "Fictional activity for exploring the charts. No live readings are used."
    elif state.frozen:
        help_text = "Charts are frozen. Overview keeps sampling CPU and memory. Resume to restart disk sampling."
    else:
        help_text = ("Hover to inspect a reading. Disk charts show physical disk totals in MiB/s while this page "
                     "is open. Gaps are excluded from averages. Charts stay in memory.")
    body.addWidget(label(help_text, 13, DIM, wrap=True))
    body.addStretch()
