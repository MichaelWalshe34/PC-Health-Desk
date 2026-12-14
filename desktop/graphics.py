"""Original line icons, animated circuit artwork and resource plots."""
import math
from PySide6.QtCore import Property, QEasingCurve, QPointF, QRectF, Qt, QPropertyAnimation
from PySide6.QtGui import (QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QRadialGradient)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

MINT = "#64ebc3"
BLUE = "#86b8ff"
INK = "#0b191b"
DIM = "#a2b1c3"
TEXT = "#eef4fa"
AMBER = "#ffc476"
RED = "#ff938d"
BORDER = "#293647"

# The same colour roles drive the style sheet and the custom-painted controls.
LIGHT = {
    TEXT: "#142c40", DIM: "#485f74", BLUE: "#1f5ead", INK: "#ffffff",
    MINT: "#006858", RED: "#af2441", AMBER: "#915008", BORDER: "#c4d5de",
    "#0f151f": "#eff4f7", "#121b27": "#ffffff", "#253140": "#d8e3eb",
    "#17212e": "#ffffff", "#2a3748": "#d3e0e7", "#172837": "#effdfa",
    "#10282d": "#c5f0eb", "#2e4b50": "#abdbd3", "#202d3c": "#ffffff",
    "#334455": "#bfcfd9", "#2a3c4e": "#e3eef4", "#526579": "#79929f",
    "#0c151e": "#cfe0eb", "#0b211e": "#ffffff", "#98f6d9": "#005648",
    "#94f5d9": "#005648", "#39cfaa": "#074f43", "#b0bfd1": "#3f5465",
    "#1c2c3b": "#edf3f7", "#163732": "#d4f5eb", "#79f6d1": "#006459",
    "#225047": "#a9e3d3", "#213241": "#edf6fa", "#76889e": "#64778a",
    "#1b2532": "#e8eff4", "#405064": "#aebfcc", "#5d748c": "#89a3b6",
    "#243447": "#ffffff", "#41536a": "#aac0cd", "#2a4050": "#d7e3ed",
    "#101924": "#f7fafc", "#35465a": "#b7cbd9", "#205c55": "#006858",
    "#53697d": "#7990a6", "#285c56": "#a1e3ce", "#17232f": "#f0f6fa",
    "#2b3949": "#cadbe5", "#b6c9dc": "#304a60", "#202e3e": "#e5edf2",
    "#2a3949": "#baccd8", "#32605d": "#84bbb5",
}
light_mode = False


def theme_color(color):
    return LIGHT.get(color.lower(), color) if light_mode else color

# 24-unit optical grid. All paths are application constants, never report data.
ICONS = {
    "Live monitor": "M2 4H22V18H2ZM9 21H15M5 11H8L10 7L13 15L15 11H19",
    "History": "M4 8A9 9 0 1 1 3 15M3 3V9H9M12 7V12L16 14",
    "pdf": "M5 2H14L19 7V22H5ZM14 2V7H19M8 12H16M8 16H13",
    "moon": "M20 15A9 9 0 0 1 9 3A9 9 0 1 0 20 15Z",
    "sun": "M17 12A5 5 0 1 1 16.99 12M12 2V4M12 20V22M2 12H4M20 12H22M5 5L6 6M18 18L19 19M5 19L6 18M18 6L19 5",
    "pulse": "M2 12H7L10 4L14 20L17 12H22",
    "Overview": "M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z",
    "Diagnostics": "M7 3H4Q2 3 2 5V8M17 3H20Q22 3 22 5V8M7 21H4Q2 21 2 19V16M17 21H20Q22 21 22 19V16M3 12H8L11 7L14 17L16 12H21",
    "Findings": "M12 3L22 20H2ZM12 9V13M12 16V16.4",
    "Compare": "M2 5H10V19H2ZM14 5H22V19H14ZM5 14V16M7 10V16M17 12V16M19 8V16",
    "Settings": "M3 6H7M11 6H21M3 12H14M18 12H21M3 18H5M9 18H21M7 4H11V8H7ZM14 10H18V14H14ZM5 16H9V20H5Z",
    "Demo": "M3 4H21V18H3ZM9 21H15M10 8L15 11L10 14Z",
    "save": "M12 3V15M7 10L12 15L17 10M4 15V20H20V15",
    "scan": "M5 9A8 8 0 1 1 5 16M5 4V9H10M10 10L15 12L10 15Z",
    "play": "M6 4L19 12L6 20Z",
    "stop": "M5 5H19V19H5Z",
    "arrow": "M4 12H20M14 6L20 12L14 18",
    "next": "M9 6L15 12L9 18",
    "back": "M15 6L9 12L15 18",
    "local": "M12 2L20 5V11Q20 18 12 22Q4 18 4 11V5ZM8 11L11 14L16 9",
    "cpu": "M5 5H19V19H5ZM9 9H15V15H9ZM9 2V5M15 2V5M9 19V22M15 19V22M2 9H5M2 15H5M19 9H22M19 15H22",
    "ram": "M2 6H22V17H2ZM6 10V13M10 10V13M14 10V13M18 10V13M5 17V20M9 17V20M15 17V20M19 17V20",
    "disk": "M3 12L6 4H18L21 12V19H3ZM3 12H21M6 15.5H7M10 15.5H11",
    "folder": "M2 5H9L11 8H22V20H2Z",
    "clock": "M12 3A9 9 0 1 1 11.99 3M12 7V12L16 14",
    "check": "M4 12L9 17L20 6",
    "net": "M12 3A9 9 0 1 1 11.99 3M3 12H21M12 3Q4 12 12 21Q20 12 12 3",
}


def icon(name, color=DIM):
    size = 256 if name == "brand" else 64
    tile = QPixmap(size, size)
    tile.fill(Qt.transparent)
    p = QPainter(tile)
    p.setRenderHint(QPainter.Antialiasing)
    if name == "brand":
        gradient = QLinearGradient(10, 0, 220, 255)
        gradient.setColorAt(0, QColor("#1d4253"))
        gradient.setColorAt(1, QColor("#081726"))
        p.setBrush(gradient)
        p.setPen(QPen(QColor("#45878a"), 5))
        p.drawRoundedRect(5, 5, size-10, size-10, 60, 60)
        p.scale(256/24, 256/24)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#66f2c9"), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in
                                  [(4, 9), (4, 7.5), (12, 3.5), (20, 7.5), (20, 9)]]))
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in
                                  [(4, 15), (4, 16.5), (12, 20.5), (20, 16.5), (20, 15)]]))
        p.setPen(QPen(QColor("#effffa"), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in
                                  [(3.5, 12), (8.6, 12), (10.5, 8), (13.5, 16), (15.4, 12), (20.5, 12)]]))
        p.end()
        return QIcon(tile)
    color = theme_color(color)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path d="{ICONS[name]}" fill="none" stroke="{color}" stroke-width="1.9" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    QSvgRenderer(svg.encode()).render(p, QRectF(0, 0, size, size))
    p.end()
    return QIcon(tile)


def transition(owner, target, field, start, end, duration=250, loop=False):
    """Retain one animation per owner so rapid interactions can interrupt it."""
    if getattr(owner, "tween", None):
        owner.tween.stop()
        owner.tween.deleteLater()
    tween = QPropertyAnimation(target, field, owner)
    owner.tween = tween
    tween.setDuration(duration)
    tween.setStartValue(start)
    tween.setEndValue(end)
    if loop:
        tween.setLoopCount(-1)
    else:
        tween.setEasingCurve(QEasingCurve.OutCubic)
    tween.start()


class Animated(QWidget):
    _phase = 0.0

    def set_phase(self, value):
        self._phase = value
        self.update()

    phase = Property(float, lambda self: self._phase, set_phase)


class Chip(Animated):
    """Layered isometric processor with travelling pulses on the board traces."""
    def __init__(self, motion, scanning):
        super().__init__()
        self.setFixedHeight(190)
        self.setMinimumWidth(170)
        self.setMaximumWidth(435)
        self.scanning = scanning
        if motion:
            transition(self, self, b"phase", 0.0, 1.0, 1800 if scanning else 6400, True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width()/2, 94)
        scale = min(1, self.width()/300)
        p.scale(scale, scale)
        haze = QRadialGradient(0, -2, 180)
        haze.setColorAt(0, QColor("#3930d8aa"))
        haze.setColorAt(1, QColor("#0018c49f"))
        p.fillRect(QRectF(-230, -100, 460, 200), haze)
        for side in [-1, 1]:
            for direction in [-1, 1]:
                p.save()
                p.scale(side, direction)
                for j in range(6):
                    x, y = 80-j*12, j*6
                    bend = 118 + 8*(5-j) + (14 if direction < 0 else 0)
                    path = QPainterPath(QPointF(x, y))
                    path.lineTo(bend-45, y+(bend-45-x)*0.5)
                    path.lineTo(bend, y+(bend-45-x)*0.5)
                    path.lineTo(228, y+(bend-45-x)*0.5 + (228-bend)*0.5)
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor(theme_color("#32605d")), 1))
                    p.drawPath(path)
                    node = path.pointAtPercent(0.59)
                    p.setBrush(QColor("#467979"))
                    p.drawEllipse(node, 2, 2)
                    if j % 2 == 0:
                        f = (self.phase + j/6 + side/9 + direction/11) % 1
                        spot = path.pointAtPercent(f)
                        p.setPen(Qt.NoPen)
                        p.setBrush(QColor("#405af4ce"))
                        p.drawEllipse(spot, 5, 5)
                        p.setBrush(QColor(theme_color(MINT)))
                        p.drawEllipse(spot, 2, 2)
                p.restore()

        def polygon(points, fill, edge):
            p.setPen(QPen(QColor(edge), 1.2))
            p.setBrush(QColor(fill))
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))

        def plate(y, width, height, face, edge):
            for sign, shade in [(-1, "#123537"), (1, "#1b5552")]:
                polygon([(0, y+width/2), (sign*width, y), (sign*width, y+height),
                         (0, y+width/2+height)], shade, edge)
            polygon([(0, y-width/2), (width, y), (0, y+width/2), (-width, y)], face, edge)

        plate(18, 94, 7, "#103034", "#36736c")
        for i in range(-7, 8):
            for sign in [-1, 1]:
                x = sign*(46 + 5*i)
                y = 18 + (94-abs(x))/2
                p.setPen(QPen(QColor("#63a89c"), 2))
                p.drawLine(QPointF(x, y+1), QPointF(x, y+6))
        lift = math.sin(self.phase * 2*math.pi)*3
        plate(5+lift, 85, 6, "#1b5751", "#53baa1")
        plate(-11+lift, 82, 8, "#163e40", "#56c9af")
        plate(-19+lift, 64, 6, "#235852", "#83ffe0")
        p.translate(0, -19+lift)
        p.scale(1, 0.5)
        p.rotate(45)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#9effe4"), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in
                                 [(-30, 0), (-16, 0), (-7, -21), (6, 21), (14, 0), (30, 0)]]))
        p.end()


class Trace(Animated):
    """Fixed 0–100% range. Gaps in sampling never become a zero reading."""
    def __init__(self, color):
        super().__init__()
        self.color = color
        self.values = []
        self.setFixedHeight(54)

    def refresh(self, values, motion):
        self.values = list(values)[-61:]
        if motion and len(self.values) > 1:
            transition(self, self, b"phase", 0.0, 1.0, 250)
        else:
            self.set_phase(1.0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        width, height = self.width()-10, self.height()-10
        p.translate(5, 5)
        p.setPen(QPen(QColor(theme_color("#2a3949")), 1, Qt.DotLine))
        for y in [0, height/2, height]:
            p.drawLine(QPointF(0, y), QPointF(width, y))
        color = QColor(theme_color(self.color))
        fill = QLinearGradient(0, 0, 0, height+12)
        fill.setColorAt(0, color.lighter(105))
        fill.setColorAt(1, QColor("transparent"))
        step = width/60
        active = None
        for i, value in enumerate(self.values):
            if value is None:
                active = None
                continue
            x = width - step*(len(self.values)-i-1)
            if i == len(self.values)-1 and i and self.values[i-1] is not None:
                value = self.values[i-1]*(1-self.phase) + value*self.phase
            y = height*(1-value/100)
            if active is not None:
                a, b = active
                p.setOpacity(0.34)
                p.setPen(Qt.NoPen)
                p.setBrush(fill)
                p.drawPolygon(QPolygonF([QPointF(a, b), QPointF(x, y), QPointF(x, height), QPointF(a, height)]))
                p.setOpacity(1)
                p.setPen(QPen(color, 2, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(a, b), QPointF(x, y))
            active = x, y
        if active:
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(*active), 3.5, 3.5)
        p.end()
