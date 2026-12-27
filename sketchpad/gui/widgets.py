# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Building blocks: typed value fields, track lane, waveform, time ruler, level meter."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF, QValidator
from PySide6.QtWidgets import (QButtonGroup, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMenu, QPushButton, QSizePolicy, QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from .. import drums, edit, mixer
from ..i18n import tr
from ..project import ROLES, role_name
from . import theme

HEADER_W = 306
LANE_H = 112
BIN = 128                      # samples per waveform point
GRIP_H = 15                    # the strip at the top of a recording that it is moved by
MIN_SPAN = 2.0                 # the closest zoom, seconds
MIN_DB, MAX_DB = -60.0, 24.0   # -60 dB is shown as 0 %


# ---- values --------------------------------------------------------------
def db_to_percent(db: float) -> int:
    """As the ear hears it: 100 % (0 dB) = the level the program chose for the track,
    50 % = half as loud (-10 dB), 200 % = twice as loud."""
    return 0 if db <= MIN_DB else round(100 * 2 ** (db / 10))


def percent_to_db(pct: float) -> float:
    return MIN_DB if pct <= 0 else max(MIN_DB, min(MAX_DB, round(10 * math.log2(pct / 100), 2)))


class _Field:
    """Enter confirms and gives the keyboard back to the window (Space = play);
    the mouse wheel scrolls the track list instead of changing values by accident."""

    def wheelEvent(self, e):
        e.ignore()

    def keyPressEvent(self, e):
        super().keyPressEvent(e)
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.clearFocus()
            e.accept()

    def focusInEvent(self, e):
        super().focusInEvent(e)
        if e.reason() in (Qt.FocusReason.MouseFocusReason, Qt.FocusReason.TabFocusReason,
                          Qt.FocusReason.BacktabFocusReason):
            QTimer.singleShot(0, self, self.selectAll)


class LevelField(_Field, QDoubleSpinBox):
    changed = Signal(float)           # dB

    def __init__(self, unit="%", most: float = MAX_DB, tip: str = ""):
        super().__init__()
        self.most, self.tip = most, tip
        self.setButtonSymbols(self.ButtonSymbols.NoButtons)
        self.setKeyboardTracking(False)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setFixedWidth(78)
        self._db = 0.0
        self.set_unit(unit)
        self.valueChanged.connect(self._typed)

    def set_unit(self, unit: str) -> None:
        self.unit = unit
        self.blockSignals(True)
        if unit == "%":
            self.setDecimals(0), self.setRange(0, db_to_percent(self.most)), self.setSingleStep(5)
            self.setSuffix(" %")
            self.setToolTip(tr("Type an exact level. 100 % is the level the program chose,\n50 % sounds half as loud, 200 % twice as loud."))
        else:
            self.setDecimals(1), self.setRange(MIN_DB, self.most), self.setSingleStep(0.5)
            self.setSuffix(" dB")
            self.setToolTip(tr("Type an exact level. 0 dB is the level the program chose."))
        if self.tip:
            self.setToolTip(self.tip)
        self.blockSignals(False)
        self.set_db(self._db)

    def set_db(self, db: float) -> None:
        self._db = db
        self.blockSignals(True)
        self.setValue(db_to_percent(db) if self.unit == "%" else db)
        self.blockSignals(False)

    def _typed(self, v: float) -> None:
        self._db = percent_to_db(v) if self.unit == "%" else v
        self.changed.emit(self._db)


class PanField(_Field, QSpinBox):
    """-100 (left) .. 100 (right), shown as 'L 50', '0', 'R 50'."""

    def __init__(self):
        super().__init__()
        self.setRange(-100, 100)
        self.setButtonSymbols(self.ButtonSymbols.NoButtons)
        self.setKeyboardTracking(False)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setFixedWidth(78)
        self.setToolTip(tr("Type an exact pan: L50, R50 or 0 for the middle"))

    def textFromValue(self, v: int) -> str:
        return "0" if v == 0 else f"{tr('L') if v < 0 else tr('R')} {abs(v)}"

    @staticmethod
    def parse(text: str) -> int | None:
        t = text.upper().replace("%", "").replace(" ", "")
        if t in ("C", "0"):
            return 0
        sign = 1
        for side, s in ((tr("L"), -1), (tr("R"), 1), ("L", -1), ("R", 1)):
            if t.startswith(side) or t.endswith(side):
                sign, t = s, t.strip(side)
                break
        try:
            v = sign * int(t)
        except ValueError:
            return None
        return v if -100 <= v <= 100 else None

    def valueFromText(self, text: str) -> int:
        v = self.parse(text)
        return self.value() if v is None else v

    def validate(self, text: str, pos: int):
        if self.parse(text) is not None:
            return QValidator.State.Acceptable, text, pos
        ok = all(c in "LRC0123456789-% " + tr("L") + tr("R") for c in text.upper()) and len(text) <= 7
        return (QValidator.State.Intermediate if ok else QValidator.State.Invalid), text, pos


class RoomField(_Field, QSpinBox):
    def __init__(self):
        super().__init__()
        self.setRange(0, 100)
        self.setButtonSymbols(self.ButtonSymbols.NoButtons)
        self.setKeyboardTracking(False)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setFixedWidth(78), self.setSuffix(" %")


class BarsField(_Field, QSpinBox):
    """Number of bars of drums; 0 is shown as a word (as long as the recording)."""

    def __init__(self):
        super().__init__()
        self.setRange(1, 500), self.setValue(16)
        self.setButtonSymbols(self.ButtonSymbols.NoButtons)
        self.setKeyboardTracking(False)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setFixedWidth(64)


class TempoField(_Field, QDoubleSpinBox):
    def __init__(self):
        super().__init__()
        self.setButtonSymbols(self.ButtonSymbols.NoButtons)
        self.setKeyboardTracking(False)
        self.setDecimals(1), self.setRange(30, 300)
        self.setSuffix(" BPM")
        self.setFixedWidth(98)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)


class Slider(QSlider):
    """Double-click returns to the default value."""

    def __init__(self, lo: int, hi: int, default: int = 0, snap: int = 0):
        super().__init__(Qt.Orientation.Horizontal)
        self.setRange(lo, hi)
        self.default, self.snap = default, snap
        self.setValue(default)

    def wheelEvent(self, e):
        e.ignore()

    def mouseDoubleClickEvent(self, e):
        self.setValue(self.default)

    def user_value(self) -> int:
        """The slider value, with a small catch zone around the default while dragging."""
        v = self.value()
        return self.default if self.isSliderDown() and abs(v - self.default) <= self.snap else v


class Knob(Slider):
    """The same value as a potentiometer. Drag up or down (Shift: finer), arrows, double-click: default."""
    SIZE = 46

    def __init__(self, lo: int, hi: int, default: int = 0, snap: int = 0):
        super().__init__(lo, hi, default, snap)
        self.setFixedSize(self.SIZE, self.SIZE)
        self._from = None                                  # (mouse, value) while turning

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._from = (e.globalPosition(), float(self.value()))
            self.setSliderDown(True)

    def mouseMoveEvent(self, e):
        if self._from is None:
            return
        at, v = self._from
        d = e.globalPosition() - at
        slow = 0.2 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1.0
        v += (d.x() - d.y()) / 160 * (self.maximum() - self.minimum()) * slow
        self._from = (e.globalPosition(), max(float(self.minimum()), min(float(self.maximum()), v)))
        self.setValue(round(self._from[1]))

    def mouseReleaseEvent(self, e):
        if self._from is not None:
            self._from = None
            self.setSliderDown(False)
            self.valueChanged.emit(self.value())           # what depends on it is shown exactly again

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c, r = QPointF(self.width() / 2, self.height() / 2), self.SIZE / 2 - 7
        if not self.isEnabled():
            p.setOpacity(0.45)

        def at(v, radius):
            a = math.radians(225 - 270 * (v - self.minimum()) / (self.maximum() - self.minimum()))
            return QPointF(c.x() + radius * math.cos(a), c.y() - radius * math.sin(a))
        for i in range(11):                                # the printed scale
            v = self.minimum() + (self.maximum() - self.minimum()) * i / 10
            p.setPen(QPen(QColor(theme.DIM), 1))
            p.drawLine(at(v, r + 3), at(v, r + 5))
        p.setPen(QPen(QColor(theme.ACCENT), 2))            # the default place
        p.drawLine(at(self.default, r + 3), at(self.default, r + 6.5))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 110))
        p.drawEllipse(c + QPointF(0, 2), r + 1, r + 1)
        g = QLinearGradient(c - QPointF(r, r), c + QPointF(r, r))
        g.setColorAt(0, QColor("#5a534b")), g.setColorAt(1, QColor("#141210"))
        p.setBrush(g), p.setPen(QPen(QColor(theme.ACCENT if self.hasFocus() else "#0d0b0a"), 1))
        p.drawEllipse(c, r, r)
        g = QLinearGradient(c - QPointF(r, r), c + QPointF(r, r))
        g.setColorAt(0, QColor("#b9b1a4")), g.setColorAt(0.5, QColor("#7f776b")), g.setColorAt(1, QColor("#4c463f"))
        p.setBrush(g), p.setPen(Qt.PenStyle.NoPen)          # the metal cap
        p.drawEllipse(c, r * 0.62, r * 0.62)
        p.setPen(QPen(QColor("#fff3d6"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(at(self.value(), r * 0.35), at(self.value(), r - 1.5))


def dial(*a, **k) -> Slider:
    """A slider, or a knob on the retro desk."""
    return Knob(*a, **k) if theme.DESK else Slider(*a, **k)


class Segments(QWidget):
    """A row of buttons where exactly one is on."""
    changed = Signal(str)

    def __init__(self, options: list[tuple], current: str):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0), row.setSpacing(1)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for i, (value, text, icon, tip) in enumerate(options):
            b = QPushButton(f" {text}" if icon else text)
            b.setObjectName("seg"), b.setCheckable(True), b.setToolTip(tip)
            b.setProperty("side", "left" if i == 0 else "right" if i == len(options) - 1 else "mid")
            if icon:
                b.setIcon(theme.icon(icon, theme.DIM, theme.ON_ACCENT))
            self.group.addButton(b)
            row.addWidget(b)
            self.buttons[value] = b
            b.clicked.connect(lambda _=False, v=value: self.changed.emit(v))
        self.set(current)

    def set(self, value: str) -> None:
        self.buttons.get(value, next(iter(self.buttons.values()))).setChecked(True)

    def value(self) -> str:
        return next(v for v, b in self.buttons.items() if b.isChecked())


class Instruments(Segments):
    """Guitar and bass at one click; the third button offers the rest and shows what was chosen."""
    REST = ("acoustic", "vocal", "keys", "drums", "other")

    def __init__(self, current: str = "guitar"):
        super().__init__([("guitar", tr("Guitar"), "guitar", tr("The next track is a guitar")),
                          ("bass", tr("Bass"), "bass", tr("The next track is a bass")),
                          ("other", tr("More"), "other", tr("Acoustic guitar, vocal, keys, drums or anything else"))], "guitar")
        self.more = self.buttons["other"]
        self.rest = "other"
        self.menu = QMenu(self)
        for r in self.REST:
            self.menu.addAction(theme.icon(r, theme.ROLE[r]), role_name(r), lambda r=r: self._pick(r))
        self.more.clicked.disconnect()
        self.more.clicked.connect(self._open)
        self.last = "guitar"
        for v in ("guitar", "bass"):
            self.buttons[v].clicked.connect(lambda _=False, v=v: (setattr(self, "last", v), self._own_name()))
        self.menu.aboutToHide.connect(self._closed)
        self.set(current)

    def _open(self) -> None:
        self.menu.popup(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def _closed(self) -> None:
        """Nothing was chosen: what was on before is on again. (The choice itself comes right after this.)"""
        self.buttons["other" if self.last in self.REST else self.last].setChecked(True)

    def _pick(self, role: str) -> None:
        self.set(role)
        self.changed.emit(role)

    def set(self, value: str) -> None:
        if value in self.REST and hasattr(self, "menu"):
            self.rest = self.last = value
            self.more.setIcon(theme.icon(value, theme.DIM, theme.ON_ACCENT))
            self.more.setText(" " + role_name(value))
            self.more.setChecked(True)
        else:
            self.last = value
            super().set(value)
            self._own_name()

    def _own_name(self) -> None:
        if hasattr(self, "more"):
            self.rest = "other"
            self.more.setIcon(theme.icon("other", theme.DIM, theme.ON_ACCENT)), self.more.setText(" " + tr("More"))

    def value(self) -> str:
        v = super().value()
        return self.rest if v == "other" else v


class Meter(QWidget):
    """Input level, one bar per channel, -60..0 dB. The clip light stays on for the take."""
    fed = Signal(list)                 # the same levels for a VU meter
    cleared = Signal()

    def __init__(self):
        super().__init__()
        self.setFixedHeight(30), self.setMinimumWidth(70)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(tr("Input level. Red on the right means the recording clips: turn the input down."))
        self.reset()

    def reset(self, channels: int = 1) -> None:
        self.db = [-60.0] * channels
        self.hot = [False] * channels
        self.cleared.emit()
        self.update()

    @property
    def clip(self) -> bool:
        return any(self.hot)

    def rest(self) -> None:
        """The take is over: empty bars, but the clip light stays."""
        self.db = [-60.0] * len(self.db)
        self.update()

    def feed(self, levels) -> None:
        self.fed.emit([float(v) for v in levels])
        if len(self.db) != len(levels):
            self.reset(len(levels))
        new = [max(-60.0, 20 * math.log10(max(float(v), 1e-6))) for v in levels]
        self.db = [max(n, d - 2.0) for n, d in zip(new, self.db)]      # fast up, slow down
        self.hot = [h or v >= 0.999 for h, v in zip(self.hot, levels)]
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        cols = -(-len(self.db) // 8)                       # a rehearsal room: up to eight bars under each other
        n, wide = -(-len(self.db) // cols), self.width() / cols
        gap = 4 if n <= 3 else 2 if n <= 5 else 1
        w, h = wide - (14 if cols == 1 else 16), min(9.0, (self.height() - gap * (n - 1)) / n)
        top = (self.height() - n * h - gap * (n - 1)) / 2
        for i, d in enumerate(self.db):
            left, y = i // n * wide, top + i % n * (h + gap)
            if theme.DESK and h >= 5:           # a row of small lamps
                total = max(1, int(w // 7))
                p.fillRect(QRectF(left - 2, y - 1.5, w + 18, h + 3), QColor("#15110e"))
                for s in range(total):
                    db = -60 + 60 * (s + 0.5) / total
                    col = QColor("#8fb457" if db < -12 else "#f2bd48" if db < -3 else "#d8402f")
                    p.fillRect(QRectF(left + s * 7, y, 5, h), col if d >= db else col.darker(420))
                p.fillRect(QRectF(left + w + 4, y, 10, h), QColor("#ff4a2e" if self.hot[i] else "#4a1f18"))
                continue
            p.setBrush(QColor(theme.LINE))
            p.drawRect(QRectF(left, y, w, h))
            x = w * (d + 60) / 60
            for lo, hi, col in ((-60, -12, theme.GOOD), (-12, -3, theme.WARN), (-3, 0, theme.REC)):
                a, b = w * (lo + 60) / 60, w * (hi + 60) / 60
                if x > a:
                    p.setBrush(QColor(col))
                    p.drawRect(QRectF(left + a, y, min(x, b) - a, h))
            p.setBrush(QColor(theme.REC if self.hot[i] else theme.LINE))
            p.drawRect(QRectF(left + w + 4, y, 10, h))


class VU(QWidget):
    """A VU meter with a needle, for the retro desk. 0 VU = -12 dBFS peak, about where a take should be;
    the needle is slow on purpose, as on the real ones, and the lamp lights when the signal clips."""
    MARKS = ((-20, "20"), (-10, "10"), (-7, "7"), (-5, "5"), (-3, "3"), (-1, ""), (0, "0"), (1, ""), (2, ""), (3, "3"))
    ZERO = 10 ** (-12 / 20)
    _face: dict = {}

    def __init__(self, text: str, tip: str):
        super().__init__()
        self.text = text
        self.setFixedSize(132, 80), self.setToolTip(tip), self.setAccessibleName(tip)
        self.to = self.at = 0.0                            # amplitude, 1 = 0 VU
        self.lamp = 0
        self.latch = self.clipped = False                  # latch: the lamp stays on until clear()
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self._move)

    def feed(self, level: float) -> None:
        self.to = level / self.ZERO
        if level >= 0.999:
            self.lamp, self.clipped = 40, self.latch
        if (self.to > 0.02 or self.lamp) and not self.timer.isActive():
            self.timer.start()

    def clear(self) -> None:
        self.lamp, self.clipped = 0, False
        self.update()

    def _move(self) -> None:
        old, lit = self._angle(self.at), self.lamp > 0
        self.at += (self.to - self.at) * (0.3 if self.to > self.at else 0.17)
        self.to *= 0.6                                     # falls back when nothing more comes
        self.lamp = max(0, self.lamp - 1)
        if self.at < 0.01 and self.to < 0.01 and not self.lamp:
            self.at = 0.0
            self.timer.stop()
        if abs(self._angle(self.at) - old) > 0.2 or not self.at or lit != (self.lamp > 0):
            self.update()

    @staticmethod
    def _angle(v: float) -> float:
        """Degrees from the middle: the scale of a VU meter follows the voltage, +3 VU is at the end."""
        return -46 + 92 * min(1.06, max(0.0, v) / 10 ** (3 / 20))

    def _point(self, v: float, r: float) -> QPointF:
        a = math.radians(self._angle(v))
        return QPointF(self.width() / 2 + r * math.sin(a), 90 - r * math.cos(a))

    def _picture(self) -> QPixmap:
        k = self.devicePixelRatioF()
        if (self.text, k) in VU._face:
            return VU._face[self.text, k]
        w, h = self.width(), self.height()
        pm = QPixmap(int(w * k), int(h * k))
        pm.setDevicePixelRatio(k), pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#0b0908"), 1)), p.setBrush(QColor("#171310"))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 4, 4)
        g = QLinearGradient(0, 4, 0, h - 4)
        g.setColorAt(0, QColor("#fff1c4")), g.setColorAt(0.6, QColor("#f6d98e")), g.setColorAt(1, QColor("#dba94e"))
        p.setPen(QPen(QColor("#6b4e1c"), 1)), p.setBrush(g)
        p.drawRoundedRect(QRectF(4.5, 4.5, w - 9, h - 9), 3, 3)
        ink, red = QColor("#2a2016"), QColor("#b3261a")
        f = QFont(self.font())
        f.setPixelSize(9), f.setBold(True)
        p.setFont(f), p.setBrush(Qt.BrushStyle.NoBrush)
        for a, b, col, width in ((0.0, 1.0, ink, 1.2), (1.0, 10 ** (3 / 20), red, 3.0)):
            p.setPen(QPen(col, width))
            pts = [self._point(a + (b - a) * i / 24, 62) for i in range(25)]
            p.drawPolyline(QPolygonF(pts))
        for db, text in self.MARKS:
            v = 10 ** (db / 20)
            p.setPen(QPen(red if db > 0 else ink, 1.2))
            p.drawLine(self._point(v, 62), self._point(v, 67))
            if text:
                q = self._point(v, 74)
                p.drawText(QRectF(q.x() - 10, q.y() - 6, 20, 12), Qt.AlignmentFlag.AlignCenter, text)
        p.setPen(ink)
        f.setPixelSize(13)
        p.setFont(f)
        p.drawText(QRectF(0, 40, w, 16), Qt.AlignmentFlag.AlignCenter, "VU")
        f.setPixelSize(9)
        p.setFont(f)
        p.drawText(QRectF(10, h - 18, w - 34, 12), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text)
        p.end()
        VU._face[self.text, k] = pm
        return pm

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(0, 0, self._picture())
        lit, at = self.lamp or self.clipped, QPointF(self.width() - 15, self.height() - 13)
        if lit:
            p.setPen(Qt.PenStyle.NoPen)
            for r in (9, 7.5, 6):
                p.setBrush(QColor(255, 60, 30, 70)), p.drawEllipse(at, r, r)
        p.setPen(QPen(QColor("#4a1a12"), 1)), p.setBrush(QColor("#ff4a2e" if lit else "#7c3a2c"))
        p.drawEllipse(at, 4.5 if lit else 4, 4.5 if lit else 4)
        p.setClipRect(QRectF(5, 5, self.width() - 10, self.height() - 10))
        p.setPen(QPen(QColor(0, 0, 0, 45), 2.2))
        p.drawLine(QPointF(self.width() / 2 + 2, 92), self._point(self.at, 66) + QPointF(2, 2))
        p.setPen(QPen(QColor("#14100c"), 1.5))
        p.drawLine(QPointF(self.width() / 2, 90), self._point(self.at, 66))
        p.setPen(Qt.PenStyle.NoPen), p.setBrush(QColor("#171310"))
        p.drawEllipse(QPointF(self.width() / 2, 84), 13, 13)


class Case(QWidget):
    """What the window stands in: nothing special, or on the retro desk a metal plate between two wooden sides."""
    SIDE = 14

    def __init__(self):
        super().__init__()
        self._wood: QPixmap | None = None

    def paintEvent(self, e):
        if not theme.DESK:
            return
        h = self.height()
        if self._wood is None or self._wood.height() != h:
            self._wood = QPixmap(self.SIDE, h)
            g = QLinearGradient(0, 0, self.SIDE, 0)
            g.setColorAt(0, QColor("#7a4826")), g.setColorAt(0.7, QColor("#5d3519")), g.setColorAt(1, QColor("#2c180b"))
            p = QPainter(self._wood)
            p.fillRect(self._wood.rect(), g)
            grain = np.random.default_rng(7)
            for x, dark in zip(grain.uniform(0, self.SIDE, 16), grain.integers(20, 70, 16)):
                p.setPen(QPen(QColor(30, 14, 4, int(dark)), 1))
                shift = grain.uniform(0, 6.3)
                p.drawPolyline(QPolygonF([QPointF(x + 1.6 * math.sin(y / 90 + shift), y) for y in range(0, h + 12, 12)]))
            p.end()
        p = QPainter(self)
        g = QLinearGradient(0, 0, self.width(), 0)         # the light on the metal, which the style sheet lays under it
        for at, a in zip(theme.SHEEN, theme.DESK["sheen"]):
            g.setColorAt(at, QColor(255, 255, 255, a))
        p.fillRect(e.rect(), g)
        p.drawPixmap(0, 0, self._wood)
        p.translate(self.width(), 0), p.scale(-1, 1)
        p.drawPixmap(0, 0, self._wood)


# ---- timeline --------------------------------------------------------------
class Timeline:
    """What all lanes and the ruler share: visible length, cursor and bar lines."""

    def __init__(self):
        self.total = 30.0
        self.start = 0.0                    # left edge of what is shown
        self.zoom: float | None = None      # seconds shown; None = everything
        self.loop: tuple[float, float] | None = None
        self.cursor = 0.0
        self.bars: list[tuple[float, int, int]] = []     # (time, bar number, section index)
        self.sections: list[tuple[float, float, str]] = []
        self.grid: list = []
        self.marks: list[tuple[float, str]] = []
        self.guide: float | None = None     # a moved recording has caught on something here
        self.held: set = set()              # waveforms that move together: they do not catch on each other
        self.chords: list[tuple[float, float, str, bool]] = []     # from, to, name, sure
        self.edges: list[tuple[object, float]] = []      # (waveform, start / end / first sound of a recording)

    def set_project(self, project, total: float) -> None:
        self.total = max(1.0, total)
        self.show(self.start, self.zoom or self.total)
        secs = self.grid = project.sorted_sections()
        self.marks = sorted((m.time, m.text) for m in project.markers)
        ends = [s.start for s in secs[1:]] + [self.total]
        self.sections = [(s.start, e, s.name) for s, e in zip(secs, ends)]
        self.bars = []
        for i, (s, end, t, bar) in enumerate(drums.section_bars(project, self.total)):
            n = 1
            while t < end - 1e-6 and len(self.bars) < 5000:
                self.bars.append((t, n, i))
                t, n = t + bar, n + 1

    @property
    def span(self) -> float:
        """Seconds between the left and the right edge."""
        return self.total if self.zoom is None else min(self.zoom, self.total)

    def show(self, start: float, span: float) -> None:
        self.zoom = None if span >= self.total else max(MIN_SPAN, span)
        self.start = max(0.0, min(start, self.total - self.span))

    def x(self, t: float, w: int) -> float:
        return (t - self.start) / self.span * w

    def t(self, x: float, w: int) -> float:
        return max(0.0, min(self.total, self.start + x / max(1, w) * self.span))

    def snap(self, t: float, w: int, px: float = 7) -> float:
        """The beat next to t when it is only a few pixels away."""
        s = next((s for s in reversed(self.grid) if s.start <= t + 0.005), self.grid[0] if self.grid else None)
        if s is None:
            return t
        beat = drums.nearest_beat(s, t)[0]
        return beat if 0 <= beat and abs(beat - t) <= px * self.span / max(1, w) else t

    def catch(self, points: list[float], own, w: int, px: float = 9) -> tuple[float, float | None]:
        """points: start, end and first sound of what is being moved, at the place under the mouse.
        Returns (how much to move it more, where it caught). Other recordings and the cursor come
        before the beats."""
        reach = px * self.span / max(1, w)
        others = [t for o, t in self.edges if o is not own and not (own in self.held and o in self.held)] + [0.0, self.cursor]
        near = [(abs(t - x), t - x, t) for x in points for t in others]
        best = min(near, default=(reach + 1, 0, 0), key=lambda n: n[0])
        if best[0] > reach:
            near = [(abs(self.snap(x, w, px) - x), self.snap(x, w, px) - x, self.snap(x, w, px)) for x in points[::2]]
            best = min((n for n in near if n[0] > 0), default=(reach + 1, 0, 0), key=lambda n: n[0])
        return (best[1], best[2]) if best[0] <= reach else (0.0, None)

    def bar_step(self, w: int, min_px: float) -> int:
        """Show every bar, or every 2nd/4th/8th... when they would be too close."""
        if len(self.bars) < 2:
            return 1
        gap = min((self.bars[i + 1][0] - self.bars[i][0] for i in range(len(self.bars) - 1)
                   if self.bars[i][2] == self.bars[i + 1][2]), default=self.total) / self.span * w
        step = 1
        while gap * step < min_px and step < 1024:
            step *= 2
        return step


class _TimeWidget(QWidget):
    seek = Signal(float)
    zoomed = Signal(float, float)        # factor, x from 0 to 1 that stays in place
    panned = Signal(float)               # part of the visible width
    marks_from = 0

    def __init__(self, tl: Timeline):
        super().__init__()
        self.tl = tl
        self._drawn_x = 0

    def wheelEvent(self, e):
        """Ctrl + wheel zooms at the mouse, Shift + wheel or a sideways wheel moves along the time."""
        d, mods = e.angleDelta(), e.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            if d.y():
                self.zoomed.emit(1.25 ** (d.y() / 120), e.position().x() / max(1, self.width()))
        elif d.x() or mods & Qt.KeyboardModifier.ShiftModifier:
            self.panned.emit(-(d.x() or d.y()) / 120 * 0.1)
        else:
            e.ignore()                                 # up and down: the track list
            return
        e.accept()

    def move_cursor(self) -> None:
        """Repaint only the two thin strips where the cursor was and is."""
        x = int(self.tl.x(self.tl.cursor, self.width()))
        if x != self._drawn_x:
            self.update(self._drawn_x - 3, 0, 7, self.height())
            self.update(x - 3, 0, 7, self.height())
            self._drawn_x = x

    def draw_cursor(self, p: QPainter) -> None:
        x = self._drawn_x = int(self.tl.x(self.tl.cursor, self.width()))
        for t, _ in self.tl.marks:
            p.fillRect(int(self.tl.x(t, self.width())), self.marks_from, 1, self.height(), QColor(theme.WARN))
        p.fillRect(x, 0, 2, self.height(), QColor(theme.CURSOR))
        if self.tl.guide is not None:
            p.fillRect(int(self.tl.x(self.tl.guide, self.width())), 0, 2, self.height(), QColor(theme.GOOD))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.seek.emit(self.tl.t(e.position().x(), self.width()))

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.seek.emit(self.tl.t(e.position().x(), self.width()))


class Ruler(_TimeWidget):
    """Time on top, then bookmarks, sections below."""
    mark_menu = Signal(int, object)

    def __init__(self, tl: Timeline):
        super().__init__(tl)
        self.setToolTip(tr("Click to move the cursor. Recording and playing start there."))
        self.refresh()

    def refresh(self) -> None:
        """Bookmarks get their own row, only when there are any."""
        self.row = 20 if self.tl.marks else 0
        self.marks_from = 22
        self.setFixedHeight(46 + self.row + (20 if self.tl.chords else 0))
        self.update()

    def mark_at(self, pos) -> int | None:
        """Index (by time) of the bookmark flag under the mouse."""
        if not self.row or not 20 <= pos.y() < 22 + self.row:
            return None
        hits = [i for i, r in enumerate(self._flags()) if r.contains(pos)]
        return hits[-1] if hits else None

    def _flags(self) -> list[QRectF]:
        fm, w, out = self.fontMetrics(), self.width(), []
        for i, (t, text) in enumerate(self.tl.marks):
            x = self.tl.x(t, w)
            room = (self.tl.x(self.tl.marks[i + 1][0], w) if i + 1 < len(self.tl.marks) else w) - x - 3
            out.append(QRectF(x, 22, max(9.0, min(fm.horizontalAdvance(text) + 12, room)), 17))
        return out

    def mousePressEvent(self, e):
        i = self.mark_at(e.position())
        if e.button() == Qt.MouseButton.RightButton and i is not None:
            self.mark_menu.emit(i, e.globalPosition().toPoint())
        elif e.button() == Qt.MouseButton.LeftButton and i is not None:
            self.seek.emit(self.tl.marks[i][0])
        else:
            super().mousePressEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        w = self.width()
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        step = next((s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600) if s / self.tl.span * w >= 58), 1200)
        if self.tl.loop:
            a, b = (self.tl.x(t, w) for t in self.tl.loop)
            col = QColor(theme.GOOD)
            col.setAlpha(90)
            p.fillRect(QRectF(a, 0, b - a, 20), col)
        t = int(self.tl.start // step) * step
        while t <= min(self.tl.total, self.tl.start + self.tl.span):
            x = self.tl.x(t, w)
            p.setPen(QColor(theme.LINE))
            p.drawLine(QPointF(x, 14), QPointF(x, 20))
            p.setPen(QColor(theme.DIM))
            if x + 36 < w:
                p.drawText(QPointF(x + 3, 13), f"{t // 60}:{t % 60:02d}")
            t += step
        for i, (a, b, name) in enumerate(self.tl.sections):
            x0, x1 = max(-6.0, self.tl.x(a, w)), min(w + 6.0, self.tl.x(b, w))     # the name stays in sight
            if x1 <= x0:
                continue
            r = QRectF(x0, 22 + self.row, x1 - x0 - 1, 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.SECTION[i % len(theme.SECTION)]))
            p.drawRoundedRect(r, 4, 4)
            p.setPen(QColor("white"))
            r.adjust(7, 0, -3, 0)
            p.drawText(r, Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(
                name, Qt.TextElideMode.ElideRight, max(0, int(r.width()))))
        end = -99.0
        for a, b, name, sure in self.tl.chords:
            x0, x1 = max(0.0, self.tl.x(a, w)), min(float(w), self.tl.x(b, w))
            text = name if sure else f"{name}?"
            if x1 <= x0 or x0 < end + 4:                    # too close to the one before: zoom in to read it
                continue
            p.setPen(QColor(theme.LINE))
            p.drawLine(QPointF(x0, 48 + self.row), QPointF(x0, 64 + self.row))
            p.setPen(QColor(theme.TEXT if sure else theme.DIM))
            p.drawText(QPointF(x0 + 4, 61 + self.row), text)
            end = x0 + 4 + p.fontMetrics().horizontalAdvance(text)
        for (t, text), r in zip(self.tl.marks, self._flags()):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.WARN))
            p.drawRoundedRect(r, 3, 3)
            p.setPen(QColor(theme.ON_ACCENT))
            r.adjust(5, 0, -2, 0)
            p.drawText(r, Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, max(0, int(r.width()))))
        self.draw_cursor(p)


def first_sound(x: np.ndarray, sr: int) -> int:
    """Where the playing begins (sample), after silence, hum or a touched string: the start of the
    first stroke that is at least a quarter as loud as the loudest one."""
    k = max(1, sr // 1000)
    n = len(x) // k
    if n == 0:
        return 0
    level = np.abs(x[: n * k]).reshape(n, -1).max(axis=1)
    top = float(level.max())
    if top < 1e-4:
        return 0
    i = int(np.argmax(level >= 0.25 * top))
    back = max(0, i - 50)
    quiet = np.flatnonzero(level[back:i] < 0.06 * top)
    return (back + int(quiet[-1]) + 1 if len(quiet) else i) * k


class Wave(_TimeWidget):
    """Waveform of one track, drawn once into a picture and reused while playing.
    Click = cursor, drag = select, drag a selection or the strip at the top = move it,
    double-click = select a part."""
    selected = Signal(object)            # (from, to) or None
    moved = Signal(float)                # the selection was dragged: its new start
    grabbed = Signal(float, float, float)      # a recording was dragged by its strip: from, to, new start
    dragged = Signal(float)              # seconds it is away from its place while it is dragged
    picked = Signal(str)                 # Ctrl or Shift + click: "add" or "range"
    guided = Signal(object)              # where it catches while it is dragged, or None
    pick = Signal(float)
    menu = Signal(float, object)
    editable = True

    def __init__(self, tl: Timeline, color: str):
        super().__init__(tl)
        self.setMinimumHeight(LANE_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.color, self.muted, self.gain, self.offset = color, False, 1.0, 0.0
        self.bin_s = BIN / 48000
        self.peaks = np.zeros(0, np.float32)
        self.sel: tuple[float, float] | None = None
        self.cuts: list[float] = []
        self.movable = True
        self.clips: list[tuple[float, float, float]] = []       # (start, end, first sound) of each piece
        self._grab: tuple[float, float, float] | None = None
        self.whole = False                        # several tracks are selected: the strip moves all of this one
        self.chosen = False
        self.ghost = 0.0                          # follows another track that is being dragged
        self.least = 0.0                          # how far to the left it may go
        self.setMouseTracking(True)
        self._press: float | None = None          # x where the mouse went down
        self._mode, self._shift = "", 0.0
        self._cache: QPixmap | None = None

    def set_audio(self, data: np.ndarray, sr: int) -> None:
        n = -(-len(data) // BIN)
        x = np.abs(data).max(axis=1) if len(data) else np.zeros(0, np.float32)
        x = np.pad(x, (0, n * BIN - len(x)))
        self.set_peaks(x.reshape(n, BIN).max(axis=1) if n else x, BIN / sr)

    def set_peaks(self, peaks, bin_s: float) -> None:
        self.peaks, self.bin_s = np.asarray(peaks, np.float32), bin_s
        self.redraw()

    def redraw(self) -> None:
        self._cache = None
        self.update()

    def resizeEvent(self, e):
        self._cache = None

    # ---- mouse ----
    def clip_at(self, pos) -> tuple[float, float, float] | None:
        """The piece whose strip is under the mouse."""
        if pos.y() >= GRIP_H:
            return None
        t = self.tl.start + pos.x() / max(1, self.width()) * self.tl.span
        return next((c for c in self.clips if c[0] <= t <= c[1]), None)

    def everything(self) -> tuple[float, float, float]:
        """From the start of the first piece to the end of the last one."""
        return min(c[0] for c in self.clips), max(c[1] for c in self.clips), self.clips[0][2]

    def _place(self, e, a: float, b: float, first: float) -> None:
        """Follow the mouse; near something worth lining up with, catch on it. Shift = freely."""
        w = self.width()
        least = self.least if self.whole and self._mode == "grab" else min(0.0, -a)
        shift = max((e.position().x() - self._press) / w * self.tl.span, least)
        guide = None
        if not e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            more, guide = self.tl.catch([a + shift, b + shift, first + shift], self, w)
            if shift + more < least - 1e-9:
                more, guide = 0.0, None
            shift += more
        self._shift = shift
        self.guided.emit(guide)
        if self.whole and self._mode == "grab":
            self.dragged.emit(shift)

    def mousePressEvent(self, e):
        x = e.position().x()
        t = self.tl.t(x, self.width())
        if e.button() == Qt.MouseButton.RightButton and self.editable:
            self.menu.emit(t, e.globalPosition().toPoint())
        elif e.button() == Qt.MouseButton.LeftButton:
            if not self.editable:
                self.seek.emit(t)
                return
            mods, strip = e.modifiers(), self.clip_at(e.position())
            inside = self.sel is not None and self.sel[0] <= t <= self.sel[1]
            if mods & Qt.KeyboardModifier.ControlModifier:
                self.picked.emit("add")
                return
            if mods & Qt.KeyboardModifier.ShiftModifier and not strip and not inside:
                self.picked.emit("range")
                return
            self._press, self._shift = x, 0.0
            self._grab = self.everything() if strip and self.whole else strip
            if self._grab:
                self._mode = "grab"
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                return
            self._mode = "move" if self.movable and self.sel and self.sel[0] <= t <= self.sel[1] else "select"
            if self._mode == "select":
                self.selected.emit(None)
                self.seek.emit(t)

    def mouseMoveEvent(self, e):
        if self._press is None or not e.buttons() & Qt.MouseButton.LeftButton:
            if not self.editable:
                super().mouseMoveEvent(e)
            elif self.clip_at(e.position()):
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.unsetCursor()
            return
        x, w = e.position().x(), self.width()
        if abs(x - self._press) < 4 and not self._shift and not (self._mode == "select" and self.sel):
            return
        if self._mode == "select":
            a, b = sorted((self.tl.snap(self.tl.t(self._press, w), w), self.tl.snap(self.tl.t(x, w), w)))
            self.sel = (a, b) if b > a else None
        elif self._mode == "move":
            first = next((c[2] for c in self.clips if self.sel[0] <= c[2] <= self.sel[1]), self.sel[0])
            self._place(e, *self.sel, first)
        elif self._mode == "grab":
            self._place(e, *self._grab)
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        mode, shift, self._press, self._mode, self._shift = self._mode, self._shift, None, "", 0.0
        if mode == "select" and self.sel:
            self.selected.emit(self.sel)
        elif mode == "move" and shift:
            self.guided.emit(None)
            self.moved.emit(self.sel[0] + shift)
        elif mode == "grab":
            self.unsetCursor()
            self.guided.emit(None)
            a, b, _ = self._grab
            if self.whole:
                self.dragged.emit(0.0)
            if shift:
                self.grabbed.emit(a, b, a + shift)
            else:                                               # only a click: mark this recording
                self.selected.emit((max(0.0, a), b))
        elif mode == "move":                                    # only a click inside the selection
            self.selected.emit(None)
            self.seek.emit(self.tl.t(e.position().x(), self.width()))
        self.update()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.editable:
            self._press, self._mode, self._shift = None, "", 0.0
            self.pick.emit(self.tl.t(e.position().x(), self.width()))

    def _picture(self) -> QPixmap:
        w, h, r = self.width(), self.height(), self.devicePixelRatioF()
        pm = QPixmap(int(w * r), int(h * r))
        pm.setDevicePixelRatio(r)
        pm.fill(QColor(theme.DESK.get("paper") or Qt.GlobalColor.transparent))      # the light desk draws on paper
        p = QPainter(pm)
        step = self.tl.bar_step(w, 14)
        for t, n, i in self.tl.bars:
            x = int(self.tl.x(t, w))
            if (n - 1) % step == 0 and 0 <= x < w:
                p.fillRect(x, 0, 1, h, QColor(theme.LINE))
        top = GRIP_H if self.clips else 0
        mid = (h + top) / 2
        p.fillRect(0, int(mid), w, 1, QColor(theme.LINE))
        if len(self.peaks):
            edges = (self.tl.start + np.arange(w + 1) / w * self.tl.span - self.offset) / self.bin_s
            lo = np.floor(edges[:-1]).astype(int)
            hi = np.maximum(np.ceil(edges[1:]).astype(int), lo + 1)
            ok = (hi > 0) & (lo < len(self.peaks))
            xs = np.flatnonzero(ok)
            if len(xs):
                vals = [min(1.0, float(self.peaks[max(0, lo[x]):hi[x]].max()) * self.gain) for x in xs]
                a = (h - top) / 2 - 5
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                pts = [QPointF(x, mid - v * a - 0.5) for x, v in zip(xs, vals)]
                pts += [QPointF(x, mid + v * a + 0.5) for x, v in zip(xs[::-1], vals[::-1])]
                col = QColor(theme.SILENT if self.muted else self.color)
                p.setPen(QPen(col, 1))
                p.setBrush(col)
                p.drawPolygon(QPolygonF(pts))
        for t in self.cuts:
            p.fillRect(int(self.tl.x(t, w)) - 1, top, 2, h - top - 4, QColor(theme.DIM))
        for a, b, _ in self.clips:
            x0, x1 = max(-8.0, self.tl.x(a, w)), min(w + 8.0, self.tl.x(b, w))
            if x1 - x0 < 1:
                continue
            col = QColor(theme.SILENT if self.muted else self.color)
            col.setAlpha(95)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x0, 1, max(3.0, x1 - x0 - 1), GRIP_H - 3), 3, 3)
            if x1 - x0 > 40:                                    # small dots: this can be held
                p.setBrush(QColor(255, 255, 255, 170))
                m = (max(0.0, x0) + min(float(w), x1)) / 2
                for i in range(-2, 3):
                    p.drawEllipse(QPointF(m + i * 6, 1 + (GRIP_H - 3) / 2), 1.4, 1.4)
        p.end()
        return pm

    def paintEvent(self, e):
        if self._cache is None:
            self._cache = self._picture()
        p = QPainter(self)
        p.setClipRect(e.rect())
        p.drawPixmap(0, 0, self._cache)
        held = self._grab[:2] if self._mode == "grab" else self.sel if self._mode == "move" else None
        away = self._shift
        if self.ghost and self.clips and not held:
            held, away = self.everything()[:2], self.ghost
        if held and away:                                # the piece itself moves with the mouse
            w, h, r = self.width(), self.height(), self.devicePixelRatioF()
            a, b = max(0.0, self.tl.x(held[0], w)), min(float(w), self.tl.x(held[1], w))
            if b > a:
                dx = away / self.tl.span * w
                p.fillRect(QRectF(a, 0, b - a, h), QColor(0, 0, 0, 120))
                p.fillRect(QRectF(a + dx, 0, b - a, h), QColor(theme.DESK.get("paper") or theme.PANEL))
                p.drawPixmap(QRectF(a + dx, 0, b - a, h), self._cache, QRectF(a * r, 0, (b - a) * r, h * r))
                p.fillRect(QRectF(a + dx, 0, b - a, h), QColor(255, 255, 255, 28))
        if self.sel:
            for shift, alpha in ((0.0, 45 if self._shift else 70),) + (((self._shift, 90),) if self._shift else ()):
                a, b = (self.tl.x(t + shift, self.width()) for t in self.sel)
                col = QColor(theme.CURSOR)
                col.setAlpha(alpha)
                p.fillRect(QRectF(a, 0, max(1.0, b - a), self.height()), col)
        if self.chosen:
            p.setPen(QPen(QColor(theme.ACCENT), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(1, 1, self.width() - 2, self.height() - 2))
        self.draw_cursor(p)


# ---- track lane --------------------------------------------------------------
class Lane(QFrame):
    """One track: name, mute, level, position and its waveform."""
    edited = Signal()                  # level / pan / mute changed
    renamed = Signal(str)
    role_changed = Signal(str)
    remove = Signal()
    room_changed = Signal()
    solo_changed = Signal()
    picked = Signal(str)               # "one", "add" (Ctrl) or "range" (Shift)
    leveled = Signal(float)            # by how many dB, for the other selected tracks
    muted = Signal(bool)
    reference_changed = Signal(bool)

    def __init__(self, project, track, tl: Timeline, unit: str):
        super().__init__()
        self.setObjectName("lane")
        self.project, self.track = project, track
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0), row.setSpacing(0)
        head = self.head = QWidget()
        head.setObjectName("head"), head.setFixedWidth(HEADER_W)
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        g = QGridLayout(head)
        g.setContentsMargins(12, 8, 12, 8), g.setHorizontalSpacing(8), g.setVerticalSpacing(3)

        self.icon = QToolButton()
        self.icon.setObjectName("role"), self.icon.setIconSize(QSize(22, 22))
        self.name = QLineEdit(track.name)
        self.name.setObjectName("name"), self.name.setToolTip(tr("Click to rename"))
        self.name.setMinimumWidth(60)
        self.name.returnPressed.connect(self.name.clearFocus)
        self.name.editingFinished.connect(self._rename)
        self.mute = QToolButton()
        self.mute.setObjectName("small"), self.mute.setCheckable(True), self.mute.setChecked(track.mute)
        self.mute.setToolTip(tr("Mute / unmute"))
        self.mute.toggled.connect(self._mute)
        self.solo = QToolButton()
        self.solo.setObjectName("solo"), self.solo.setCheckable(True), self.solo.setText("S")
        self.solo.setToolTip(tr("Solo: hear only this track. The export stays the same."))
        self.solo.toggled.connect(lambda: self.solo_changed.emit())
        more = QToolButton()
        more.setObjectName("small"), more.setIcon(theme.icon("more"))
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more.setToolTip(tr("Instrument, remove track"))
        self.menu = QMenu(more)
        if track.kind == "audio":
            roles = QMenu(tr("Instrument"), self.menu)
            for role in ROLES:
                roles.addAction(theme.icon(role, theme.ROLE[role]), role_name(role), lambda r=role: self._role(r))
            self.menu.addMenu(roles)
            self.icon.setMenu(roles), self.icon.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            self.icon.setProperty("choice", True)
            self.icon.setToolTip(tr("Click to change the instrument"))
            a = self.menu.addAction(tr("Reference track: hear it, but leave it out of the export"))
            a.setCheckable(True), a.setChecked(track.reference)
            a.toggled.connect(self.reference_changed)
            self.menu.addSeparator()
        self.menu.addAction(tr("Remove track..."), self.remove.emit)
        more.setMenu(self.menu)
        top = QHBoxLayout()
        top.setSpacing(6)
        for x in (self.icon, self.name, self.solo, self.mute, more):
            top.addWidget(x)
        g.addLayout(top, 0, 0, 1, 3)

        self.level = dial(-300, 120, 0, snap=5)        # tenths of a dB, 0 = the automatic level
        self.level.setToolTip(tr("Level. Double-click: back to 100 %"))
        self.level_field = LevelField(unit)
        self.pan = dial(-100, 100, 0, snap=4)
        self.pan.setObjectName("pan"), self.pan.setToolTip(tr("Pan: the place in the stereo picture, left - right. Double-click: middle"))
        self.pan_field = PanField()
        desk, knobs = bool(theme.DESK), QHBoxLayout()
        knobs.setSpacing(4)
        fm = self.fontMetrics()                          # the same width in every lane, for any language
        names_w = max(36, max(fm.horizontalAdvance(tr(x)) for x in ("Level", "Pan", "Room")) + 6)
        for i, (text, s, f) in enumerate(((tr("Level"), self.level, self.level_field),
                                          (tr("Pan"), self.pan, self.pan_field)), 1):
            lab = QLabel(text)
            lab.setObjectName("dim"), lab.setFixedWidth(names_w)
            s.setAccessibleName(f"{text} of {track.name}"), f.setAccessibleName(tr("{text} value of {name}", text=text, name=track.name))
            if desk:                                     # knob, and beside it the name above the exact value
                lab.setMinimumWidth(0), lab.setMaximumWidth(78)
                box = QVBoxLayout()
                box.setSpacing(1), box.addWidget(lab), box.addWidget(f)
                knobs.addWidget(s), knobs.addLayout(box), knobs.addStretch()
            else:
                g.addWidget(lab, i, 0), g.addWidget(s, i, 1), g.addWidget(f, i, 2)
        if desk:
            g.addLayout(knobs, 1, 0, 1, 3)
        if track.kind == "drums":
            self.room = Slider(0, 100, 0)
            self.room_field = RoomField()
            tip = tr("Room around the drums. Dry suits clean guitars, more room suits guitars with effects.")
            self.room.setToolTip(tip), self.room_field.setToolTip(tip)
            lab = QLabel(tr("Room"))
            lab.setObjectName("dim"), lab.setFixedWidth(names_w)
            self.room.setAccessibleName(tr("Drum room")), self.room_field.setAccessibleName(tr("Drum room value"))
            g.addWidget(lab, 3, 0), g.addWidget(self.room, 3, 1), g.addWidget(self.room_field, 3, 2)
            self.room.setValue(round(project.drum_room * 100)), self.room_field.setValue(self.room.value())
            self.room.valueChanged.connect(self._set_room), self.room_field.valueChanged.connect(self._set_room)
        self.wave = Wave(tl, theme.ROLE[track.role])
        if track.kind == "drums":
            self.wave.setFixedHeight(LANE_H + 32)
            self.wave.movable = False             # the drums are made from the tempo, not recorded
        row.addWidget(head)
        row.addWidget(self.wave, 1)
        self._show_values()
        self._show_role()
        self.reload_audio()
        self.level.valueChanged.connect(lambda: self._set_level(self.level.user_value() / 10))
        self.level_field.changed.connect(self._set_level)
        self.pan.valueChanged.connect(lambda: self._set_pan(self.pan.user_value()))
        self.pan_field.valueChanged.connect(self._set_pan)
        for w in [head, *head.findChildren(QWidget)]:
            w.installEventFilter(self)

    def eventFilter(self, w, e) -> bool:
        """Ctrl or Shift + click anywhere on the left side selects tracks; a plain click does it beside the controls."""
        if e.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick) \
                and e.button() == Qt.MouseButton.LeftButton:
            if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.picked.emit("add")
            elif e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.picked.emit("range")
            elif w is self.head or type(w) is QLabel:
                self.picked.emit("one")
            else:
                return False
            return True
        return False

    def set_picked(self, on: bool, several: bool) -> None:
        self.head.setProperty("picked", on)
        self.head.style().unpolish(self.head), self.head.style().polish(self.head)
        self.wave.chosen, self.wave.whole = on, on and several and self.track.kind != "drums"
        self.wave.update()

    def shift_level(self, db: float) -> None:
        """Together with another selected track."""
        rel = max(MIN_DB, min(MAX_DB, self._relative_db() + db))
        self.track.gain_db = round(rel + mixer.reference_db(self.project, self.track), 2)
        self.show_level()

    def set_mute(self, on: bool) -> None:
        self.track.mute = on
        self.mute.blockSignals(True)
        self.mute.setChecked(on)
        self.mute.blockSignals(False)
        self._show_role()
        self.show_level()

    def reload_audio(self) -> None:
        self.wave.offset = self.track.offset
        data, sr = self.project.load_audio(self.track), self.project.sample_rate
        parts = edit.placed(self.project, self.track) if self.track.kind != "drums" else []
        zero = int(round(self.track.offset * sr))
        self.wave.clips = [(c.pos / sr, c.end / sr, (c.pos + first_sound(data[c.pos - zero: c.end - zero], sr)) / sr)
                           for c in parts]
        ends = [c.end for c in parts]
        self.wave.cuts = [c.pos / sr for c in parts if c.pos in ends]
        self.wave.set_audio(data, sr)

    def _set_room(self, v: int) -> None:
        for w in (self.room, self.room_field):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        self.project.drum_room = v / 100
        self.room_changed.emit()

    def _relative_db(self) -> float:
        return round(self.track.gain_db - mixer.reference_db(self.project, self.track), 2)

    def show_level(self) -> None:
        self._show_values()
        self.wave.redraw()

    def _show_values(self) -> None:
        for w in (self.level, self.pan, self.pan_field):
            w.blockSignals(True)
        self.level.setValue(round(self._relative_db() * 10))
        self.level_field.set_db(self._relative_db())
        self.pan.setValue(round(self.track.pan * 100))
        self.pan_field.setValue(round(self.track.pan * 100))
        for w in (self.level, self.pan, self.pan_field):
            w.blockSignals(False)
        self.wave.gain = 10 ** (self.track.gain_db / 20)
        self.wave.muted = self.track.mute

    def _show_role(self) -> None:
        r = self.track.role if self.track.role in theme.ROLE else "other"
        self.icon.setIcon(QIcon(theme.pixmap(r, theme.ROLE[r], 22)))
        self.icon.setAccessibleName(role_name(r))
        self.wave.color = theme.ROLE[r]
        self.mute.setIcon(theme.icon("muted" if self.track.mute else "sound",
                                     theme.TEXT if not self.track.mute else "#2a1704" if theme.DESK else theme.REC))

    def _set_level(self, db: float) -> None:
        old, self.track.gain_db = self.track.gain_db, round(db + mixer.reference_db(self.project, self.track), 2)
        self.leveled.emit(self.track.gain_db - old)
        self._changed()

    def _set_pan(self, v: int) -> None:
        self.track.pan = v / 100
        self._changed()

    def _mute(self, on: bool) -> None:
        self.track.mute = on
        self._show_role()
        self.muted.emit(on)
        self._changed()

    def _changed(self) -> None:
        if not (self.level.isSliderDown() or self.pan.isSliderDown()):
            self._show_values()
        else:                                           # do not pull the slider from under the mouse
            self.level_field.set_db(self._relative_db())
            self.pan_field.blockSignals(True)
            self.pan_field.setValue(round(self.track.pan * 100))
            self.pan_field.blockSignals(False)
            self.wave.gain = 10 ** (self.track.gain_db / 20)
        self.wave.redraw()
        self.edited.emit()

    def _rename(self) -> None:
        if self.name.text().strip() != self.track.name:
            self.renamed.emit(self.name.text().strip())
            self.name.setText(self.track.name)

    def _role(self, role: str) -> None:
        self.track.role = role
        self._show_role()
        self.wave.redraw()
        self.role_changed.emit(role)


class RecordingLane(QFrame):
    """The take being recorded, drawn live."""

    def __init__(self, tl: Timeline, name: str, role: str, start: float):
        super().__init__()
        self.setObjectName("lane"), self.setFixedHeight(LANE_H)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0), row.setSpacing(0)
        head = QWidget()
        head.setFixedWidth(HEADER_W)
        v = QVBoxLayout(head)
        v.setContentsMargins(14, 12, 12, 12)
        title = QLabel(f"<b>{name}</b>")
        title.setWordWrap(True)
        v.addWidget(title)
        lab = QLabel(tr("Recording..."))
        lab.setStyleSheet(f"color: {theme.REC}")
        v.addWidget(lab), v.addStretch()
        self.wave = Wave(tl, theme.REC)
        self.wave.offset = start
        row.addWidget(head), row.addWidget(self.wave, 1)
