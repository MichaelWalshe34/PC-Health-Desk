"""Desktop application. Scans run on a worker, rendering stays on the Qt thread."""
from collections import deque
from datetime import datetime, timezone
import ctypes
import json
import os
from pathlib import Path
import sys
import time

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QGraphicsOpacityEffect,
    QLineEdit, QMainWindow, QMessageBox, QProgressBar, QTableWidget, QTableWidgetItem,
    QAbstractItemView, QSizePolicy,
)

import main
import snapshots
from checks.connectivity import TARGETS
from destination import destination, save
from report import html_report, comparison_html
from results import VERSION, ranked, redact
from desktop import monitor, graphics, history, live, pdf_report, releases
from desktop.hardware import Hardware
from desktop.graphics import AMBER, BLUE, DIM, MINT, RED, TEXT, Chip, Trace, icon, transition, theme_color
from desktop.widgets import stylesheet, box, button, label, line, row, scroll, symbol, title

PAGES = ("Overview", "Live monitor", "Diagnostics", "Findings", "History", "Compare", "Settings")
GROUPS = [
    ("Hardware", "cpu", [0, 1, 4, 5, 6]),
    ("Performance", "pulse", [3, 13]),
    ("Reliability", "clock", [2, 7, 11]),
    ("Maintenance", "Settings", [8, 9, 10, 12]),
    ("Connectivity", "net", [14, 15]),
]
HINTS = (
    "Windows edition, processor, graphics, memory, motherboard and kernel uptime.",
    "Fixed local volumes and free space against the project's thresholds.",
    "Unexpected restarts, verified stop codes and minidump metadata over 30 days.",
    "Two samples of resource use and the top five processes by CPU, RAM and I/O.",
    "Windows storage status, SMART attributes and available reliability counters.",
    "Reported sensor readings, including thermal zones and fan speeds when exposed.",
    "Capacity, wear and cycle counts on supported laptops.",
    "Critical and Error events grouped by source, log and ID over 30 days.",
    "Problem codes, disabled devices and missing device drivers.",
    "Previously recorded update searches and Windows restart markers.",
    "Defender mode, real-time protection and signature age.",
    "Recorded servicing and system file check evidence. No repair commands run.",
    "Selected Windows services, their status and expected startup behaviour.",
    "Startup registrations and measured delays from Windows event 101.",
    "Visible adapter states and available signal bars for connected Wi-Fi.",
    "Optional DNS, HTTPS and ping tests. Enable in Settings and confirm before each scan.",
)


def tone(state):
    return {"Problem": RED, "Warning": AMBER, "OK": MINT, "Complete": MINT,
            "Partial": AMBER, "Could not check": AMBER}.get(state, DIM)


def windows_motion():
    enabled = ctypes.c_int(1)
    if os.name == "nt":
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
    return bool(enabled.value)


class Scan(QThread):
    progress = Signal(int, str)

    def __init__(self, approved):
        super().__init__()
        self.approved = approved
        self.result = None

    def run(self):
        start = time.monotonic()
        stamp = datetime.now(timezone.utc)
        checks = main.collect(stamp, approved=self.approved, progress=self.progress.emit,
                              cancelled=self.isInterruptionRequested)
        if not self.isInterruptionRequested() and len(checks) == len(main.CHECKS):
            self.result = checks, stamp, time.monotonic() - start


class Window(QMainWindow):
    def __init__(self, demo=False):
        super().__init__()
        self.setWindowTitle("PC Health Desk")
        self.setWindowIcon(icon("brand"))
        self.resize(1210, 835)
        self.setMinimumSize(810, 555)
        available = self.screen().availableGeometry()
        self.resize(min(self.width(), available.width()-20), min(self.height(), available.height()-55))
        self.worker = self.session = self.previous = None
        self.demo = self.network = self.closing = False
        self.motion = windows_motion()
        self.monitoring = True
        self.location = os.getenv("LOCALAPPDATA", "")
        self.traces = [deque(maxlen=301), deque(maxlen=301)]
        self.last_cpu = None
        self.current = "Overview"
        self.index = 0
        self.compare_paths = ["", ""]
        self.comparison = None
        self.status = ""
        live.setup(self)
        history.setup(self)
        self.releases = releases.ReleaseCheck(self)
        self.notified = ""
        self.releases.changed.connect(self.release_changed)
        root, self.shell = box(True, gap=0)
        self.setCentralWidget(root)
        self.sidebar, nav = box(kind="sidebar", pad=(14, 20, 14, 12), gap=4)
        self.shell.addWidget(self.sidebar)
        self.brand_name = label("PC Health Desk", 17, TEXT, 700)
        row(nav, symbol("brand", MINT, 33), self.brand_name, None)
        nav.addSpacing(19)
        self.links = {}
        for name in PAGES:
            if name == "Settings":
                nav.addStretch()
                self.demo_btn = button("Try example", self.toggle_demo, "Demo", "nav")
                nav.addWidget(self.demo_btn)
            btn = button(name, lambda key=name: self.navigate(key), name, "nav")
            nav.addWidget(btn)
            self.links[name] = btn
        nav.addSpacing(8)
        nav.addWidget(line())
        nav.addSpacing(6)
        self.footer, footer = box(True)
        self.version = label("v" + VERSION, 13, DIM)
        self.theme_btn = button("", self.switch_theme, "sun", "quiet")
        self.theme_btn.setAccessibleName("Switch colour theme")
        self.theme_btn.setFixedWidth(46)
        row(footer, self.version, None, self.theme_btn)
        nav.addWidget(self.footer)
        self.sidebar.setFixedWidth(211)
        self.page = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.sample)
        self.timer.start(1000)
        self.memory = None
        if demo:
            self.toggle_demo()
        else:
            self.sample()
            self.navigate("Overview", animate=False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "footer"):
            self.fit_sidebar()

    def fit_sidebar(self):
        compact = self.width() < 990
        self.sidebar.setFixedWidth(78 if compact else 211)
        self.brand_name.setVisible(not compact)
        self.footer.setVisible(not compact)
        demo = "Exit example" if self.demo else "Try example"
        for name, btn in [*self.links.items(), (demo, self.demo_btn)]:
            btn.setText("" if compact else "  " + name)
            btn.setAccessibleName(name)
            btn.setToolTip(name if compact else "")

    @property
    def checks(self):
        return self.session[0] if self.session else []

    def sample(self):
        if self.demo or not self.monitoring or self.isMinimized():
            if self.traces[0] or self.live.reader:
                for trace in self.traces:
                    trace.clear()
                live.reset(self)
            self.last_cpu = None
            return
        now = monitor.counters()
        memory = monitor.ram()
        self.traces[0].append(monitor.cpu_load(self.last_cpu, now))
        self.last_cpu = now
        self.traces[1].append(memory[0] if memory else None)
        self.memory = memory
        live.refresh(self)
        if self.current == "Overview" and hasattr(self, "charts"):
            self.update_charts()

    def navigate(self, name, index=None, animate=True):
        if self.current == "Live monitor" and name != self.current:
            self.live.stop()
        self.current = name
        if index is not None:
            self.index = index
        for page, btn in self.links.items():
            selected = page == name
            btn.setObjectName("active" if selected else "nav")
            btn.setIcon(icon(page, MINT if selected else DIM))
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if self.page:
            self.shell.removeWidget(self.page)
            self.page.hide()
            self.page.deleteLater()
        self.fit_sidebar()
        self.demo_btn.setIcon(icon("Demo"))
        self.theme_btn.setIcon(icon("moon" if graphics.light_mode else "sun"))
        self.theme_btn.setToolTip("Switch to dark theme" if graphics.light_mode else "Switch to light theme")
        self.demo_btn.setEnabled(not self.worker)
        frame, body = box(pad=(28, 24, 28, 25), gap=17)
        self.page = scroll(frame)
        self.shell.addWidget(self.page, 1)
        header = row(body, label(name, 27, TEXT, 700), None)
        if self.demo:
            header.addWidget(label("FICTIONAL DATA", 12, AMBER, 700))
        if self.worker:
            header.addWidget(button("Stop scan", self.stop_scan, "stop"))
        else:
            if self.checks and name != "Compare":
                header.addWidget(button("HTML", self.export, "save"))
                header.addWidget(button("PDF", lambda: self.export("pdf"), "pdf"))
            if not self.demo:
                header.addWidget(button("Scan again" if self.checks else "Run scan",
                                        self.start_scan, "play", "primary"))
        if self.worker and name != "Overview":
            caption = "Scanning   /   Showing previous results" if self.session else "Scan in progress   /   View progress"
            body.addWidget(button(caption, lambda: self.navigate("Overview"), "pulse"))
        if self.status and name == "Overview":
            body.addWidget(label(self.status, 14, AMBER, wrap=True))
        if name == "Overview" and self.releases.available:
            body.addWidget(button(f"Update available   /   {self.releases.available}   ·   View in Settings",
                                  lambda: self.navigate("Settings"), "arrow", "quiet"))
        {"Overview": self.overview, "Diagnostics": self.diagnostics, "Findings": self.findings,
         "Live monitor": lambda layout: live.page(self, layout),
         "History": lambda layout: history.page(self, layout),
         "Compare": self.compare, "Settings": self.settings}[name](body)
        if self.motion and animate:
            effect = QGraphicsOpacityEffect(frame)
            frame.setGraphicsEffect(effect)
            transition(frame, effect, b"opacity", 0.40, 1.0, 167)
            frame.tween.finished.connect(lambda: frame.setGraphicsEffect(None))

    def start_scan(self):
        if self.demo or self.worker:
            return
        approved = False
        if self.network:
            answer = QMessageBox.question(
                self, "Allow one connectivity test?",
                "Use the configured DNS resolver, HTTPS HEAD on port 443 and one ping per site?\n\n"
                + "\n".join(TARGETS) + "\n\nThese sites may see your public IP. No report data is sent."
                "\nChoose No for a local scan only.", QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                QMessageBox.No)
            if answer == QMessageBox.Cancel:
                return
            approved = answer == QMessageBox.Yes
            self.network = False
        self.status = ""
        self.worker = Scan(approved)
        self.worker.progress.connect(self.advance)
        self.worker.finished.connect(self.scanned)
        self.step = (0, main.CHECKS[0][0])
        self.navigate("Overview")
        self.worker.start()

    def advance(self, index, name):
        self.step = index, name
        if self.current != "Overview" or not self.worker:
            return
        if self.worker.isInterruptionRequested():
            self.headline.setText("Stopping after this check")
            return
        self.headline.setText(name)
        self.context.setText(f"Check {index+1} of 16   /   {index} processed")
        if self.motion:
            transition(self.bar, self.bar, b"value", self.bar.value(), index*100)
        else:
            self.bar.setValue(index*100)

    def stop_scan(self):
        if self.worker:
            self.worker.requestInterruption()
            self.advance(*self.step)

    def scanned(self):
        worker = self.worker
        self.worker = None
        worker.deleteLater()
        if self.closing:
            self.close()
            return
        if worker.result:
            self.session = worker.result
            self.index = 0
            self.status = ""
            if self.history_enabled:
                history.record(self)
        else:
            self.status = "Scan stopped. No partial report was saved."
            if self.session:
                self.status += " Showing the previous scan."
        self.navigate("Overview")

    def closeEvent(self, event):
        if self.worker:
            self.closing = True
            self.navigate("Overview", animate=False)
            self.stop_scan()
            event.ignore()
        else:
            self.timer.stop()
            self.releases.repeat.stop()
            live.reset(self)
            super().closeEvent(event)

    def toggle_demo(self):
        if self.worker:
            return
        if not self.demo:
            from tests.demo import examples, SCAN
            self.previous = self.session
            self.session = examples(), SCAN, 0
        else:
            self.session, self.previous = self.previous, None
        self.demo = not self.demo
        for trace in self.traces:
            trace.clear()
        self.last_cpu = None
        live.reset(self)
        self.setWindowTitle("PC Health Desk — Example" if self.demo else "PC Health Desk")
        self.status = ""
        self.comparison = None
        self.index = 0
        self.navigate("Overview")

    def overview(self, body):
        hero, strip = box(True, "hero", (25, 0, 0, 0), 0)
        body.addWidget(hero)
        info, summary = box(pad=(0, 17, 0, 17), gap=8)
        strip.addWidget(info, 6)
        strip.addWidget(Chip(self.motion, bool(self.worker)), 5)
        summary.addStretch()
        alerts = ranked(self.checks)
        if self.worker:
            tagline = "LOCAL + CONNECTIVITY" if self.worker.approved else "LOCAL SCAN"
            headline = self.step[1]
            context = ""
        elif self.checks:
            complete = sum(c.coverage == "Complete" for c in self.checks)
            stamp = self.session[1].astimezone().strftime("%d %b  ·  %H:%M")
            tagline = ("EXAMPLE   /   " if self.demo else "LAST SCAN   /   ") + stamp
            headline = (f"{len(alerts)} finding" + ("s" if len(alerts) != 1 else "") + " to review"
                        if alerts else "No findings flagged")
            context = f"{complete} complete   ·   {sum(c.coverage=='Partial' for c in self.checks)} partial   ·   {sum(c.coverage in ('Not applicable','Could not check') for c in self.checks)} skipped"
        else:
            tagline = "SYSTEM DIAGNOSTICS"
            headline = "Ready to scan"
            context = ("15 local checks and a connectivity prompt." if self.network else
                       "15 local checks. External tests are off.")
        summary.addWidget(label(tagline, 12, MINT, 700))
        self.headline = label(headline, 23 if self.worker else 29, TEXT, 700, True)
        summary.addWidget(self.headline)
        self.context = label(context, 15, DIM, wrap=True)
        summary.addWidget(self.context)
        if self.worker:
            self.bar = QProgressBar()
            self.bar.setRange(0, 1600)
            self.bar.setTextVisible(False)
            self.bar.setValue(self.step[0]*100)
            summary.addSpacing(7)
            summary.addWidget(self.bar)
            self.advance(*self.step)
        else:
            target = "Findings" if alerts else "Diagnostics"
            row(summary, button("Review findings" if alerts else "Explore checks",
                                lambda: self.navigate(target), "arrow", "quiet", MINT), None)
        summary.addStretch()

        if self.demo:
            sample = self.checks[3].tables[0].rows
            drive = self.checks[1].tables[0].rows[0]
            row(body, label("Example readings", 19, TEXT, 600), None,
                label("One sample   /   " + sample[0][2], 13, DIM))
            cards = row(body, gap=13)
            for glyph, name, value, color in [
                ("cpu", "CPU", sample[0][1], MINT),
                ("ram", "Memory", sample[1][1], BLUE),
                ("disk", "Windows drive", drive[3] + " GiB free", AMBER),
            ]:
                card, column = box(kind="card", pad=16, gap=8)
                cards.addWidget(card, 1)
                row(column, symbol(glyph, color), label(name, 14, TEXT, 600), None)
                column.addWidget(label(value, 17, TEXT, 600, True))
            row(body, label("Example findings", 19, TEXT, 600), None,
                label("Simulated scan", 13, AMBER))
        elif self.monitoring:
            row(body, label("Live performance", 19, TEXT, 600), None,
                label("●  60 s", 13, MINT), button("Live monitor", lambda: self.navigate("Live monitor"), "arrow", "quiet"))
            self.resources(body)
        else:
            body.addWidget(button("Live readings paused    ·    Resume", self.resume, "play"))
        if self.checks and not self.worker:
            if not self.demo:
                row(body, label("Scan results", 19, TEXT, 600), None,
                    button("Save snapshot", lambda: self.export("snapshot"), "save", "quiet"))
            self.highlights(body, alerts)
        else:
            row(body, label("Diagnostic coverage", 19, TEXT, 600), None,
                button("Scan options", lambda: self.navigate("Settings"), "Settings", "quiet"))
            card, groups = box(kind="card", pad=(16, 8, 16, 8), gap=0)
            body.addWidget(card)
            for i, (name, glyph, indices) in enumerate(GROUPS):
                if i:
                    groups.addWidget(line())
                go = button(name, lambda k=indices[0]: self.navigate("Diagnostics", k), glyph, "row", MINT)
                go.setFixedWidth(175)
                extra = "  ·  1 optional" if i == 4 else ""
                row(groups, go, label(f"{len(indices)} checks" + extra, 13, DIM), None,
                    button("View", lambda k=indices[0]: self.navigate("Diagnostics", k), "next", "quiet"))
        body.addStretch()

    def resources(self, body):
        layout = row(body, gap=13)
        self.charts = []
        for name, glyph, color in [("CPU", "cpu", MINT), ("Memory", "ram", BLUE),
                                   ("Windows drive", "disk", AMBER)]:
            card, part = box(kind="card", pad=(17, 14, 17, 14), gap=5)
            layout.addWidget(card, 1)
            row(part, symbol(glyph, color), label(name, 14, TEXT, 600), None)
            value = label("—", 26, TEXT, 600)
            value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            part.addWidget(value)
            part.addStretch()
            if glyph != "disk":
                graph = Trace(color)
            else:
                graph = QProgressBar()
                graph.setTextVisible(False)
                graph.setRange(0, 1000)
                graph.setStyleSheet("QProgressBar::chunk{background:#ffc476;border-radius:3px}")
                part.addSpacing(12)
            part.addWidget(graph)
            if glyph == "disk":
                part.addSpacing(17)
            note = label("", 12, DIM)
            note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            part.addWidget(note)
            self.charts.append((value, graph, note))
        self.update_charts()

    def update_charts(self):
        for i, history in enumerate(self.traces):
            value, plot, note = self.charts[i]
            latest = history[-1] if history else None
            value.setText(f"{latest:.1f}%" if latest is not None else "—")
            plot.refresh(history, self.motion)
            if latest is None:
                note.setText("Waiting for samples")
            elif i == 0:
                note.setText(f"{os.cpu_count() or '—'} logical processors")
            else:
                note.setText(f"{self.memory[1]*latest/100:.1f} / {self.memory[1]:.1f} GiB used")
        value, bar, note = self.charts[2]
        volume = monitor.storage()
        bar.setVisible(bool(volume))
        if volume:
            drive, free, total = volume
            value.setText(f"{free:.1f} GiB")
            note.setText(f"Free of {total:.1f} GiB   ·   {drive}")
            bar.setValue(round(1000 * (1 - free/total)))
            bar.setToolTip(f"{100*(1-free/total):.1f}% used")
        else:
            value.setText("—")
            note.setText("Storage unavailable")

    def resume(self):
        self.monitoring = True
        self.navigate("Overview")

    def highlights(self, body, alerts):
        for finding in alerts[:3]:
            panel, part = box(kind="card", pad=(18, 12, 16, 14), gap=6)
            body.addWidget(panel)
            index = next(i for i, c in enumerate(self.checks) if finding in c.findings)
            row(part, label(finding.severity.upper(), 12, tone(finding.severity), 700),
                label(finding.title, 16, TEXT, 600, True), None,
                button("Details", lambda k=index: self.navigate("Diagnostics", k), "next", "quiet"))
            part.addWidget(label(finding.observed, 14, DIM, wrap=True))
        if not alerts:
            body.addWidget(label("No issues detected in the checks completed. Review coverage for gaps.", 14, DIM, wrap=True))
        row(body, button("All findings and gaps", lambda: self.navigate("Findings"), "arrow", "quiet"), None)

    def diagnostics(self, body):
        split = row(body, gap=18)
        panel, menu = box(kind="card", pad=9, gap=2)
        panel.setFixedWidth(225)
        split.addWidget(panel, 0, Qt.AlignTop)
        for group, _, indexes in GROUPS:
            menu.addWidget(label("   " + group.upper(), 11, DIM, 700))
            for i in indexes:
                name = main.CHECKS[i][0]
                short = {2: "Crashes and restarts", 9: "Update and restart",
                         11: "Integrity history", 15: "External tests"}.get(i, name)
                item = button(short, lambda k=i: self.navigate("Diagnostics", k, False),
                              kind="active" if i == self.index else "row")
                item.setToolTip(name)
                item.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                item.setStyleSheet("padding:6px 8px; font-size:13px")
                if self.checks:
                    check = self.checks[i]
                    if check.findings or check.coverage != "Complete":
                        item.setIcon(icon("Findings" if check.findings else "clock",
                                          tone(check.severity if check.findings else check.coverage)))
                        item.setIconSize(item.iconSize() * 0.75)
                        item.setToolTip(f"{name} · {check.coverage}")
                menu.addWidget(item)
            menu.addSpacing(8)
        content, area = box(gap=13)
        split.addWidget(content, 1, Qt.AlignTop)
        name = main.CHECKS[self.index][0]
        if self.index in (0, 1, 3, 4, 5, 6, 14):
            description, text = box(gap=6)
            text.addWidget(label(name, 19, TEXT, 600, True))
            text.addWidget(label(HINTS[self.index], 14, DIM, wrap=True))
            row(area, description, Hardware(self.index, self.motion))
        else:
            title(area, name, HINTS[self.index])
        if not self.checks:
            area.addWidget(line())
            area.addWidget(label("Run a scan to see the evidence for this check.", 14, DIM, wrap=True))
            if not self.worker:
                row(area, button("Explore example", self.toggle_demo, "Demo"), None)
            return
        check = self.checks[self.index]
        row(area, label(check.coverage, 14, tone(check.coverage), 600),
            label(check.label, 14, tone(check.label), 600), None)
        area.addWidget(label(check.summary, 15, TEXT, wrap=True))
        for result in ranked([check]):
            self.finding(area, result)
        for gap in check.gaps:
            area.addWidget(label(gap, 14, AMBER, wrap=True))
        for table in check.tables:
            self.table(area, table)
        for note in check.notes:
            area.addWidget(label(note, 14, DIM, wrap=True))
        body.addStretch()

    def table(self, area, data):
        area.addWidget(label(data.title, 15, TEXT, 600, True))
        table = QTableWidget(len(data.rows), len(data.headers))
        table.setAccessibleName(data.title)
        table.setHorizontalHeaderLabels(data.headers)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(34)
        table.horizontalHeader().setMinimumSectionSize(84)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        for i, values in enumerate(data.rows):
            for j, field in enumerate(values):
                value = redact(field)
                item = QTableWidgetItem(value)
                item.setToolTip(value.replace("<", "‹"))
                if value in ("OK", "Problem", "Warning"):
                    item.setForeground(QColor(theme_color(tone(value))))
                table.setItem(i, j, item)
        table.resizeColumnsToContents()
        for j in range(table.columnCount()):
            table.setColumnWidth(j, min(375, table.columnWidth(j)+12))
        table.horizontalHeader().setStretchLastSection(True)
        table.setFixedHeight(50 + 34 * min(9, max(1, len(data.rows))))
        area.addWidget(table)

    def finding(self, area, result):
        panel, part = box(kind="card", pad=18, gap=9)
        area.addWidget(panel)
        row(part, label(result.severity.upper(), 12, tone(result.severity), 700), None,
            label(result.confidence + " confidence", 13, DIM))
        title(part, result.title)
        part.addWidget(label(result.observed, 15, TEXT, wrap=True))
        for info in [result.interpretation, result.alternatives, result.reason]:
            part.addWidget(label(info, 14, DIM, wrap=True))
        part.addWidget(line())
        part.addWidget(label("Next steps", 15, MINT, 600))
        for n, action in enumerate(result.steps, 1):
            part.addWidget(label(f"{n}.  {action}", 14, TEXT, wrap=True))
        part.addWidget(label("How to verify", 15, MINT, 600))
        part.addWidget(label(result.verify, 14, TEXT, wrap=True))

    def findings(self, body):
        if not self.checks:
            title(body, "No completed scan", "Run a scan or explore the fictional results to review findings and coverage gaps.")
            if not self.worker:
                row(body, button("Explore example", self.toggle_demo, "Demo"), None)
            body.addStretch()
            return
        alerts = ranked(self.checks)
        title(body, f"Priority findings  ·  {len(alerts)}",
              "Problems appear before warnings. Confidence, recurrence and recency break ties.")
        for alert in alerts:
            self.finding(body, alert)
        if not alerts:
            body.addWidget(label("No issues detected in the checks completed.", 15, MINT))
        body.addWidget(line())
        title(body, "Evidence gaps", "Select a check to see exactly what was available.")
        for i, check in enumerate(self.checks):
            if check.coverage != "Complete" or check.gaps:
                body.addWidget(button(f"{check.name}   /   {check.coverage}",
                                      lambda k=i: self.navigate("Diagnostics", k), "next", "row"))
        body.addStretch()

    def switch_theme(self):
        apply_style(QApplication.instance(), not graphics.light_mode)
        self.brand_name.setStyleSheet("color:" + theme_color(TEXT) + ";font-size:17px;font-weight:700;")
        self.release_changed()
        self.navigate(self.current, animate=False)

    def release_changed(self):
        if self.releases.available and self.releases.available != self.notified:
            self.notified = self.releases.available
            self.statusBar().setSizeGripEnabled(False)
            self.statusBar().showMessage(f"PC Health Desk {self.notified} is available. See Settings for the release.", 12000)
        color = theme_color(MINT if self.releases.available else DIM)
        self.version.setStyleSheet(f"color:{color};font-size:13px")
        self.version.setText("Update available" if self.releases.available else "v" + VERSION)
        if self.current == "Settings" and hasattr(self, "update_text"):
            self.update_text.setText(self.releases.status)
            self.update_link.setVisible(bool(self.releases.available))
            self.check_update.setEnabled(self.releases.queue is None)

    def ask_updates(self, repeat=False):
        if repeat and self.releases.repeat.isActive():
            self.releases.repeat.stop()
            self.repeat_btn.setText("Notify this session")
            return
        cadence = "now and every six hours until you exit" if repeat else "once"
        answer = QMessageBox.question(
            self, "Check GitHub for updates?",
            f"Contact api.github.com {cadence} for the latest PC Health Desk release? "
            "GitHub can see your public IP. No reports or identifiers are sent. "
            "The app never downloads or installs updates automatically.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            if repeat:
                self.releases.repeat.start()
                self.repeat_btn.setText("Stop notifications")
            self.releases.start()

    def settings(self, body):
        row(body, label("Appearance", 19, TEXT, 600), None,
            button("Dark theme" if graphics.light_mode else "Light theme", self.switch_theme,
                   "moon" if graphics.light_mode else "sun"))
        title(body, "Scan options", "Settings apply to this session. History is " +
              ("enabled for completed scans." if self.history_enabled else "off. Use History to opt in."))
        card, options = box(kind="card", pad=20, gap=10)
        body.addWidget(card)
        for key, name, detail in [
            ("network", "Ask about external connectivity on the next scan",
             "One DNS lookup, HTTPS HEAD and ping per site. " + ", ".join(TARGETS) +
             ". Requires a separate confirmation. No report data is sent."),
            ("monitoring", "Show live resource usage",
             "Sample CPU, RAM, disk throughput and Windows drive space locally. Live graphs stay in memory."),
            ("motion", "Interface animations",
             "Animate the circuit illustration, page transitions, chart updates and scan progress.")]:
            option = QCheckBox(name)
            option.setChecked(getattr(self, key))
            option.setEnabled(key != "network" or not self.worker)
            option.toggled.connect(lambda enabled, field=key: self.set_option(field, enabled))
            options.addWidget(option)
            options.addWidget(label(detail, 14, DIM, wrap=True))
            if key != "motion":
                options.addWidget(line())
        title(body, "Export folder", "Choose an existing local folder for HTML, PDF and snapshot exports. "
              "Avoid cloud sync. Personal reports can include hardware details and application names.")
        edit = QLineEdit(self.location)
        edit.setAccessibleName("Export folder")
        edit.textChanged.connect(lambda text: setattr(self, "location", text))
        def choose():
            folder = QFileDialog.getExistingDirectory(self, "Choose a local folder", os.getenv("LOCALAPPDATA", ""))
            if folder:
                edit.setText(str(Path(folder)))
        row(body, edit, button("Browse", choose, "folder"))
        title(body, "Release notifications", "Optional checks contact api.github.com. Session notifications repeat every six hours.")
        self.update_text = label(self.releases.status, 14, DIM, wrap=True)
        body.addWidget(self.update_text)
        self.check_update = button("Check once", self.ask_updates, "scan")
        self.repeat_btn = button("Stop notifications" if self.releases.repeat.isActive() else "Notify this session",
                                 lambda: self.ask_updates(True))
        self.update_link = button("Open GitHub", self.open_release, "arrow", "quiet")
        row(body, self.check_update, self.repeat_btn, self.update_link, None)
        self.release_changed()
        body.addWidget(label("PC Health Desk  " + VERSION + "   /   Windows x64   /   Python and Qt for Python",
                             13, DIM, wrap=True))
        row(body, button("Third-party notices", self.notices, "folder", "quiet"), None)
        body.addStretch()

    def open_release(self):
        try:
            os.startfile(releases.PUBLIC)
        except OSError:
            QMessageBox.warning(self, "Cannot open browser", releases.PUBLIC)

    def notices(self):
        folder = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "licenses"
        try:
            os.startfile(str(folder))
        except OSError:
            QMessageBox.warning(self, "Notices unavailable", "See the licenses folder in the source archive.")

    def set_option(self, name, value):
        setattr(self, name, value)
        if name == "monitoring":
            live.reset(self)
            for history in self.traces:
                history.clear()
            self.last_cpu = None
            if value:
                self.sample()

    def compare(self, body):
        title(body, "Compare two snapshots", "Choose snapshots from the same PC, older first. This reads local files only.")
        card, inputs = box(kind="card", pad=18, gap=9)
        body.addWidget(card)
        edits = []
        for i, caption in enumerate(("Earlier scan", "Later scan")):
            inputs.addWidget(label(caption, 14, TEXT, 600))
            edit = QLineEdit("" if self.demo else self.compare_paths[i])
            edits.append(edit)
            edit.setAccessibleName(caption)
            edit.setPlaceholderText("Select a .phd.json snapshot")
            def browse(k=i):
                path, _ = QFileDialog.getOpenFileName(self, "Choose a snapshot", os.getenv("LOCALAPPDATA", ""),
                                                       "PC Health Desk (*.phd.json)")
                if path:
                    edits[k].setText(str(Path(path)))
            def changed(text, k=i):
                self.compare_paths[k] = text
                if self.comparison:
                    self.comparison = None
                    results.hide()
            edit.textChanged.connect(changed)
            select = button("Browse", browse, "folder")
            select.setDisabled(self.demo)
            edit.setDisabled(self.demo)
            row(inputs, edit, select)
        if self.demo:
            row(inputs, button("Compare example snapshots", lambda: self.read_pair(True), "Compare", "primary"), None)
        else:
            row(inputs, button("Compare files", self.read_pair, "Compare", "primary"),
                button("Try sample pair", lambda: self.read_pair(True), "Demo", "quiet"), None)
        results, layout = box(gap=12)
        body.addWidget(results)
        if self.comparison:
            shown = self.comparison
            tables, interval, fake, ticket = shown
            if fake:
                layout.addWidget(label("DEMO   /   FICTIONAL SNAPSHOTS", 12, AMBER, 700))
            layout.addWidget(label(interval, 14, DIM, wrap=True))
            for table in tables:
                self.table(layout, table)
            if not tables:
                layout.addWidget(label("No alerts or meaningful changes in the saved fields.", wrap=True))

            def copy_ticket():
                if self.comparison is not shown:
                    return
                try:
                    clipboard = QApplication.clipboard()
                    if clipboard is None:
                        raise RuntimeError
                    clipboard.setText(ticket)
                    if clipboard.text() != ticket:
                        raise RuntimeError
                except (RuntimeError, OSError):
                    copy_btn.setText("Copy ticket summary")
                    copy_btn.setAccessibleDescription("")
                    QMessageBox.warning(self, "Copy failed", "Clipboard unavailable. Please try again.")
                    return
                copy_btn.setText("Ticket summary copied")
                copy_btn.setAccessibleDescription("Copied to clipboard. Review before sharing.")

            copy_btn = button("Copy ticket summary", copy_ticket)
            copy_btn.setToolTip("Copy plain text to the system clipboard. Review before sharing.")
            row(layout, button("Save comparison", lambda: self.export("comparison"), "save"), copy_btn, None)
        else:
            layout.addWidget(label("After a scan, choose Save snapshot on Overview. Keep both files in a private local folder.", 14, DIM, wrap=True))
        body.addStretch()

    def read_pair(self, sample=False):
        try:
            if sample:
                from tests.demo import example_pair
                first, last = example_pair()
            else:
                first, last = (snapshots.load_snapshot(path) for path in self.compare_paths)
            self.comparison = snapshots.comparison_details(first, last)
        except (OSError, ValueError, RecursionError, OverflowError):
            QMessageBox.warning(self, "Cannot compare", "Select two valid local .phd.json files, older first. "
                                "Keep demo and real files separate. Avoid sync folders and links.")
            return
        self.navigate("Compare")

    def export(self, kind="report"):
        try:
            folder, cloud = destination(self.location)
            if cloud:
                raise ValueError
            if kind == "comparison":
                content = comparison_html(*self.comparison[:3])
                stamp = datetime.now(timezone.utc)
            else:
                checks, stamp, elapsed = self.session
                if kind == "pdf":
                    content = pdf_report.render(checks, stamp, elapsed, demo=self.demo)
                elif kind == "snapshot":
                    content = json.dumps(snapshots.capture(checks, stamp, demo=self.demo), indent=2)
                else:
                    content = html_report(checks, stamp, elapsed, demo=self.demo)
            file = save(folder, content, stamp, kind=kind)
        except (ValueError, OSError, KeyError):
            QMessageBox.warning(self, "Unable to save", "In Settings, select an existing writable local folder outside cloud sync.")
            return
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Saved locally")
        dialog.setTextFormat(Qt.PlainText)
        dialog.setText(f"Saved in your export folder\n{file.name}\n\nReview before sharing.")
        dialog.setStandardButtons(QMessageBox.Close)
        show = dialog.addButton("Open folder", QMessageBox.ActionRole)
        view = dialog.addButton("Open report", QMessageBox.ActionRole) if file.suffix in (".html", ".pdf") else None
        dialog.exec()
        if dialog.clickedButton() and dialog.clickedButton() in (show, view):
            try:
                os.startfile(str(folder if dialog.clickedButton() == show else file))
            except OSError:
                QMessageBox.warning(self, "Folder unavailable", "Saved successfully. Open the export folder in Explorer.")


def application():
    app = QApplication.instance() or QApplication(["PC Health Desk"])
    app.setStyle("Fusion")
    apply_style(app, False)
    return app


def apply_style(app, light):
    graphics.light_mode = light
    app.setStyleSheet(stylesheet())
    palette = app.palette()
    for role, color in [(QPalette.Window, "#0f151f"), (QPalette.WindowText, TEXT),
                        (QPalette.Button, "#202d3c"), (QPalette.ButtonText, TEXT),
                        (QPalette.Base, "#17212e"), (QPalette.Text, TEXT),
                        (QPalette.PlaceholderText, DIM), (QPalette.Highlight, "#205c55"),
                        (QPalette.HighlightedText, "#ffffff")]:
        palette.setColor(role, QColor(theme_color(color)))
    app.setPalette(palette)
