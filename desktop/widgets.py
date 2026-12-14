"""Shared desktop layout and typography. All external text is rendered literally."""
import re
from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QSizePolicy, QScrollArea, QWidget)
from desktop.graphics import DIM, MINT, TEXT, INK, icon, theme_color

STYLE = """
QWidget { color:#eef4fa; font: 14px 'Segoe UI'; }
QMainWindow, QDialog, QMessageBox { background:#0f151f }
QFrame#sidebar { background:#121b27; border-right:1px solid #253140 }
QFrame#card { background:#17212e; border:1px solid #2a3748; border-radius:13px }
QFrame#hero { background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #172837,stop:1 #10282d);
              border:1px solid #2e4b50; border-radius:16px }
QFrame#rule { background:#2a3748; max-height:1px; min-height:1px }
QPushButton { background:#202d3c; border:1px solid #334455; border-radius:8px; padding:9px 15px;
              font:600 14px 'Segoe UI'; min-height:19px }
QPushButton:hover { background:#2a3c4e; border-color:#526579 }
QPushButton:pressed { background:#0c151e }
QPushButton#primary { background:#64ebc3; color:#0b211e; border-color:#64ebc3 }
QPushButton#primary:hover { background:#98f6d9; border-color:#94f5d9 }
QPushButton#primary:pressed { background:#39cfaa }
QPushButton#quiet, QPushButton#nav { background:transparent; border-color:transparent; color:#b0bfd1 }
QPushButton#nav { text-align:left; padding:11px 12px; font-size:15px }
QPushButton#quiet:hover, QPushButton#nav:hover { background:#1c2c3b; color:white }
QPushButton#active { text-align:left; padding:11px 12px; font-size:15px;
                     background:#163732; color:#79f6d1; border-color:#225047 }
QPushButton#row { background:transparent; text-align:left; border-color:transparent; font-weight:400 }
QPushButton#row:hover { background:#213241 }
QPushButton:disabled { color:#76889e; background:#1b2532; border-color:#253140 }
QPushButton:focus, QPushButton#nav:focus, QPushButton#quiet:focus, QPushButton#row:focus { border:1px solid #64ebc3 }
QScrollArea, QScrollArea > QWidget > QWidget { background:transparent; border:0 }
QScrollBar:vertical { width:10px; background:transparent; margin:1px }
QScrollBar:horizontal { height:10px; background:transparent }
QScrollBar::handle { background:#405064; border-radius:4px; min-height:30px; min-width:30px }
QScrollBar::handle:hover { background:#5d748c }
QScrollBar::add-line, QScrollBar::sub-line { height:0; width:0 }
QScrollBar::add-page, QScrollBar::sub-page { background:transparent }
QToolTip { color:#eef4fa; background:#243447; border:1px solid #41536a; padding:5px }
QProgressBar { background:#2a4050; border:0; border-radius:3px; max-height:6px; min-height:6px }
QProgressBar::chunk { background:#64ebc3; border-radius:3px }
QLineEdit, QComboBox { background:#101924; border:1px solid #35465a; border-radius:7px;
                       padding:9px; selection-background-color:#205c55 }
QLineEdit:focus, QComboBox:focus { border-color:#64ebc3 }
QComboBox QAbstractItemView { background:#17212e; selection-background-color:#205c55 }
QCheckBox { spacing:12px; padding:5px 0; font-weight:600 }
QCheckBox::indicator { width:18px; height:18px; border:1px solid #53697d; border-radius:5px; background:#101924 }
QCheckBox::indicator:checked { background:#64ebc3; border:4px solid #285c56; width:12px; height:12px }
QCheckBox::indicator:hover { border-color:#64ebc3 }
QTableWidget { background:#121b27; alternate-background-color:#17232f; gridline-color:#2b3949;
               border:1px solid #304051; border-radius:6px; selection-background-color:#205c55 }
QHeaderView::section { color:#b6c9dc; background:#202e3e; padding:6px; border:0; font-weight:600 }
"""


def stylesheet():
    css = re.sub(r"#[\da-f]{6}\b", lambda match: theme_color(match[0]), STYLE)
    return css.replace("color:white", "color:" + theme_color(TEXT))


def box(horizontal=False, kind="", pad=0, gap=10):
    frame = QFrame()
    frame.setObjectName(kind)
    layout = (QHBoxLayout if horizontal else QVBoxLayout)(frame)
    layout.setSpacing(gap)
    layout.setContentsMargins(*((pad,)*4 if isinstance(pad, int) else pad))
    return frame, layout


def label(text, size=14, color=TEXT, weight=400, wrap=False):
    widget = QLabel()
    widget.setTextFormat(Qt.PlainText)
    widget.setText(str(text))
    widget.setWordWrap(wrap)
    widget.setStyleSheet(f"color:{theme_color(color)}; font-size:{size}px; font-weight:{weight}; background:transparent")
    if wrap:
        widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
        widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
    return widget


def button(text, action, glyph=None, kind="", tone=None):
    item = QPushButton(("  " if glyph and text else "") + text)
    item.setObjectName(kind)
    item.setCursor(Qt.PointingHandCursor)
    if glyph:
        item.setIcon(icon(glyph, tone or (INK if kind == "primary" else DIM)))
        item.setIconSize(QSize(19, 19))
    item.clicked.connect(lambda checked=False: action())
    return item


def line():
    return box(kind="rule")[0]


def row(layout, *items, gap=10):
    group = QHBoxLayout()
    group.setSpacing(gap)
    for item in items:
        if item is None:
            group.addStretch()
        else:
            group.addWidget(item)
    layout.addLayout(group)
    return group


def scroll(widget):
    area = QScrollArea()
    area.setWidgetResizable(True)
    # Size wrapped text at the real viewport width, not the sidebar's minimum.
    widget.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Ignored)
    area.setWidget(widget)
    area.setFrameShape(QFrame.NoFrame)
    return area


def title(layout, heading, sub=""):
    layout.addWidget(label(heading, 19, TEXT, 600))
    if sub:
        layout.addWidget(label(sub, 14, DIM, wrap=True))


def symbol(name, color=MINT, size=20):
    mark = QLabel()
    mark.setPixmap(icon(name, color).pixmap(size, size))
    mark.setFixedSize(size, size)
    return mark
