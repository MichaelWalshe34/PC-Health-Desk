"""Offline A4 report. Text and tables stay selectable, including across pages."""
from datetime import datetime

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QGuiApplication, QPageSize, QPainter,
    QPdfWriter, QPen, QPolygonF, QTextLayout, QTextOption,
)

from report import DEMO, EMPTY, ORDER, PRIVACY
from results import Check, VERSION, local_time, ranked, redact


NAVY = "#102D43"
TEAL = "#006B5A"
MUTED = "#445F72"
LINE = "#D6E1E7"
PAPER = "#F0F5F7"
TONE = {"Problem": "#A72736", "Warning": "#8E5100", "OK": TEAL}
# Coordinates are pixels at 144 dpi, two units per typographic point.
LEFT = 70
TOP = 112


def render(checks: list[Check], stamp: datetime, elapsed: float, demo=False) -> bytes:
    """Create a self-contained report in memory. Saving is an explicit caller action."""
    if not isinstance(QGuiApplication.instance(), QGuiApplication):
        raise ValueError("PDF export needs a graphical application.")
    buffer = QBuffer()
    if not buffer.open(QIODevice.WriteOnly):
        raise OSError("Could not start PDF export.")
    pdf = QPdfWriter(buffer)
    pdf.setPageSize(QPageSize(QPageSize.A4))
    pdf.setResolution(144)
    pdf.setPageMargins(QMarginsF())
    pdf.setCreator("PC Health Desk " + VERSION)
    pdf.setTitle("PC Health Desk · " + (DEMO if demo else "Windows diagnostics"))
    painter = QPainter(pdf)
    if not painter.isActive():
        raise OSError("Could not start PDF rendering.")
    try:
        report = _Report(pdf, painter, stamp, demo)
        report.summary(checks, elapsed)
        for index, check in enumerate(checks, 1):
            report.check(index, check)
    finally:
        painter.end()
    data = bytes(buffer.data())
    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        raise OSError("PDF export did not finish.")
    return data


class _Report:
    def __init__(self, pdf, painter, stamp, demo):
        self.pdf = pdf
        self.p = painter
        self.demo = demo
        self.timestamp = local_time(stamp)
        self.w = pdf.width() - 2 * LEFT
        self.bottom = pdf.height() - 105
        self.page = 0
        self.fonts = {}
        self.section = "Findings"
        self.start_page()

    def font(self, size, bold):
        key = (size, bold)
        if key not in self.fonts:
            font = QFont("Segoe UI")
            font.setPixelSize(size)
            if bold:
                font.setWeight(QFont.DemiBold)
            self.fonts[key] = font
        return self.fonts[key]

    def fill(self, x, y, width, height, color):
        self.p.fillRect(QRectF(LEFT+x, y, width, height), QColor(color))

    def text(self, x, y, value, size=19, color=NAVY, bold=False):
        self.p.setFont(self.font(size, bold))
        self.p.setPen(QColor(color))
        self.p.drawText(QPointF(LEFT+x, y+size), value)

    def wrap(self, value, width, size=19, bold=False):
        # Qt counts UTF-16 units. Draw the actual shaped lines to preserve
        # non-Latin glyphs and wrap even very long unbroken labels.
        layout = QTextLayout(redact(value), self.font(size, bold), self.pdf)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(width)
        layout.endLayout()
        return layout

    def draw_line(self, layout, index, x, y, color):
        self.p.setPen(QColor(color))
        layout.lineAt(index).draw(self.p, QPointF(LEFT+x, y))

    def start_page(self, continued=False):
        if self.page and not self.pdf.newPage():
            raise OSError("Could not add a report page.")
        self.page += 1
        self.y = TOP
        self.p.setPen(QPen(QColor(TEAL), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        self.p.drawPolyline(QPolygonF([QPointF(LEFT+x, 56+y) for x, y in
                                      [(0, 0), (10, 0), (16, -13), (24, 13), (30, 0), (40, 0)]]))
        self.text(54, 38, "PC Health Desk", 25, NAVY, True)
        self.text(257, 45, "v" + VERSION, 17, MUTED)
        if self.demo:
            self.fill(self.w-234, 38, 234, 37, "#FFE8B2")
            self.text(self.w-218, 43, DEMO, 18, "#754000", True)
        else:
            self.text(self.w-197, 43, "WINDOWS DIAGNOSTICS", 16, TEAL, True)
        self.fill(0, 88, self.w, 2, LINE)
        self.fill(0, self.bottom+15, self.w, 2, LINE)
        self.text(0, self.bottom+29, "Local scan   /   " + self.timestamp, 16, MUTED)
        self.text(self.w-108, self.bottom+29, f"Page  {self.page:02d}", 16, MUTED, True)
        self.text(0, self.bottom+55, PRIVACY, 15, MUTED)
        if continued:
            self.text(0, self.y, self.section + "   /   continued", 19, TEAL, True)
            self.y += 41

    def reserve(self, height):
        if self.y + height > self.bottom:
            self.start_page(True)

    def paragraph(self, text, color=NAVY, label="", size=19, bold=False):
        x = 195 if label else 0
        lines = self.wrap(text, self.w-x, size, bold)
        step = size + 8
        self.reserve(min(3, lines.lineCount()) * step)
        if label:
            self.text(0, self.y, label, 18, TEAL, True)
        for i in range(lines.lineCount()):
            self.reserve(step)
            self.draw_line(lines, i, x, self.y, color)
            self.y += step
        self.y += 8

    def summary(self, checks, elapsed):
        findings = ranked(checks)
        self.fill(0, self.y, self.w, 130, NAVY)
        self.fill(0, self.y, 8, 130, "#36CBB1")
        self.text(30, self.y+19, "Windows diagnostics", 36, "white", True)
        duration = "Simulated scan" if self.demo else f"{elapsed:.1f} seconds"
        self.text(30, self.y+79, self.timestamp + "    /    " + duration, 19, "#DBE9F2")
        for i, level in enumerate(("Problem", "Warning")):
            count = sum(item.severity == level for item in findings)
            x = self.w - 292 + 148*i
            self.text(x, self.y+18, str(count), 36, "#ABF6DE", True)
            self.text(x, self.y+79, level if count == 1 else level+"s", 19, "white")
        self.y += 130
        complete = sum(c.coverage == "Complete" for c in checks)
        partial = sum(c.coverage == "Partial" for c in checks)
        skipped = len(checks) - complete - partial
        self.fill(0, self.y, self.w, 57, "#E3F4F0")
        self.text(30, self.y+15, f"{len(checks)} checks    /    {complete} complete    /    "
                  f"{partial} partial    /    {skipped} skipped", 19, TEAL, True)
        self.y += 86
        self.text(0, self.y, "Most likely issues", 28, NAVY, True)
        self.y += 44
        self.paragraph(ORDER if findings else EMPTY, MUTED)
        for number, issue in enumerate(findings, 1):
            self.reserve(215)
            self.y += 16
            tone = TONE.get(issue.severity, NAVY)
            self.fill(0, self.y, self.w, 2, LINE)
            self.y += 15
            self.text(0, self.y+3, f"{number:02d}   /   {issue.severity.upper()}", 18, tone, True)
            title = self.wrap(issue.title, self.w-195, 23, True)
            for i in range(title.lineCount()):
                self.reserve(32)
                self.draw_line(title, i, 195, self.y, NAVY)
                self.y += 32
            context = issue.component
            if issue.latest and local_time(issue.latest) not in issue.observed:
                context += "   /   " + local_time(issue.latest)
            self.paragraph(context, MUTED, "Component", 17)
            self.paragraph(issue.observed, NAVY, "Observed", bold=True)
            self.paragraph(issue.interpretation + " " + issue.alternatives, NAVY, "Interpretation")
            self.paragraph(issue.confidence + " · " + issue.reason, NAVY, "Confidence")
            for i, action in enumerate(issue.steps, 1):
                self.paragraph(action, NAVY, f"Step {i}")
            self.paragraph(issue.verify, TEAL, "Verify")
        missing = [c for c in checks if c.coverage != "Complete"]
        if missing:
            self.reserve(135)
            self.y += 16
            self.fill(0, self.y, self.w, 2, LINE)
            self.y += 15
            self.text(0, self.y, "Coverage limits", 23, NAVY, True)
            self.y += 36
            for state in ("Partial", "Could not check", "Not applicable"):
                names = [c.name for c in missing if c.coverage == state]
                if names:
                    self.paragraph("   /   ".join(names), MUTED, state)
            self.paragraph("A missing reading cannot confirm a healthy result. Each check below "
                           "lists the evidence available at scan time.", MUTED)
        self.y += 20

    def check(self, index, check):
        # Avoid stranding a new heading with only one or two inventory rows.
        if self.y + (340 if check.tables else 150) > self.bottom:
            self.start_page()
        self.section = f"{index:02d}   /   " + redact(check.name)
        self.fill(0, self.y, self.w, 3, TEAL)
        self.y += 14
        self.text(0, self.y, self.section, 24, NAVY, True)
        status = "   /   ".join(filter(None, (check.label, check.coverage)))
        self.text(self.w-325, self.y+4, redact(status), 17, TONE.get(check.label, MUTED), True)
        self.y += 41
        self.paragraph(check.summary)
        for gap in check.gaps:
            self.paragraph(gap, TONE["Warning"], "Evidence gap", 18)
        for table in check.tables:
            self.table(table)
        for note in check.notes:
            self.paragraph(note, MUTED, size=17)
        self.y += 22

    def table(self, table):
        # Share spare space in proportion to the measured contents. The cap
        # stops one long value from squeezing every other column.
        columns = len(table.headers)
        if not 1 <= columns <= 12 or any(len(row) != columns for row in table.rows):
            raise ValueError("Invalid PDF table dimensions.")
        normal = QFontMetricsF(self.font(17, False), self.pdf)
        heavy = QFontMetricsF(self.font(17, True), self.pdf)
        widths = []
        for j, header in enumerate(table.headers):
            sample = [normal.horizontalAdvance(redact(r[j])) for r in table.rows[:25]]
            widths.append(26 + min(390, max([heavy.horizontalAdvance(redact(header)), *sample])))
        # Reserve a readable minimum even in a six-column event table.
        scale = (self.w - 64 * columns) / sum(widths)
        widths = [64 + width*scale for width in widths]
        heads = [self.wrap(h, w-20, 17, True) for h, w in zip(table.headers, widths)]
        height = 14 + max(h.lineCount() for h in heads) * 23
        if height > 400:
            raise ValueError("PDF table header exceeds page limits.")

        def band(layouts, first, count, color, ink):
            self.fill(0, self.y, self.w, count*23+14, color)
            x = 10
            for cell, width in zip(layouts, widths):
                for k in range(first, min(first+count, cell.lineCount())):
                    self.draw_line(cell, k, x, self.y+7+(k-first)*23, ink)
                x += width
            self.y += count*23 + 14

        def heading():
            self.y += 8
            self.text(0, self.y, redact(table.title), 20, NAVY, True)
            self.y += 37
            band(heads, 0, (height-14)//23, "#DDE9EF", NAVY)

        self.reserve(45+height+88)
        heading()
        for n, row in enumerate(table.rows):
            cells = [self.wrap(cell, w-20, 17) for cell, w in zip(row, widths)]
            length = max(1, max(c.lineCount() for c in cells))
            start = 0
            while start < length:
                capacity = (self.bottom-self.y-14)//23
                if capacity < min(length-start, 10):
                    self.start_page(True)
                    heading()
                    capacity = (self.bottom-self.y-14)//23
                count = min(length-start, capacity)
                band(cells, start, count, PAPER if n % 2 else "white", NAVY)
                start += count
        self.fill(0, self.y, self.w, 1, LINE)
        self.y += 17
