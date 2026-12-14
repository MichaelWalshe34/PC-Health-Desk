"""Optional per-session history of bounded, schema-checked diagnostic snapshots."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QMessageBox, QSizePolicy, QWidget

from desktop import graphics
from desktop.graphics import AMBER, BORDER, DIM, MINT, TEXT
from desktop.widgets import box, button, label, row, title
from destination import destination, save
import snapshots

CAPACITY = 100
LOCATION = r"%LOCALAPPDATA%\PC Health Desk\History"
METRICS = {
    "Windows free space": ("Disk space", "free_mib"),
    "Findings": (None, "alerts"),
    "Complete checks": (None, "complete"),
    "Restarts in 30 days": ("Crash and shutdown history", "restarts"),
    "Stop errors in 30 days": ("Crash and shutdown history", "bugchecks"),
    "Missing drivers": ("Device Manager", "missing_drivers"),
    "Restart markers": ("Windows Update and restart", "restart_flags"),
    "Startup registrations": ("Startup entries", "entries"),
}


def _local(path):
    folder, cloud = destination(str(path))
    if cloud:
        raise ValueError
    return folder


def directory():
    # Only called after opt-in. Check each parent before using or creating its child.
    root = Path(os.environ.get("LOCALAPPDATA", ""))
    if not root.is_absolute():
        raise ValueError
    folder = _local(root)
    for name in ("PC Health Desk", "History"):
        child = folder / name
        try:
            child.mkdir()
        except FileExistsError:
            pass
        folder = _local(child)
    return folder


def load(folder):
    # Never search the whole profile or parse arbitrary neighbouring files.
    scans = {}
    count = skipped = 0
    with os.scandir(folder) as entries:
        for index, entry in enumerate(entries):
            if index >= CAPACITY * 2:
                raise ValueError("Unexpectedly large directory")
            if not entry.name.startswith("PC-Health-Desk_") or not entry.name.endswith(".phd.json"):
                continue
            count += 1
            if count > CAPACITY:
                raise ValueError("Too many history entries")
            try:
                item = snapshots.load_snapshot(entry.path)
                stamp = datetime.fromisoformat(item["utc"])
                if item["demo"] or stamp in scans:
                    raise ValueError
                scans[stamp] = item
            except (OSError, ValueError, OverflowError, RecursionError):
                skipped += 1
    return [scans[stamp] for stamp in sorted(scans)], skipped


def setup(window):
    window.history_enabled = False
    window.history_notice = ""


def record(window):
    """Never discard a completed scan if its optional history write fails."""
    if not window.history_enabled or window.demo or not window.session:
        return
    checks, stamp, _ = window.session
    try:
        data = snapshots.capture(checks, stamp)
        folder = directory()
        scans, skipped = load(folder)
        if any(datetime.fromisoformat(item["utc"]) == stamp for item in scans):
            window.history_notice = "A snapshot for this scan time is already saved."
            return
        if len(scans) + skipped >= CAPACITY:
            window.history_notice = "History is full. Move older snapshots out of the folder to resume saving."
        else:
            save(folder, json.dumps(data, indent=2), stamp, kind="snapshot")
            window.history_notice = "Snapshot saved locally."
            return
    except (OSError, KeyError, ValueError, OverflowError):
        window.history_notice = "History could not save this snapshot. Check folder access and available space."
    window.status = window.history_notice


def example_history():
    """A fictional day of snapshots, anchored to the same pair used by Compare."""
    from checks import disk_space
    from tests.demo import examples, fixture, SCAN
    from windows_data import Query
    items = []
    checks = examples()
    disks = fixture("disks.json")
    for hours, free in zip((0, 2, 5, 8, 16, 19, 21, 24), (20, 18, 21, 15, 12, 27, 35, 42)):
        stamp = SCAN + timedelta(hours=hours)
        disks[0]["free"] = free * 2**30
        checks[1] = disk_space.interpret(Query(disks), stamp)
        items.append(snapshots.capture(checks, stamp, demo=True))
    return items


def reading(item, metric):
    check, key = METRICS[metric]
    rows = item["checks"]
    if key == "alerts":
        return sum(row["alerts"] for row in rows.values())
    if key == "complete":
        return sum(row["coverage"] == "Complete" for row in rows.values())
    value = rows[check]["metrics"].get(key)
    if key == "free_mib" and value is not None:
        return value / 1024
    return value


def format_value(value):
    if value is None:
        return "Unavailable"
    if isinstance(value, float):
        return f"{value:,.2f} GiB"
    return f"{value:,}"


class Trend(QWidget):
    """Samples are discrete scans. A missing reading breaks the line."""
    selected = Signal(int)

    def __init__(self):
        super().__init__()
        self.values = []
        self.index = 0
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(170)
        self.setAccessibleName("Trend by scan. Use the selected scan menu to inspect individual values.")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.values:
            fraction = (event.position().x() - 58) / max(1, self.width() - 78)
            self.selected.emit(round(min(1, max(0, fraction)) * (len(self.values) - 1)))

    def paintEvent(self, event):
        if not self.values:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(self.font())
        accent = QColor(graphics.theme_color(MINT))
        detail = QColor(graphics.theme_color(DIM))
        border = QColor(graphics.theme_color(BORDER))
        w, h = self.width() - 78, self.height() - 44
        p.translate(58, 12)
        top = max(1, max((v for v in self.values if v is not None), default=0))
        n = len(self.values)

        def x(index):
            return w * index / (n - 1) if n > 1 else w / 2

        for ratio in (0, 0.5, 1):
            y = h * (1 - ratio)
            p.setPen(QPen(border, 1, Qt.DotLine))
            p.drawLine(QPointF(0, y), QPointF(w, y))
            p.setPen(detail)
            p.drawText(QRectF(-58, y - 11, 48, 22), Qt.AlignRight | Qt.AlignVCenter, f"{top * ratio:.3g}")
        if n > 1:
            p.drawText(QPointF(0, h + 25), "Oldest")
            p.drawText(QPointF(w - 42, h + 25), "Latest")
        p.setPen(QPen(detail, 1, Qt.DashLine))
        p.drawLine(QPointF(x(self.index), 0), QPointF(x(self.index), h))
        fill = QLinearGradient(0, 0, 0, h)
        tint = QColor(accent)
        tint.setAlpha(64)
        fill.setColorAt(0, tint)
        tint.setAlpha(0)
        fill.setColorAt(1, tint)
        previous = None
        for i, value in enumerate(self.values):
            if value is None:
                previous = None
                continue
            point = QPointF(x(i), h * (1 - value / top))
            if previous is not None:
                path = QPainterPath(previous)
                path.lineTo(point)
                path.lineTo(point.x(), h)
                path.lineTo(previous.x(), h)
                p.fillPath(path, fill)
                p.setPen(QPen(accent, 2))
                p.drawLine(previous, point)
            if n < 40 or i == self.index:
                p.setPen(Qt.NoPen)
                p.setBrush(accent)
                p.drawEllipse(point, 3, 3)
            previous = point
        if self.values[self.index] is not None:
            p.setPen(QPen(accent, 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(x(self.index), h * (1 - self.values[self.index] / top)), 7, 7)
        if all(v is None for v in self.values):
            p.setPen(detail)
            p.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, "No readings for this metric")
        p.end()


def _choice(name, items, index):
    menu = QComboBox()
    menu.setAccessibleName(name)
    menu.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    menu.setMinimumWidth(140)
    menu.addItems(items)
    menu.setCurrentIndex(index)
    return menu


def _trends(window, body, scans):
    card, chart = box(kind="card", pad=18, gap=8)
    body.addWidget(card)
    metric = _choice("Measurement", list(METRICS), 0)
    metric.setMaximumWidth(255)
    row(chart, label("Trend by scan", 17, TEXT, 600), None, metric)
    stamps = [datetime.fromisoformat(s["utc"]).astimezone().strftime("%d %b %Y  %H:%M:%S")
              for s in scans]
    selected = _choice("Selected scan", stamps, len(stamps) - 1)
    value = label("", 20, MINT, 600)
    plot = Trend()
    chart.addWidget(plot)
    row(chart, label("Selected", 13, DIM), selected, None, value)
    summary = label("", 14, DIM, wrap=True)
    chart.addWidget(summary)

    def refresh():
        field = metric.currentText()
        plot.values = [reading(item, field) for item in scans]
        plot.index = selected.currentIndex()
        plot.update()
        current = scans[plot.index]
        value.setText(format_value(plot.values[plot.index]))
        count = reading(current, "Findings")
        noun = "finding" if count == 1 else "findings"
        summary.setText(f"Scan {plot.index+1} of {len(scans)}   /   {count} {noun}"
                        f"   /   {reading(current, 'Complete checks')} of {len(snapshots.FIELDS)} complete checks")

    plot.selected.connect(selected.setCurrentIndex)
    metric.currentIndexChanged.connect(refresh)
    selected.currentIndexChanged.connect(refresh)
    refresh()
    chart.addWidget(label("Select a point or choose a date. Points are evenly spaced by scan. "
                          "Gaps indicate missing data. Check coverage before interpreting a decline in findings.",
                          13, DIM, wrap=True))
    if len(scans) < 2:
        body.addWidget(label("Run another scan to compare changes.", 14, DIM))
        return
    title(body, "Compare visits", "Choose two saved scans. The earlier one is used as the baseline.")
    first = _choice("First visit", stamps, 0)
    second = _choice("Second visit", stamps, len(stamps) - 1)

    def compare():
        start, end = sorted((first.currentIndex(), second.currentIndex()))
        if start == end:
            return
        old, new = scans[start], scans[end]
        window.comparison = snapshots.compare(old, new), snapshots.period(old, new), window.demo
        window.compare_paths = ["", ""]
        window.navigate("Compare")

    action = button("Compare", compare, "Compare", "primary")

    def can_compare():
        action.setEnabled(first.currentIndex() != second.currentIndex())

    first.currentIndexChanged.connect(can_compare)
    second.currentIndexChanged.connect(can_compare)
    row(body, first, second, action)


def page(window, body):
    if window.demo:
        title(body, "Example history", "Eight fictional scans. Personal history is unavailable in example mode.")
        _trends(window, body, example_history())
        body.addStretch()
        return

    def toggle():
        window.history_enabled = not window.history_enabled
        window.history_notice = ""
        window.navigate("History")

    if not window.history_enabled:
        title(body, "Local scan history is off",
              "Enable history to open saved snapshots and save each future completed scan until you close the "
              "app or turn history off. Cancelling a scan leaves history unchanged.")
        card, info = box(kind="card", pad=20, gap=12)
        body.addWidget(card)
        title(info, "What stays on this PC",
              "Each plain-text snapshot contains a timestamp, check ratings, coverage, counts and selected "
              "measurements. Application names, personal paths and event messages are excluded.")
        info.addWidget(label(LOCATION, 14, MINT, 600, True))
        info.addWidget(label("The folder holds up to 100 snapshots. Saving stops at the limit. Files remain "
                             "until you move or remove them yourself, even after turning history off.",
                             14, DIM, wrap=True))
        row(info, button("Enable for this session", toggle, "clock", "primary"), None)
        body.addStretch()
        return

    row(body, label("History on for this session", 16, MINT, 600), None, button("Turn off", toggle))
    try:
        scans, skipped = load(directory())
    except (ValueError, OSError):
        body.addWidget(label("Cannot read history. Check local folder access and keep at most 100 snapshots "
                             "in the history folder.", 14, AMBER, wrap=True))
        body.addWidget(label(LOCATION, 13, DIM, wrap=True))
        body.addStretch()
        return
    if skipped:
        body.addWidget(label(f"Duplicate, fictional or unreadable files skipped · {skipped}", 14, AMBER, wrap=True))
    full = len(scans) + skipped >= CAPACITY
    if full:
        body.addWidget(label("Storage limit reached. Move older snapshots elsewhere to resume saving.",
                             14, AMBER, wrap=True))
    elif window.history_notice:
        body.addWidget(label(window.history_notice, 14, DIM, wrap=True))
    if not full and window.session and all(datetime.fromisoformat(item["utc"]) != window.session[1] for item in scans):
        def include_current():
            record(window)
            window.navigate("History")
        row(body, button("Add last completed scan", include_current, "save"), None)
    if scans:
        _trends(window, body, scans)
    else:
        title(body, "No scans saved yet", "Complete a scan to begin tracking changes.")

    def open_folder():
        try:
            os.startfile(str(directory()))
        except (ValueError, OSError):
            QMessageBox.warning(window, "History unavailable", "Check local history folder access.")

    row(body, button("Open folder", open_folder, "folder", "quiet"),
        button("Refresh", lambda: window.navigate("History"), "scan", "quiet"), None,
        label(f"{len(scans) + skipped} / {CAPACITY} files", 13, DIM))
    body.addWidget(label("Turning history off keeps the existing files. Use the folder to manage them.",
                         13, DIM, wrap=True))
    body.addStretch()
