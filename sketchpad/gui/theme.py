# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Look of the program. Colours and shapes live here only: a theme is a set of colours
in PALETTES, and the retro ones also what is in DESKS and _desk() below ( the knobs and VU meters in widgets.py)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

ICONS = Path(__file__).parent / "icons"
APP_ICONS = Path(__file__).resolve().parents[2] / "icons" / "hicolor"

PALETTES = {
    "dark": dict(
        BG="#1d1f24", PANEL="#272a31", RAISED="#343841", HOVER="#404550", LINE="#3a3e48", TEXT="#eceef2", DIM="#a3a8b4",
        OFF="#6b707c", ACCENT="#f39237", ON_ACCENT="#1b1206", REC="#e5484d", REC_HOVER="#f0595e", REC_OFF="#5a3437", WARN="#f5c04a",
        GOOD="#4cc38a", CURSOR="#ffffff", PICK="#4b3a29", HANDLE="#5b606c", SILENT="#5b606c",
        ROLE={"guitar": "#f39237", "acoustic": "#e0c068", "bass": "#a98bf0", "vocal": "#ee7fa0", "keys": "#8fd06a",
              "drums": "#45bfae", "other": "#64a8ee"},
        SECTION=["#6d5bd0", "#c2673a", "#2f8f83", "#3d78b8", "#a8487c"]),
    "light": dict(
        BG="#eceef1", PANEL="#fbfbfc", RAISED="#e1e4e9", HOVER="#d2d7de", LINE="#c6cbd3", TEXT="#1d2026", DIM="#59606d",
        OFF="#9aa1ad", ACCENT="#e58222", ON_ACCENT="#1b1206", REC="#d63a40", REC_HOVER="#e2494f", REC_OFF="#e6c3c5", WARN="#b87800",
        GOOD="#1f9a63", CURSOR="#1d2026", PICK="#fbe3cb", HANDLE="#a9b0bb", SILENT="#b3b9c3",
        ROLE={"guitar": "#d8711a", "acoustic": "#a98414", "bass": "#7a56d6", "vocal": "#cf4672", "keys": "#4d9427",
              "drums": "#14877a", "other": "#2f78c4"},
        SECTION=["#6d5bd0", "#c2673a", "#2f8f83", "#3d78b8", "#a8487c"]),
    # a mixing desk of around 1980: black metal, cream letters, wooden sides
    "retro": dict(
        BG="#191614", PANEL="#2b2825", RAISED="#45403a", HOVER="#544e46", LINE="#4d463e", TEXT="#f0e4c9", DIM="#bfb196",
        OFF="#7d7362", ACCENT="#e8a13a", ON_ACCENT="#1d1408", REC="#c9382a", REC_HOVER="#da4a3a", REC_OFF="#55302a", WARN="#f2bd48",
        GOOD="#8fb457", CURSOR="#fff3d6", PICK="#4a3a22", HANDLE="#746a5b", SILENT="#6b6255",
        ROLE={"guitar": "#e88b2e", "acoustic": "#d9bd62", "bass": "#b48ad0", "vocal": "#e07f78", "keys": "#9dbb5c",
              "drums": "#5fb3a1", "other": "#7ba7cc"},
        SECTION=["#7a4f86", "#a8572c", "#3f7a68", "#48688f", "#96463f"]),
    # the silver front of a hi-fi of the seventies: brushed aluminium, black print, displays the colour of a VU meter
    "retro-light": dict(
        BG="#c5c2bb", PANEL="#d9d6cf", RAISED="#bbb7ae", HOVER="#b3aea3", LINE="#a89f8b", TEXT="#1b1815", DIM="#453f37",
        OFF="#827c71", ACCENT="#c8741a", ON_ACCENT="#1d1408", REC="#b8281c", REC_HOVER="#cf3e2e", REC_OFF="#c99f97", WARN="#9a5f00",
        GOOD="#4f7a1e", CURSOR="#1b1815", PICK="#e3c795", HANDLE="#8d877b", SILENT="#aaa18c",
        ROLE={"guitar": "#cc6512", "acoustic": "#957414", "bass": "#7b4d9c", "vocal": "#bb453f", "keys": "#5a7d1d",
              "drums": "#1f7a6a", "other": "#336795"},
        SECTION=["#7a4f86", "#a8572c", "#3f7a68", "#48688f", "#96463f"]),
}
# What only the retro desks have. A key: (top edge, face at the top, face at the bottom, lower edge, slope, foot).
DESKS = {
    "retro": dict(
        metal="black", sheen=(0, 26, 6, 20, 0), plate=("rgba(255,236,208,30)", "rgba(255,236,208,17)", "rgba(255,236,208,9)"), rim="#0b0908", light="#5c554d",
        field="#121010", field_line="#4d463e", field_text="#f0e4c9", groove="#0f0d0c", groove_light="#57504a", scroll="rgba(0,0,0,90)",
        grip=("#8d8375", "#5a5248", "#3b352e"), lip="#635a50", paper="",
        face=("#8f8576", "#5b5349", "#433d36", "#6b6256", "#312b26", "#1a1714"), over=("#a59a89", "#6b6357", "#514a41", "#8b8071", "#37312b", "#211d19"),
        off=("#46403a", "#35302b", "#2d2925", "#3d3832", "#231f1c", "#191613"), down=("#26211d", "#3b352f", "#443d36", "#231f1b"),
        cap="#3b3630", window="#3b332a", sign="#f0e4c9", window_sign="#d2c09a", shape=(150, 115, 118), front=(150, 260), dish=(175, 112, 150)),
    "retro-light": dict(
        metal="silver", sheen=(0, 95, 15, 75, 0), plate=("rgba(255,255,255,105)", "rgba(255,255,255,62)", "rgba(255,255,255,40)"), rim="#7d776c", light="#fbf9f4",
        field="#f7ebcb", field_line="#6f685c", field_text="#211b14", groove="#23201c", groove_light="#f7f5ef", scroll="rgba(0,0,0,45)",
        grip=("#6d655a", "#423c35", "#26221e"), lip="#f7f5ef", paper="#f3e6c3",
        face=("#ffffff", "#e9e6df", "#c6c2b8", "#f4f2ec", "#96907f", "#6b6558"), over=("#ffffff", "#f7f5f0", "#d8d4cb", "#ffffff", "#a69f8e", "#787264"),
        off=("#d9d6cf", "#cbc8c0", "#bfbbb2", "#d0cdc5", "#a39d90", "#8a8476"), down=("#8f897c", "#b5b0a5", "#c4c0b6", "#837d70"),
        cap="#c9c5bb", window="#bfbaae", sign="#1b1815", window_sign="#3a332a", shape=(118, 108, 112), front=(145, 215), dish=(128, 104, 118)),
}
SHEEN = (0, 0.24, 0.52, 0.8, 1)  # where the light falls across the plate
METAL = Path(__file__).parent / "metal"
# what the settings can say, by style and light: "system" follows the light or dark setting of the desktop
CHOICES = {("modern", "light"): "light", ("modern", "dark"): "dark", ("modern", "system"): "system",
           ("retro", "light"): "retro-light", ("retro", "dark"): "retro", ("retro", "system"): "retro-system"}
name = "dark"                   # the palette in use; its colours are names in this module: theme.TEXT, theme.ROLE...
globals().update(PALETTES[name])
DESK: dict = {}                 # not empty on the retro desks


def split(choice: str) -> tuple[str, str]:
    """The style and the light of a choice in the settings; what is not known is the look of a new installation."""
    return next((k for k, v in CHOICES.items() if v == choice), ("retro", "system"))


def resolve(choice: str) -> str:
    """The palette for a choice. A desktop that does not say what it uses gets the silver desk, or the dark modern look."""
    style, light = split(choice)
    if light == "system":
        S, now = Qt.ColorScheme, QGuiApplication.styleHints().colorScheme()
        light = "light" if now == S.Light or now == S.Unknown and style == "retro" else "dark"
    return CHOICES[style, light]


def use(choice: str) -> str:
    """Take the colours of one theme. A window keeps the look it was built with, so it has to be made again after this."""
    global name, DESK
    wanted = resolve(choice)
    name, DESK = wanted, DESKS.get(wanted, {})
    globals().update(PALETTES[name])
    pixmap.cache_clear(), icon.cache_clear()
    return name


def palette() -> QPalette:
    """For what the style sheet does not reach: links, placeholders, parts of the standard dialogs."""
    p, R = QPalette(), QPalette.ColorRole
    for role, c in ((R.Window, BG), (R.Base, BG), (R.AlternateBase, PANEL), (R.Button, RAISED), (R.WindowText, TEXT), (R.Text, TEXT),
                    (R.ButtonText, TEXT), (R.ToolTipBase, RAISED), (R.ToolTipText, TEXT), (R.PlaceholderText, OFF),
                    (R.Highlight, ACCENT), (R.HighlightedText, ON_ACCENT), (R.Link, ACCENT)):
        p.setColor(role, QColor(c))
    return p


@lru_cache(maxsize=None)
def pixmap(name: str, color: str | None = None, size: int = 20, ratio: float = 2.0) -> QPixmap:
    svg = (ICONS / f"{name}.svg").read_text(encoding="utf-8").replace("currentColor", color or TEXT)
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


@lru_cache(maxsize=None)
def icon(name: str, color: str | None = None, checked: str | None = None) -> QIcon:
    ic = QIcon(pixmap(name, color))
    ic.addPixmap(pixmap(name, OFF), QIcon.Mode.Disabled)
    if checked:
        ic.addPixmap(pixmap(name, checked), QIcon.Mode.Normal, QIcon.State.On)
    return ic


def app_icon() -> QIcon:
    """All sizes of the program icon; the small ones are drawn separately."""
    ic = QIcon()
    for s in (16, 22, 24, 32, 36, 48, 64, 72, 96, 128, 192, 256, 512):
        f = APP_ICONS / f"{s}x{s}" / "apps" / "guitar-sketchpad.png"
        if f.exists():
            ic.addFile(str(f))
    return ic


def dress(app) -> None:
    app.setPalette(palette())
    app.setStyleSheet(stylesheet())


def stylesheet() -> str:
    down, tick = (ICONS / "down.svg").as_posix(), (ICONS / "tick.svg").as_posix()
    css = f"""
* {{ font-size: 14px; }}
QWidget {{ color: {TEXT}; }}
QMainWindow, QDialog, QMessageBox, QInputDialog {{ background: {BG}; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 5px; }}
QMenuBar {{ background: {BG}; padding: 2px 6px; }}
QMenuBar::item {{ padding: 5px 10px; border-radius: 5px; background: transparent; }}
QMenuBar::item:selected {{ background: {RAISED}; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE}; padding: 5px; }}
QMenu::item {{ padding: 7px 28px 7px 14px; border-radius: 5px; }}
QMenu::item:selected {{ background: {HOVER}; }}
QMenu::item:disabled {{ color: {OFF}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}
QFrame#panel, QFrame#lane {{ background: {PANEL}; border-radius: 10px; }}
QLabel {{ background: transparent; }}
QLabel#dim {{ color: {DIM}; font-size: 13px; }}
QLabel#time {{ font-size: 28px; font-weight: 600; }}
QLabel#status {{ color: {DIM}; }}
QLabel#status[warn="true"] {{ color: {WARN}; }}
QLabel#warning {{ background: {BG}; border: 1px solid {WARN}; border-radius: 6px; padding: 10px 12px; }}
QLabel#empty {{ color: {DIM}; font-size: 19px; }}
QPushButton, QToolButton {{ background: {RAISED}; border: 1px solid transparent; border-radius: 8px; padding: 7px 13px; }}
QPushButton:hover, QToolButton:hover {{ background: {HOVER}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {LINE}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {OFF}; background: {PANEL}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {ACCENT}; }}
QPushButton:default {{ background: {ACCENT}; color: {ON_ACCENT}; font-weight: 600; }}
QToolButton#small {{ padding: 4px; }}
QToolButton#role {{ padding: 3px; background: transparent; }}
QToolButton#role[choice="true"]:hover {{ background: {HOVER}; }}
QWidget#head[picked="true"] {{ background: {PICK}; border-top-left-radius: 10px; border-bottom-left-radius: 10px; }}
QToolButton#solo {{ padding: 4px 0; min-width: 18px; font-weight: 700; color: {DIM}; }}
QToolButton#solo:checked {{ background: {WARN}; color: {ON_ACCENT}; }}
QPushButton#tags {{ background: transparent; color: {DIM}; font-size: 13px; padding: 4px 8px; }}
QPushButton#tags:hover {{ background: {RAISED}; }}
QToolButton::menu-indicator {{ image: none; }}
QPushButton#play, QPushButton#record {{ font-size: 16px; font-weight: 600; padding: 11px 13px; }}
QPushButton#record {{ background: {REC}; color: white; }}
QPushButton#record:hover {{ background: {REC_HOVER}; }}
QPushButton#record:disabled {{ background: {REC_OFF}; color: {OFF}; }}
QPushButton#seg {{ border-radius: 0; background: {RAISED}; padding: 7px 12px; color: {DIM}; }}
QPushButton#seg[side="left"] {{ border-top-left-radius: 8px; border-bottom-left-radius: 8px; }}
QPushButton#seg[side="right"] {{ border-top-right-radius: 8px; border-bottom-right-radius: 8px; }}
QPushButton#seg:hover {{ background: {HOVER}; }}
QPushButton#seg:checked {{ background: {ACCENT}; color: {ON_ACCENT}; font-weight: 600; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit, QComboBox {{
  background: {BG}; border: 1px solid {LINE}; border-radius: 6px; padding: 5px 8px;
  selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QSpinBox, QDoubleSpinBox {{ padding: 4px 6px; }}
QLineEdit#title {{ background: transparent; border-color: transparent; font-size: 22px; font-weight: 600; padding: 3px 8px; }}
QLineEdit#title:hover, QLineEdit#name:hover {{ border-color: {LINE}; }}
QLineEdit#title:focus, QLineEdit#name:focus {{ border-color: {ACCENT}; background: {BG}; }}
QLineEdit#name {{ background: transparent; border-color: transparent; font-weight: 600; font-size: 15px; padding: 2px 5px; }}
QComboBox {{ padding: 6px 10px; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{down}"); width: 12px; height: 12px; }}
QCheckBox, QRadioButton {{ spacing: 8px; }}
QListWidget {{ outline: 0; padding: 6px 0; }}
QListWidget::item {{ padding: 6px 12px; border: 0; }}
QListWidget::item:selected {{ background: {ACCENT}; color: {ON_ACCENT}; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {DIM}; border-radius: 8px; background: transparent; }}
QRadioButton::indicator:checked {{ border-color: {ACCENT}; background: qradialgradient(cx: 0.5, cy: 0.5, radius: 0.5, fx: 0.5, fy: 0.5,
  stop: 0 {ACCENT}, stop: 0.55 {ACCENT}, stop: 0.65 transparent); }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {DIM}; border-radius: 4px; background: transparent; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{tick}"); }}
QCheckBox::indicator:disabled {{ border-color: {LINE}; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINE}; selection-background-color: {HOVER}; outline: none; }}
QSlider {{ background: transparent; min-height: 20px; }}
QSlider::groove:horizontal {{ height: 4px; background: {BG}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider#pan::sub-page:horizontal {{ background: {BG}; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; background: {TEXT}; }}
QSlider::handle:horizontal:hover, QSlider::handle:horizontal:focus {{ background: {ACCENT}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: {PANEL}; width: 14px; border-radius: 6px; }}
QScrollBar:horizontal {{ background: {PANEL}; height: 14px; border-radius: 6px; }}
QScrollBar::handle {{ background: {HANDLE}; border-radius: 4px; margin: 2px; }}
QScrollBar::handle:hover {{ background: {ACCENT}; }}
QScrollBar::handle:disabled {{ background: {RAISED}; }}
QScrollBar::handle:vertical {{ min-height: 36px; }}
QScrollBar::handle:horizontal {{ min-width: 36px; }}
QPushButton#loop {{ padding: 11px 11px; }}
QPushButton#loop:checked {{ background: {GOOD}; }}
QPushButton#back {{ padding: 11px 10px; font-weight: 600; }}
QPushButton#back[on="true"] {{ color: {REC}; border-color: {REC}; }}
QToolButton#zoom {{ padding: 5px 7px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""
    return css + (_desk() + _keycaps() if DESK else "")


def _desk() -> str:
    """Plates of brushed metal, sunk fields, faders."""
    d = DESK
    sheen = "qlineargradient(x1:0, y1:0, x2:1, y2:0, " + ", ".join(f"stop:{at} rgba(255,255,255,{a})" for at, a in zip(SHEEN, d["sheen"])) + ")"
    grip = "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {0}, stop:0.44 {1}, stop:0.45 #fff3d6, stop:0.55 #fff3d6, stop:0.56 {1}, stop:1 {2})".format(*d["grip"])
    return f"""
QMainWindow, QDialog, QMessageBox, QInputDialog {{ background-color: {BG}; background-image: url("{(METAL / (d['metal'] + '.png')).as_posix()}"); }}
QMenuBar {{ background: {sheen}; }}
QFrame#panel, QFrame#lane {{ border-radius: 3px; border: 1px solid {d["rim"]}; border-top-color: {d["light"]};
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {d["plate"][0]}, stop:0.08 {d["plate"][1]}, stop:1 {d["plate"][2]}); }}
QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit, QComboBox, QListWidget {{ border-radius: 2px; background: {d["field"]}; color: {d["field_text"]};
  border-color: {d["field_line"]}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{ color: {OFF}; }}
QLineEdit#title, QLineEdit#name {{ background: transparent; color: {TEXT}; border-color: transparent; }}
QLabel#time {{ color: #ffb23e; background: #120d08; border: 1px solid #0a0807; border-bottom-color: {d["lip"]}; border-radius: 3px;
  font-family: monospace; font-size: 25px; padding: 5px 6px; }}
QSlider::groove:horizontal {{ height: 5px; background: {d["groove"]}; border-bottom: 1px solid {d["groove_light"]}; border-radius: 1px; }}
QSlider::sub-page:horizontal {{ background: {d["groove"]}; }}
QSlider::handle:horizontal, QSlider::handle:horizontal:hover, QSlider::handle:horizontal:focus {{ width: 22px; height: 16px; margin: -7px 0;
  border-radius: 2px; border: 1px solid #0d0b0a; background: {grip}; }}
QScrollBar:vertical, QScrollBar:horizontal {{ border-radius: 2px; background: {d["scroll"]}; }}
"""


# All other buttons as small keys in a dark opening: a face, an edge that catches the light, and under it the slope of
# the front, as on the big keys (retro.py). Pressed, the slope almost disappears, the label goes down and the shade of the
# opening falls over the top. Only what stays on (solo, mute) is lit.
def _key(shine: str, top: str, low: str, edge: str, front: str, foot: str, at: float) -> str:
    return (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {shine}, stop:0.05 {shine}, stop:0.08 {top}, stop:{at - 0.05:.2f} {low}, "
            f"stop:{at - 0.03:.2f} {edge}, stop:{at:.2f} {edge}, stop:{at + 0.02:.2f} {front}, stop:1 {foot})")


def _in(shade: str, top: str, low: str, front: str) -> str:
    return (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #050403, stop:0.10 #0b0908, stop:0.13 {shade}, stop:0.32 {top}, "
            f"stop:0.92 {low}, stop:0.94 {front}, stop:1 {front})")


def _keycaps() -> str:
    face, over, off, down = DESK["face"], DESK["over"], DESK["off"], _in(*DESK["down"])
    gold = ("#ffe3a4", "#f3b655", "#d08a2a", "#ffcf7c", "#8a5414", "#5d380b")
    big, small, lit = 0.78, 0.84, _in("#8a5414", "#f0ab3e", "#ffc866", "#8a5414")
    out = "QToolButton#small, QToolButton#zoom, QToolButton#solo"
    each = lambda state: ", ".join(f"{x}:{state}" for x in out.split(", "))
    return f"""
QPushButton, QToolButton {{ border: 2px solid #0a0807; border-radius: 4px; color: {TEXT}; padding: 5px 12px 10px 12px; background: {_key(*face, big)}; }}
QPushButton:hover, QToolButton:hover {{ background: {_key(*over, big)}; }}
QPushButton:default {{ color: {ON_ACCENT}; background: {_key(*gold, big)}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {OFF}; background: {_key(*off, big)}; }}
QPushButton:pressed, QToolButton:pressed {{ padding: 10px 12px 5px 12px; background: {down}; }}
QPushButton:default:pressed {{ background: {lit}; }}
QPushButton:focus, QToolButton:focus {{ border-color: #0a0807; border-left-color: {ACCENT}; border-right-color: {ACCENT}; }}
{out} {{ padding: 3px 3px 7px 3px; background: {_key(*face, small)}; }}
QToolButton#solo {{ min-width: 18px; padding: 3px 0 7px 0; color: {TEXT}; }}
{each("hover")} {{ background: {_key(*over, small)}; }}
{each("disabled")} {{ color: {OFF}; background: {_key(*off, small)}; }}
{each("pressed")} {{ padding: 7px 3px 3px 3px; background: {down}; }}
QToolButton#small:checked {{ padding: 7px 3px 3px 3px; background: {lit}; }}
QToolButton#solo:checked, QToolButton#solo:pressed {{ padding: 7px 0 3px 0; }}
QToolButton#solo:checked {{ color: #2a1704; background: {lit}; }}
QPushButton#tags, QToolButton#role {{ background: transparent; border: 2px solid transparent; padding: 2px; }}
QPushButton#tags {{ color: {DIM}; }}
"""
