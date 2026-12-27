# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""The controls of the retro desk: keys of a cassette deck, a toggle switch, a mechanical counter.
Everything is painted once into a pixmap for each state and then only copied, so it costs nothing while playing."""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
                           QRadialGradient)
from PySide6.QtWidgets import QHBoxLayout, QMenu, QPushButton, QWidget

from ..i18n import tr
from ..project import role_name
from . import theme

GLOW = 5                       # room around a key for its light
WELL_H = 48
TEXT_H = 15
LIGHT = 13                     # room for the lamp beside a name
HEIGHT = GLOW + WELL_H + 4 + TEXT_H
NO, AA = Qt.PenStyle.NoPen, QPainter.RenderHint.Antialiasing
# lamp colours of the caps: (middle, face, edge, sign when lit, cap when off, sign when off)
CAPS = {"green": ("#d6ffb8", "#5cc251", "#1f6a2b", "#0c2a0e", "#26382a", "#a9c79f"),
        "red": ("#ffd0a8", "#f0452c", "#8f1710", "#fff3e0", "#472420", "#e39a88"),
        "amber": ("#fff0b8", "#f0ab3e", "#a4600f", "#2a1704", None, None),            # off: as the desk is, see theme.DESKS
        "plain": (None, None, None, None, None, None)}


def _font(px: int, bold: bool = True) -> QFont:
    f = QFont()
    f.setPixelSize(px), f.setBold(bold)
    return f


def _sheet(w: float, h: float, k: float) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(math.ceil(w * k), math.ceil(h * k))
    pm.setDevicePixelRatio(k), pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(AA)
    return pm, p


def _down(top: float, bottom: float, *colors) -> QLinearGradient:
    g = QLinearGradient(0, top, 0, bottom)
    for i, c in enumerate(colors):
        g.setColorAt(i / (len(colors) - 1), QColor(c))
    return g


def _clear(color: str, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def forget() -> None:
    """Another theme: what was painted is not right any more."""
    for f in (lamp, cap, Toggle._switch, Counter._strip, Counter._frame):
        f.cache_clear()


@lru_cache(maxsize=None)
def lamp(color: str, on: bool, k: float, halo: bool = True) -> QPixmap:
    """A small lamp in a black ring, 28 x 28 with its light."""
    mid, face, edge = CAPS[color][:3]
    pm, p = _sheet(28, 28, k)
    c = QPointF(14, 14)
    p.setPen(NO)
    if on and halo:
        g = QRadialGradient(c, 14)
        g.setColorAt(0.3, _clear(face, 150)), g.setColorAt(1, _clear(face, 0))
        p.setBrush(g), p.drawEllipse(c, 14, 14)
    p.setBrush(QColor(theme.DESK["lip"])), p.drawEllipse(c + QPointF(0, 0.8), 6.2, 6.2)
    p.setBrush(QColor("#0b0908")), p.drawEllipse(c, 6, 6)
    g = QRadialGradient(c - QPointF(1, 1.2), 5.2)
    if on:
        g.setColorAt(0, QColor(mid)), g.setColorAt(0.55, QColor(face)), g.setColorAt(1, QColor(edge))
    else:
        g.setColorAt(0, QColor("#6b5f50")), g.setColorAt(0.4, QColor("#3a322a")), g.setColorAt(1, QColor("#211b16"))
    p.setBrush(g), p.drawEllipse(c, 4.4, 4.4)
    p.setBrush(QColor(255, 255, 255, 190 if on else 90)), p.drawEllipse(c + QPointF(-1.5, -1.8), 1.1, 0.8)
    p.end()
    return pm


@lru_cache(maxsize=None)
def cap(w: int, color: str, icon: str, down: bool, lit: bool, k: float) -> QPixmap:
    """One key in its opening. Up: the front of the key is seen under it. Down: only the face, in the shade."""
    mid, face, edge, sign_on, off, sign_off = CAPS[color]
    D, H = theme.DESK, WELL_H + 2 * GLOW
    if off is None:
        off, sign_off = (D["cap"], D["sign"]) if color == "plain" else (D["window"], D["window_sign"])
    shape, front_, dish = ((150, 115, 118), (150, 260), None) if lit or color in ("green", "red") else (D["shape"], D["front"], D["dish"])
    pm, p = _sheet(w + 2 * GLOW, H, k)
    p.translate(GLOW, GLOW)
    if lit:                                                # the light on the panel around the key
        for i in range(GLOW, 0, -1):
            p.setPen(NO), p.setBrush(_clear(face, 26))
            p.drawRoundedRect(QRectF(-i, -i, w + 2 * i, WELL_H + 2 * i), 4 + i, 4 + i)
    p.setPen(NO)
    p.setBrush(QColor(D["lip"])), p.drawRoundedRect(QRectF(0, 1, w, WELL_H), 4, 4)       # lower edge of the opening
    p.setBrush(QColor("#0a0807")), p.drawRoundedRect(QRectF(0, 0, w, WELL_H), 4, 4)
    if lit:
        p.setBrush(_clear(edge, 170)), p.drawRoundedRect(QRectF(1.5, 1.5, w - 3, WELL_H - 3), 3, 3)
    top, front, high = (9.0, 2.0, 34.0) if down else (2.5, 8.5, 34.0)
    r = QRectF(3, top, w - 6, high)
    base = QColor(edge if lit else off)
    p.setBrush(_down(r.bottom() - 3, r.bottom() + front, base.darker(front_[0]), base.darker(front_[1])))      # the front
    p.drawRoundedRect(QRectF(3, r.bottom() - 6, w - 6, 6 + front), 3, 3)
    p.setPen(QPen(QColor("#0a0807"), 1))
    p.setBrush(_down(r.top(), r.bottom(), base.lighter(shape[0]), base.lighter(shape[1]), base.darker(shape[2])))
    p.drawRoundedRect(r, 3, 3)
    p.setPen(QPen(QColor(255, 240, 214, 60 if down else 105), 1))
    p.drawLine(QPointF(r.left() + 3, r.top() + 1.2), QPointF(r.right() - 3, r.top() + 1.2))
    p.setPen(NO)
    if color == "plain":                                   # a dish for the finger
        c, rr = r.center(), min(r.width(), r.height()) / 2 - 3
        g = QLinearGradient(c - QPointF(0, rr), c + QPointF(0, rr))
        g.setColorAt(0, base.darker(dish[0])), g.setColorAt(0.55, base.darker(dish[1])), g.setColorAt(1, base.lighter(dish[2]))
        p.setBrush(g), p.drawEllipse(c, rr, rr)
    else:                                                  # a window of coloured plastic
        q = r.adjusted(4, 4, -4, -4)
        if lit:
            g = QRadialGradient(q.center(), q.width() * 0.62)
            g.setColorAt(0, QColor(mid)), g.setColorAt(0.45, QColor(face)), g.setColorAt(1, QColor(edge).lighter(125))
            p.setBrush(g)
        else:
            p.setBrush(_down(q.top(), q.bottom(), base.darker(135), base, base.lighter(128)))
        p.setPen(QPen(_clear("#000000", 90), 1)), p.drawRoundedRect(q, 2, 2)
        p.setPen(NO), p.setBrush(QColor(255, 255, 255, 34 if lit else 16))
        p.drawRoundedRect(QRectF(q.left() + 1, q.top() + 1, q.width() - 2, q.height() * 0.34), 2, 2)
    s = 20
    at = QPointF(r.center().x() - s / 2, r.center().y() - s / 2)
    ink = QColor(sign_on if lit else sign_off).lightness() < 128          # dark signs are engraved, light ones printed
    p.setOpacity(0.35), p.drawPixmap(at + QPointF(0, 1 if ink else -1), theme.pixmap(icon, "#ffffff" if ink else "#5a0d06" if lit else "#000000", s, k))
    p.setOpacity(1), p.drawPixmap(at, theme.pixmap(icon, sign_on if lit else sign_off, s, k))
    if down:                                               # the shade of the panel over a key that is in
        p.setBrush(_down(1, 13, QColor(0, 0, 0, 215), QColor(0, 0, 0, 90 if lit else 130), QColor(0, 0, 0, 0)))
        p.drawRect(QRectF(1.5, 1, w - 3, 12))
    p.end()
    return pm


class Key(QPushButton):
    """A key of a cassette deck. A latching one stays down and is lit until it is let go (`hold`), the others
    spring back. `light` is a small lamp beside the name, for what goes on after the key is up again."""

    def __init__(self, icon: str, text: str, tip: str, color: str = "plain", width: int = 46, light: str = ""):
        super().__init__()
        self.sign, self.color, self.light, self.text_ = icon, color, light, text
        self.held = self.lit = self._tap = False
        self.setToolTip(tip), self.setAccessibleName(text)
        need = QFontMetrics(_font(11)).horizontalAdvance(text.upper()) + (LIGHT if light else 0)
        self.w = max(width, need - 2 * GLOW + 4)
        self.setFixedSize(self.w + 2 * GLOW, HEIGHT)

    def sizeHint(self) -> QSize:
        return self.size()

    def hold(self, on: bool) -> None:
        if on != self.held:
            self.held = on
            self.update()

    def shine(self, on: bool) -> None:
        if on != self.lit:
            self.lit = on
            self.update()

    def name(self, text: str, sign: str | None = None) -> None:
        self.text_, self.sign = text, sign or self.sign
        self.setAccessibleName(text)
        self.update()

    def tap(self) -> None:
        """Seen going down and up when it was used from the keyboard or by voice."""
        self._tap = True
        self.update()
        QTimer.singleShot(130, self._untap)

    def _untap(self) -> None:
        self._tap = False
        self.update()

    def paintEvent(self, e):
        p, k = QPainter(self), self.devicePixelRatioF()
        p.setRenderHint(AA)
        if not self.isEnabled() and not self.held:
            p.setOpacity(0.5)
        lit = self.held and self.color != "plain"
        p.drawPixmap(0, 0, cap(self.w, self.color, self.sign, self.held or self.isDown() or self._tap, lit, k))
        f = _font(11)
        p.setFont(f)
        text, x = self.text_.upper(), 0
        y = GLOW + WELL_H + 4
        if self.light:
            long = QFontMetrics(f).horizontalAdvance(text) + LIGHT
            x = (self.width() - long) / 2 + LIGHT
            p.save(), p.translate(x - LIGHT + 4.5, y + TEXT_H / 2 + 0.5), p.scale(0.72, 0.72)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(QPointF(-14, -14), lamp(self.light, self.lit, k, False)), p.restore()
            p.setPen(QColor(theme.TEXT if self.lit else theme.DIM))
            p.drawText(QRectF(x, y, long, TEXT_H), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
        else:
            p.setPen(QColor(theme.TEXT if self.held else theme.DIM))
            p.drawText(QRectF(0, y, self.width(), TEXT_H), Qt.AlignmentFlag.AlignCenter, text)
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.ACCENT), 1)), p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(GLOW - 1.5, GLOW - 1.5, self.w + 3, WELL_H + 4), 5, 5)


class InstrumentKeys(QWidget):
    """Interlocked keys, as the wave bands of an old radio: one goes in, the one before it jumps out.
    The third offers the rest and takes the name and the sign of what was chosen."""
    REST = ("acoustic", "vocal", "keys", "drums", "other")
    changed = Signal(str)

    def __init__(self, current: str = "guitar"):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0), row.setSpacing(-GLOW - 1)
        wide = max(QFontMetrics(_font(11)).horizontalAdvance(role_name(r).upper()) for r in self.REST) - 6
        self.keys = {"guitar": Key("guitar", tr("Guitar"), tr("The next track is a guitar"), "amber", 54),
                     "bass": Key("bass", tr("Bass"), tr("The next track is a bass"), "amber", 54),
                     "other": Key("other", tr("More"), tr("Acoustic guitar, vocal, keys, drums or anything else"), "amber", max(54, wide))}
        for v, b in self.keys.items():
            row.addWidget(b)
            if v != "other":
                b.clicked.connect(lambda _=False, v=v: self._pick(v))
        self.menu = QMenu(self)
        for r in self.REST:
            self.menu.addAction(theme.icon(r, theme.ROLE[r]), role_name(r), lambda r=r: self._pick(r))
        more = self.keys["other"]
        more.clicked.connect(lambda: self.menu.popup(more.mapToGlobal(more.rect().bottomLeft())))
        self.set(current)

    def _pick(self, role: str) -> None:
        self.set(role)
        self.changed.emit(role)

    def set(self, value: str) -> None:
        self.now = value
        rest = value in self.REST
        self.keys["other"].name(role_name(value) if rest else tr("More"), value if rest else "other")
        for v, b in self.keys.items():
            b.hold(v == value or v == "other" and value in self.REST)

    def value(self) -> str:
        return self.now


class Toggle(QWidget):
    """Mono / stereo as a metal toggle switch with a lamp on each side. The middle position is there only
    for those who set up several inputs."""
    changed = Signal(str)

    def __init__(self, current: str = "mono"):
        super().__init__()
        self.names = {"mono": tr("Mono"), "stereo": tr("Stereo")}
        self.now = current
        self.setFixedSize(134, HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus), self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(tr("Mono") + " / " + tr("Stereo"))
        self.setToolTip(tr("Mono") + ": " + tr("One input channel") + "\n" + tr("Stereo") + ": " + tr("Two input channels, keeps stereo reverb and delay"))

    def several(self, name: str) -> None:
        """The name of the middle position, empty = there is none."""
        self.names.pop("several", None)
        if name:
            self.names["several"] = name
        self.update()

    def set(self, value: str) -> None:
        self.now = value if value in self.names else "mono"
        self.update()

    def value(self) -> str:
        return self.now

    def _user(self, value: str) -> None:
        if value != self.now:
            self.set(value)
            self.changed.emit(value)

    def mousePressEvent(self, e):
        x = e.position().x() / self.width()
        if "several" in self.names and 0.36 < x < 0.64:
            self._user("several")
        elif 0.36 < x < 0.64:                              # on the lever itself: over to the other side
            self._user("mono" if self.now == "stereo" else "stereo")
        else:
            self._user("mono" if x < 0.5 else "stereo")

    def keyPressEvent(self, e):
        order = [v for v in ("mono", "several", "stereo") if v in self.names]
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(e.key())
        if step is None:
            return super().keyPressEvent(e)
        self._user(order[max(0, min(len(order) - 1, order.index(self.now) + step))])

    @staticmethod
    @lru_cache(maxsize=None)
    def _switch(side: int, k: float) -> QPixmap:
        pm, p = _sheet(84, 58, k)
        c = QPointF(42, 29)
        p.setPen(NO)
        p.setBrush(QColor(theme.DESK["lip"])), p.drawEllipse(c + QPointF(0, 1), 23, 23)
        p.setBrush(QColor("#0d0b0a")), p.drawEllipse(c, 23, 23)

        def silver(r, turn=0.0):
            a = math.radians(45 + turn)
            d = QPointF(math.cos(a), math.sin(a)) * r
            g = QLinearGradient(c - d, c + d)
            for at, col in ((0, "#f1eadc"), (0.35, "#b0a797"), (0.6, "#7d7568"), (1, "#c4bbab")):
                g.setColorAt(at, QColor(col))
            return g
        nut = QPolygonF([c + QPointF(math.cos(math.radians(60 * i + 30)), math.sin(math.radians(60 * i + 30))) * 21 for i in range(6)])
        p.setPen(QPen(QColor("#2a2520"), 1)), p.setBrush(silver(21)), p.drawPolygon(nut)
        p.setPen(QPen(_clear("#fff6e2", 130), 0.8)), p.setBrush(silver(15, 180)), p.drawEllipse(c, 15.5, 15.5)
        p.setPen(QPen(QColor("#4b443b"), 1)), p.setBrush(silver(12)), p.drawEllipse(c, 12, 12)
        p.setPen(NO)
        g = QRadialGradient(c, 8.5)
        g.setColorAt(0, QColor("#0a0807")), g.setColorAt(0.8, QColor("#1c1815")), g.setColorAt(1, QColor("#4b443b"))
        p.setBrush(g), p.drawEllipse(c, 8.5, 8.5)
        end = c + (QPointF(side * 31, 2) if side else QPointF(0, -15))           # the lever comes towards the eye
        d = end - c
        n = math.hypot(d.x(), d.y())
        u, v = d / n, QPointF(-d.y(), d.x()) / n

        def bat(a, b, ra, rb):
            """The lever between two points of its length."""
            body, ends = QPainterPath(), QPainterPath()
            body.addPolygon(QPolygonF([c + u * a + v * ra, c + u * b + v * rb, c + u * b - v * rb, c + u * a - v * ra])), body.closeSubpath()
            ends.setFillRule(Qt.FillRule.WindingFill)
            ends.addEllipse(c + u * a, ra, ra), ends.addEllipse(c + u * b, rb, rb)
            return body.united(ends)

        def round_(*cols):
            g = QLinearGradient(c + v * 7.5, c - v * 7.5)
            stops = (0, 0.3, 0.55, 1)
            up = v.y() < 0 or (v.y() == 0 and v.x() < 0)
            for at, col in zip(stops, cols if up else cols[::-1]):
                g.setColorAt(at if up else at, QColor(col))
            return g
        p.save(), p.translate(1.5, 4.5)
        p.setBrush(QColor(0, 0, 0, 95)), p.drawPath(bat(0, n, 4, 7.5))
        p.restore()
        p.setBrush(round_("#d8d0c0", "#fffaf0", "#9b9284", "#4a433a")), p.drawPath(bat(0, n * 0.75, 4.2, 6.2))
        p.setPen(QPen(QColor("#080605"), 0.8))
        p.setBrush(round_("#6d645a", "#8b8175", "#3a342e", "#171411")), p.drawPath(bat(n * 0.66, n, 6.9, 7.8))
        g = QRadialGradient(end + QPointF(-1.8, -2.4), 8)
        g.setColorAt(0, QColor("#a69b8c")), g.setColorAt(0.4, QColor("#5a5148")), g.setColorAt(1, QColor("#221d19"))
        p.setPen(NO), p.setBrush(g), p.drawEllipse(end, 6.9, 6.9)
        p.end()
        return pm

    def paintEvent(self, e):
        p, k = QPainter(self), self.devicePixelRatioF()
        p.setRenderHint(AA)
        if not self.isEnabled():
            p.setOpacity(0.6)
        mid, y = self.width() / 2, GLOW + WELL_H / 2
        p.drawPixmap(QPointF(mid - 42, y - 29), self._switch({"mono": -1, "stereo": 1}.get(self.now, 0), k))
        p.setFont(_font(11))
        for value, x in (("mono", 14), ("stereo", self.width() - 14)):
            p.drawPixmap(QPointF(x - 14, y - 14), lamp("amber", self.now == value, k))
        places = {"mono": (0, Qt.AlignmentFlag.AlignLeft), "stereo": (0, Qt.AlignmentFlag.AlignRight), "several": (0, Qt.AlignmentFlag.AlignHCenter)}
        for value, name in self.names.items():
            p.setPen(QColor(theme.ACCENT if value == "several" and self.now == value else theme.TEXT if self.now == value else theme.DIM))
            p.drawText(QRectF(2, GLOW + WELL_H + 4, self.width() - 4, TEXT_H), places[value][1] | Qt.AlignmentFlag.AlignVCenter, name.upper())
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.ACCENT), 1)), p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(mid, y), 24.5, 24.5)


class Counter(QWidget):
    """The tape counter: three wheels. The last one turns over in the last part of every second and takes the
    next one along, as the real ones do."""
    W, H = 19, 32                                          # one wheel
    TURN = 0.3                                             # seconds a wheel takes to the next digit

    def __init__(self, caption: str):
        super().__init__()
        self.caption, self.at, self.on = caption, 0.0, False
        need = QFontMetrics(_font(11)).horizontalAdvance(caption.upper()) + 4
        self.setFixedSize(max(3 * self.W + 18, need), HEIGHT)

    def show_seconds(self, seconds: float, on: bool) -> None:
        whole, part = divmod(max(0.0, seconds), 1.0)
        at = whole + round(max(0.0, part - 1 + self.TURN) / self.TURN, 1)
        if at != self.at or on != self.on:
            self.at, self.on = at, on
            self.update()

    @staticmethod
    @lru_cache(maxsize=None)
    def _strip(on: bool, k: float) -> QPixmap:
        """The digits 9 0 1 ... 9 0 under each other."""
        W, H = Counter.W, Counter.H
        step = H * 0.78
        pm, p = _sheet(W, step * 12, k)
        p.setFont(_font(21))
        p.setPen(QColor("#f6efdf" if on else "#9b917f"))
        for i in range(12):
            p.drawText(QRectF(0, i * step, W, step), Qt.AlignmentFlag.AlignCenter, str((i - 1) % 10))
        p.end()
        return pm

    @staticmethod
    @lru_cache(maxsize=None)
    def _frame(k: float, glass: bool) -> QPixmap:
        W, H = Counter.W, Counter.H
        w, h = 3 * W + 18, WELL_H
        pm, p = _sheet(w, h, k)
        r = QRectF(9, (h - H) / 2, 3 * W, H)
        p.setPen(NO)
        if not glass:
            p.setBrush(QColor("#0d0b0a")), p.drawRoundedRect(QRectF(0, 0, w, h), 4, 4)
            p.setBrush(_down(0, h, "#8b8275", "#b9b0a1", "#e9e1d1")), p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 4, 4)   # a metal funnel
            p.setBrush(_down(0, h, "#5d564c", "#81796c", "#c7beae")), p.drawRoundedRect(r.adjusted(-5, -5, 5, 5), 3, 3)
            p.setBrush(QColor("#080706")), p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 2, 2)
        else:
            for i in range(3):                             # each wheel is round: dark at the top and the bottom
                q = QRectF(r.left() + i * W + 0.75, r.top(), W - 1.5, H)
                g = QLinearGradient(0, q.top(), 0, q.bottom())
                for at, a in ((0, 225), (0.22, 70), (0.5, 0), (0.78, 60), (1, 215)):
                    g.setColorAt(at, QColor(0, 0, 0, a))
                p.setBrush(g), p.drawRect(q)
                p.setBrush(QColor(255, 255, 255, 16)), p.drawRect(QRectF(q.left(), q.top() + H * 0.3, q.width(), H * 0.2))
        p.end()
        return pm

    def paintEvent(self, e):
        p, k = QPainter(self), self.devicePixelRatioF()
        W, H, step = self.W, self.H, self.H * 0.78
        left = (self.width() - 3 * W - 18) / 2
        p.drawPixmap(QPointF(left, GLOW), self._frame(k, False))
        n, part = int(self.at), self.at % 1
        x, y = left + 9, GLOW + (WELL_H - H) / 2
        p.save(), p.setClipRect(QRectF(x, y, 3 * W, H))
        for i, unit in ((2, 1), (1, 10), (0, 100)):
            turn = part if unit == 1 or n % unit == unit - 1 else 0.0
            q = QRectF(x + i * W + 0.75, y, W - 1.5, H)
            p.fillRect(q, QColor("#24201c"))
            strip = self._strip(self.on, k)
            p.drawPixmap(QPointF(x + i * W, y + (H - step) / 2 - (1 + n // unit % 10 + turn) * step), strip)
        p.restore()
        p.drawPixmap(QPointF(left, GLOW), self._frame(k, True))
        p.setFont(_font(11)), p.setPen(QColor(theme.TEXT if self.on else theme.DIM))
        p.drawText(QRectF(0, GLOW + WELL_H + 4, self.width(), TEXT_H), Qt.AlignmentFlag.AlignCenter, self.caption)


class Named(QWidget):
    """Something of the ordinary window in the row of keys, with its name under it."""

    def __init__(self, w: QWidget, caption: str):
        super().__init__()
        self.caption = caption
        w.setParent(self), w.setGeometry(0, GLOW, w.minimumWidth(), WELL_H + 1)
        self.setFixedSize(w.minimumWidth(), HEIGHT)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setFont(_font(11)), p.setPen(QColor(theme.DIM))
        p.drawText(QRectF(0, GLOW + WELL_H + 4, self.width(), TEXT_H), Qt.AlignmentFlag.AlignCenter, self.caption.upper())
