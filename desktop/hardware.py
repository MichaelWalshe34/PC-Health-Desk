"""Small hardware diagrams. Measurement bars only use readable scan values."""
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF

from desktop.graphics import AMBER, BLUE, MINT, Animated, theme_color, transition


class Hardware(Animated):
    def __init__(self, index, motion):
        super().__init__()
        self.index = index
        self.setFixedSize(108, 78)
        self.setAccessibleName("Illustration of " + {
            0: "a processor", 1: "storage", 3: "RAM", 4: "a solid-state drive",
            5: "a cooling fan", 6: "a battery", 14: "a network adapter",
        }[index])
        if motion:
            transition(self, self, b"phase", 0.0, 1.0, 3200 if index == 5 else 4700, True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(54, 39)
        accent = QColor(theme_color(MINT))
        second = QColor(theme_color(BLUE))
        faded = QColor(accent)
        faded.setAlpha(24)
        pen = QPen(accent, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(faded)
        if self.index == 5:
            p.drawRoundedRect(-32,-32,64,64,9,9)
            for x in (-26,26):
                for y in (-26,26):
                    p.drawEllipse(QPointF(x,y),1.2,1.2)
            p.drawEllipse(QPointF(), 26, 26)
            p.setBrush(accent)
            p.drawEllipse(QPointF(), 5, 5)
            p.rotate(360*self.phase)
            blade = QPainterPath(QPointF(0,-8))
            blade.cubicTo(1,-25, 9,-26, 15,-16)
            blade.quadTo(7,-15, 4,-7)
            blade.closeSubpath()
            for _ in range(7):
                p.drawPath(blade)
                p.rotate(360/7)
        elif self.index in (1,4):
            for y in (-17, 7):
                p.drawRoundedRect(-38,y,76,18,4,4)
                p.drawLine(-30,y+9,-10,y+9)
                for x in (18,28):
                    p.drawEllipse(QPointF(x,y+9),2,2)
            p.drawPolyline(QPolygonF([QPointF(-37,-15),QPointF(-26,-28),
                                      QPointF(25,-28),QPointF(37,-15)]))
        elif self.index == 3:
            p.rotate(-12)
            p.drawRoundedRect(-45,-16,90,32,4,4)
            for i in range(4):
                p.drawRoundedRect(-38+20*i,-10,15,19,2,2)
            p.setPen(QPen(QColor(theme_color(AMBER)),2))
            for i in range(-9,10):
                if i != 1:
                    p.drawLine(i*4,18,i*4,22)
        elif self.index == 6:
            p.drawRoundedRect(-39,-20,72,40,6,6)
            p.drawRoundedRect(37,-7,5,14,2,2)
            p.setBrush(accent)
            p.drawPolygon(QPolygonF([QPointF(x,y) for x,y in
                                     [(0,-14),(-12,1),(-4,1),(-6,13),(7,-2),(-1,-2)]]))
        elif self.index == 14:
            p.drawRoundedRect(-35,-3,70,25,5,5)
            for x in (-26,26):
                p.drawLine(x,-3,x,-22)
            for radius in (9,17,25):
                p.drawArc(QRectF(-radius,-radius-4,radius*2,radius*2),40*16,100*16)
            p.drawLine(-24,9,-8,9)
            p.drawEllipse(QPointF(20,10),3,3)
        else:
            p.drawRoundedRect(-24,-24,48,48,6,6)
            p.drawRoundedRect(-15,-15,30,30,3,3)
            for _ in range(4):
                for i in range(-2,3):
                    p.drawLine(7*i,-24,7*i,-31)
                p.rotate(90)
        if self.index != 5 and hasattr(self, "tween"):
            # A moving highlight, never a fabricated capacity or load reading.
            x = -48 + self.phase * 96
            p.setPen(QPen(second,1.2))
            p.drawLine(QPointF(x,-29), QPointF(x,29))
            p.setBrush(second)
            p.drawEllipse(QPointF(x,-29),2,2)
        p.end()
