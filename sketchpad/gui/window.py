# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""The main window."""
from __future__ import annotations

import json
import math
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QScrollBar, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .. import __version__, analysis, bundle, compare, config, drums, edit, harmony, mixer
from ..i18n import languages, set_language, tr
from ..project import PROJECT_FILE, Marker, Project, Section
from . import retro, theme
from .dialogs import AlignDialog, AnalysisDialog, AudioDialog, in_background
from ..voice import COMMANDS, ready
from .engine import Engine, before_refresh, note, voice
from .help import AboutDialog, HelpDialog
from .link import Link, LinkDialog
from .tools import ExportDialog, HarmonyDialog, TabDialog
from .voice_control import VoiceControl, VoiceDialog, busy_with_dialog
from .widgets import (VU, Case, HEADER_W, MIN_SPAN, BarsField, Instruments, LevelField, Lane, Meter, RecordingLane, Ruler, Segments,
                      Slider, TempoField, Timeline, role_name)

UNDO_STEPS = 200
METERS = list(drums.PATTERNS)
SCROLLBAR_W = 14
MARGIN = 14


def jams_dir(cfg: dict) -> Path:
    if cfg.get("jams_dir"):
        return Path(cfg["jams_dir"])
    music = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MusicLocation)
    return Path(music or Path.home()) / "Jams"


def free_path(path: Path) -> Path:
    p, i = path, 2
    while p.exists():
        p, i = path.with_name(f"{path.name} {i}"), i + 1
    return p


def window_time(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:05.2f}"


def folder_name(name: str) -> str:
    return mixer._safe(name).strip(" .") or tr("Jam")


class Window(QMainWindow):
    reopen = staticmethod(lambda old: None)      # set by app.py: puts a new window in place of this one

    def __init__(self):
        super().__init__()
        self.cfg = config.load()
        self.engine = Engine()
        self.tl = Timeline()
        self.lanes: list[Lane] = []
        self.rec_lane: RecordingLane | None = None
        self.play_from = 0.0
        self.busy = ""                      # "Finding the tempo..." and the like
        self.project = self._blank()
        self.setWindowTitle("Guitar SketchPad")
        self.setMinimumHeight(560)

        self.retro = bool(theme.DESK)
        retro.forget()
        self.link = Link(self)
        self.voice = VoiceControl(self, self.cfg)
        self.voice.heard.connect(self.obey)
        self.voice.failed.connect(lambda e: (self.say(e, warn=True), self._show_voice()))
        self._build_menus()
        QApplication.styleHints().colorSchemeChanged.connect(self._scheme_changed)
        root = Case()
        self.setCentralWidget(root)
        col = QVBoxLayout(root)
        side = MARGIN + (Case.SIDE - 4 if theme.DESK else 0)
        col.setContentsMargins(side, 6, side, 8), col.setSpacing(10)
        col.addLayout(self._build_title_row())
        col.addWidget(self._build_transport())
        col.addWidget(self._build_tempo_panel())
        col.addLayout(self._build_ruler())
        col.addWidget(self._build_tracks(), 1)
        col.addLayout(self._build_time_bar())
        col.addWidget(self._build_master())
        self.status = QLabel("")
        self.status.setObjectName("status"), self.status.setWordWrap(True)
        self.status.setMinimumHeight(24)
        col.addWidget(self.status)

        self.tick = QTimer(self, interval=40)
        self.tick.timeout.connect(self._tick)
        self.save_timer = QTimer(self, interval=500, singleShot=True)
        self.save_timer.timeout.connect(self._save_now)
        self.drum_timer = QTimer(self, interval=350, singleShot=True)
        self.drum_timer.timeout.connect(self._render_drums)
        self.taps: list[float] = []
        self.past: list[dict] = []            # states of the jam; the last one is the present
        self.future: list[dict] = []
        self.merge_next = False               # the next change belongs to the step before it
        self.sel: tuple | None = None         # (track, from, to)
        self.clipboard: tuple | None = None   # (jam folder, clips, length)
        self.bars_typed = False               # the number of bars was chosen by hand
        self.follow = True                    # the picture turns the page while playing
        self.soloed: set[str] = set()         # files of the soloed tracks
        self.picked: set[str] = set()         # files of the selected tracks: what is done to one is done to all
        self.pick_from = ""                   # where a Shift + click starts
        self.back_timer = QTimer(self, interval=100)
        self.back_timer.timeout.connect(self._back_tick)
        self.tap_timer = QTimer(self, interval=900, singleShot=True)
        self.tap_timer.timeout.connect(self._use_taps)
        for key, fn in (("Space", self.toggle_play), ("Ctrl+R", self.toggle_record), ("Home", self.to_start),
                        ("T", self.tap), ("B", self.bookmark), ("L", self.b_loop.click), ("K", self.save_back), ("Escape", self.clear_picks)):
            QShortcut(QKeySequence(key), self, activated=fn, autoRepeat=False)
        self._show_project()
        root.setFocusPolicy(Qt.FocusPolicy.ClickFocus)     # a click beside a field leaves it
        root.setFocus()
        self._fit_buttons(root)
        if not self.retro:
            self.b_start.setFixedWidth(44)
        for w in (self.tempo_panel, root, self):         # sizes without the hidden buttons
            w.layout().invalidate(), w.layout().activate()
        self.resize(1280, 800)

    @staticmethod
    def _fit_buttons(root) -> None:
        for b in root.findChildren(QPushButton):            # never squeeze a label
            b.ensurePolished()
            b.setMinimumWidth(max(b.minimumWidth(), b.sizeHint().width()))

    # ---- building the window ------------------------------------------------
    def _build_menus(self) -> None:
        m = self.menuBar().addMenu(tr("&Jam"))
        self.a_new = m.addAction(tr("New jam"), QKeySequence.StandardKey.New, self.new_jam)
        self.a_open = m.addAction(tr("Open jam..."), QKeySequence.StandardKey.Open, self.choose_jam)
        self.a_unzip = m.addAction(tr("Import a jam from a ZIP file..."), self.choose_zip)
        self.recent_menu = m.addMenu(tr("Recent jams"))
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        self.a_import = m.addAction(tr("Add an audio file..."), self.import_file)
        self.a_reference = m.addAction(tr("Add a reference track..."), lambda: self.import_file(reference=True))
        self.a_notes = m.addAction(tr("Notes..."), self.edit_notes)
        self.a_tags = m.addAction(tr("Tags and status..."), self.edit_tags)
        self.a_export = m.addAction(tr("Export to a folder..."), QKeySequence("Ctrl+E"), self.export)
        self.a_zip = m.addAction(tr("Export as a ZIP file..."), self.save_zip)
        self.a_folder = m.addAction(tr("Show the jam's folder"), self.show_folder)
        m.addSeparator()
        m.addAction(tr("Quit"), QKeySequence("Ctrl+Q"), self.close)

        m = self.menuBar().addMenu(tr("&Edit"))
        self.a_undo = m.addAction(tr("Undo"), QKeySequence("Ctrl+Z"), self.undo)
        self.a_redo = m.addAction(tr("Redo"), self.redo)
        self.a_redo.setShortcuts([QKeySequence("Ctrl+Shift+Z"), QKeySequence("Ctrl+Y")])
        m.addSeparator()
        self.a_split = m.addAction(tr("Split at the cursor"), QKeySequence("S"), self.split_here)
        self.a_del = m.addAction(tr("Delete part"), QKeySequence("Delete"), self.delete_part)
        self.a_copy = m.addAction(tr("Copy part"), QKeySequence("Ctrl+C"), self.copy_part)
        self.a_cut = m.addAction(tr("Cut part"), QKeySequence("Ctrl+X"), self.cut_part)
        self.a_paste = m.addAction(tr("Paste at the cursor"), QKeySequence("Ctrl+V"), self.paste_part)
        m.addSeparator()
        self.a_mark = m.addAction(tr("Bookmark here") + "\tB", self.bookmark)
        m.addSeparator()
        self.a_level = m.addAction(tr("Make the tracks equally loud, without clipping"), self.level_all)
        self.a_align = m.addAction(tr("Align two recordings..."), self.align)
        m.addSeparator()
        self.a_drums_on = m.addAction(tr("Drums in the selected part"), lambda: self.drums_in_part(True))
        self.a_drums_off = m.addAction(tr("No drums in the selected part"), lambda: self.drums_in_part(False))
        self.a_section_part = m.addAction(tr("New section from the selected part"), self.add_section)

        m = self.menuBar().addMenu(tr("&View"))
        a = m.addAction(tr("Zoom in"), lambda: self.zoom(1.5))
        a.setShortcuts([QKeySequence("Ctrl++"), QKeySequence("Ctrl+=")])
        m.addAction(tr("Zoom out"), QKeySequence("Ctrl+-"), lambda: self.zoom(1 / 1.5))
        m.addAction(tr("Whole jam in the window"), QKeySequence("Ctrl+0"), self.zoom_fit)
        self.a_zoom_sel = m.addAction(tr("Zoom to the selected part"), QKeySequence("Ctrl+9"), self.zoom_part)

        m = self.menuBar().addMenu(tr("&Analysis"))
        self.a_compare = m.addAction(tr("Compare two tracks") + "...", lambda: self.analyse("compare"))
        self.a_check = m.addAction(tr("Check sound") + "...", lambda: self.analyse("check"))
        m.addSeparator()
        self.a_harmony = m.addAction(tr("Key and chords") + "...", self.show_harmony)
        self.a_tab = m.addAction(tr("Tablature") + "...", self.show_tab)

        m = self.menuBar().addMenu(tr("&Options"))
        self.a_audio = m.addAction(tr("Audio device..."), self.audio_device)
        self.a_timing = m.addAction(tr("Timing of new takes..."), self.timing)
        self.a_back = m.addAction(tr("Keep the last 60 seconds"))
        self.a_back.setCheckable(True)
        self.a_back.triggered.connect(self.keep_back)
        self.a_ai = m.addAction(tr("Connection with an AI app (MCP)..."), self.ai_dialog)
        self.a_voice = m.addAction(tr("Voice commands (English)..."), self.voice_dialog)
        m.addSeparator()
        sub = m.addMenu(tr("Show levels in"))
        group = QActionGroup(self)
        for unit, text in (("%", tr("Percent (%)")), ("dB", tr("Decibels (dB)"))):
            a = QAction(text, self, checkable=True, checked=self.cfg["level_unit"] == unit)
            a.triggered.connect(lambda _=False, u=unit: self.set_unit(u))
            group.addAction(a)
            sub.addAction(a)
        name = tr("Language")                        # the English word stays, so it can be found in any language
        sub = m.addMenu(name if name == "Language" else f"{name} (Language)")
        group = QActionGroup(self)
        for code, name in languages():
            a = QAction(name, self, checkable=True, checked=self.cfg["language"] == code)
            a.triggered.connect(lambda _=False, c=code: self.set_language(c))
            group.addAction(a)
            sub.addAction(a)
        sub = m.addMenu(tr("Look"))
        self.look_menu, now = sub, theme.split(self.cfg["theme"])
        for i, part in enumerate(((("retro", tr("Retro")), ("modern", tr("Modern"))),
                                  (("light", tr("Light")), ("dark", tr("Dark")), ("system", tr("As the system"))))):
            group = QActionGroup(self)
            sub.addSeparator() if i else None
            for code, name in part:
                a = QAction(name, self, checkable=True, checked=now[i] == code)
                a.triggered.connect(lambda _=False, i=i, c=code: self.set_theme(theme.CHOICES[(c, now[1]) if i == 0 else (now[0], c)]))
                group.addAction(a)
                sub.addAction(a)
        self.a_jams = m.addAction(tr("Folder for new jams..."), self.choose_jams_dir)

        m = self.menuBar().addMenu(tr("&Help"))
        self.help_window = None
        m.addAction(tr("Help") + "...", QKeySequence("F1"), self.help)
        m.addAction(tr("Quick guide"), self.guide)
        m.addAction(tr("About"), self.about)

        self.b_voice = QToolButton()                   # there only while the program listens
        self.b_voice.setObjectName("small"), self.b_voice.setIcon(theme.icon("vocal", theme.GOOD))
        self.b_voice.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.b_voice.setToolTip(tr("Listening to voice commands. Click to change or turn it off."))
        self.b_voice.clicked.connect(lambda: self.voice_dialog())
        self.menuBar().setCornerWidget(self.b_voice)
        self._show_voice()

    @staticmethod
    def _button(text: str, icon: str, tip: str, fn, name: str = "", color: str | None = None) -> QPushButton:
        b = QPushButton(theme.icon(icon, color), f" {text}" if text else "")
        b.setToolTip(tip), b.setObjectName(name)
        b.clicked.connect(lambda: fn())
        return b

    def _build_title_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        self.title = QLineEdit()
        self.title.setObjectName("title"), self.title.setToolTip(tr("Click to rename this jam"))
        self.title.returnPressed.connect(self.title.clearFocus)
        self.title.editingFinished.connect(self._rename_jam)
        self.b_new = self._button(tr("New jam"), "plus", tr("Start a new jam (this one is already saved)"), self.new_jam)
        self.b_open = self._button(tr("Open"), "open", tr("Open another jam"), self.choose_jam)
        self.b_compare = self._button(tr("Compare"), "compare", tr("Compare two tracks: level, position, frequency clashes"),
                                      lambda: self.analyse("compare"))
        self.b_check = self._button(tr("Check sound"), "check", tr("Is the low end muddy, is the top harsh"),
                                    lambda: self.analyse("check"))
        self.b_export = self._button(tr("Export"), "export", tr("Mix, separate tracks, drum MIDI and notes for your DAW"),
                                     self.export)
        self.b_tags = QPushButton()
        self.b_tags.setObjectName("tags"), self.b_tags.setToolTip(tr("Tags and status..."))
        self.b_tags.clicked.connect(lambda: self.edit_tags())
        row.addWidget(self.title, 1), row.addWidget(self.b_tags)
        self.vu = []
        if theme.DESK:
            for text, tip in ((tr("INPUT"), tr("Input level. Red on the right means the recording clips: turn the input down.")), (tr("MIX L"), tr("The mix, left")), (tr("MIX R"), tr("The mix, right"))):
                self.vu.append(VU(text, tip))
                row.addWidget(self.vu[-1])
            row.addSpacing(6)
        for b in (self.b_new, self.b_open, self.b_compare, self.b_check, self.b_export):
            row.addWidget(b)
        return row

    def _build_transport(self) -> QFrame:
        f = QFrame()
        f.setObjectName("panel")
        row = QHBoxLayout(f)
        row.setContentsMargins(12, 12, 12, 12), row.setSpacing(8)
        self.b_start = self._button("", "start", tr("Back to the start (Home)"), self.to_start, "play")
        self.b_play = self._button(tr("Play"), "play", tr("Play / stop (Space)"), self.toggle_play, "play")
        self.b_play.setMinimumWidth(96)
        self.b_rec = self._button(tr("Record"), "record", tr("Record a new track from the cursor (Ctrl+R)"),
                                  self.toggle_record, "record", "#ffffff")
        self.b_rec.setMinimumWidth(110)
        self.b_loop = QPushButton(theme.icon("loop", theme.TEXT, theme.ON_ACCENT), "")
        self.b_loop.setObjectName("loop"), self.b_loop.setCheckable(True)
        self.b_loop.setToolTip(tr("Loop (L): repeat the selected part, or this section when nothing is selected"))
        self.b_loop.setAccessibleName(tr("Loop"))
        self.b_loop.setFixedWidth(44)
        self.b_loop.toggled.connect(self._loop_toggled)
        self.b_back = self._button("", "back60", "", lambda: self.keep_back(not self.engine.back_on), "back")
        self.b_back.setFixedWidth(82)
        self.b_back.setAccessibleName(tr("Keep the last 60 seconds"))
        self.b_take = self._button("", "totrack", tr("Make a track from the last 60 seconds (K)"), self.save_back, "back")
        self.b_take.setAccessibleName(tr("Make a track from the last 60 seconds (K)"))
        self.b_take.setFixedWidth(40)
        self.time = QLabel("0:00.0")
        self.time.setObjectName("time"), self.time.setMinimumWidth(104)
        self.time.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.role = Instruments("guitar")
        self.input = Segments([("mono", tr("Mono"), None, tr("One input channel")),
                               ("stereo", tr("Stereo"), None, tr("Two input channels, keeps stereo reverb and delay")),
                               ("several", tr("Several"), None, "")], self.cfg["input"])
        self.input.changed.connect(lambda v: (self._set_cfg(input=v), self._back_restart()))
        self._show_inputs()
        self.meter = Meter()
        self.meter.setMinimumWidth(50)
        if self.vu:
            self.vu[0].latch = True                        # clipping stays seen for the whole take
            self.meter.fed.connect(lambda v: self.vu[0].feed(max(v)))
            self.meter.cleared.connect(self.vu[0].clear)
        phones = QLabel()
        phones.setPixmap(theme.pixmap("headphones", theme.DIM, 20))
        phones.setFixedWidth(22)
        self.volume = Slider(-300, 0, 0, snap=8)       # not above 0 dB: the engine would clip
        self.volume.setFixedWidth(66), self.volume.setAccessibleName(tr("Listening volume"))
        tip = tr("How loud you hear it. It does not change the recording or the export.")
        self.volume.setToolTip(tip)
        self.volume_field = LevelField(self.cfg["level_unit"], self.volume.maximum() / 10, tip)
        self.volume_field.setAccessibleName(tr("Listening volume")), self.volume_field.setFixedWidth(66)
        self.volume_field.changed.connect(self._volume_typed)
        self.volume.setValue(round(self.cfg["volume_db"] * 10))
        self.volume.valueChanged.connect(self._volume)
        self._volume()
        if self.retro:
            self._desk_controls(row)
        else:
            for w in (self.b_start, self.b_play, self.b_loop, self.b_rec, self.b_back, self.b_take, self.time, self.role, self.input):
                row.addWidget(w)
        row.addWidget(self.meter, 100)
        if self.retro:
            row.addStretch(1)
        row.addSpacing(8 if self.retro else 0)
        row.addWidget(phones), row.addWidget(self.volume), row.addSpacing(6 if self.retro else 0), row.addWidget(self.volume_field)
        return f

    def _desk_controls(self, row) -> None:
        """The retro desk: keys, a switch and a counter in place of the buttons."""
        for w in (self.b_start, self.b_play, self.b_loop, self.b_rec, self.b_back, self.b_take, self.role, self.input):
            w.setParent(None), w.deleteLater()
        K = retro.Key
        self.b_start = K("start", tr("Start"), tr("Back to the start (Home)"))
        self.b_play = K("play", tr("Play"), tr("Play / stop (Space)"), "green", 72)
        self.b_stop = K("stop", tr("Stop"), tr("Stop playing or recording (Space)"))
        self.b_loop = K("loop", tr("Loop"), tr("Loop (L): repeat the selected part, or this section when nothing is selected"), light="amber")
        self.b_rec = K("record", tr("Record"), tr("Record a new track from the cursor (Ctrl+R)"), "red", 72)
        self.b_back = K("back60", tr("Keep"), "", light="red")
        self.counter = retro.Counter(tr("LAST 60 s"))
        self.b_take = K("totrack", tr("To track"), tr("Make a track from the last 60 seconds (K)"))
        self.b_start.clicked.connect(lambda: self.to_start())
        self.b_play.clicked.connect(lambda: self.toggle_play())
        self.b_stop.clicked.connect(lambda: self.engine.state != "idle" and self.stop())
        self.b_rec.clicked.connect(lambda: self.toggle_record())
        self.b_back.clicked.connect(lambda: self.keep_back(not self.engine.back_on))
        self.b_take.clicked.connect(lambda: self.save_back())
        self.b_loop.setCheckable(True)
        self.b_loop.toggled.connect(self._loop_toggled), self.b_loop.toggled.connect(self.b_loop.shine)
        self.role = retro.InstrumentKeys("guitar")
        self.input = retro.Toggle(self.cfg["input"])
        self.input.changed.connect(lambda v: (self._set_cfg(input=v), self._back_restart(), self._show_input_bars()))
        self._show_inputs()
        row.setSpacing(0), row.setContentsMargins(7, 7, 14, 5)
        self.time.setMinimumWidth(104), self.meter.setMinimumWidth(56)
        for w in (self.b_start, self.b_play, self.b_stop, self.b_loop, self.b_rec, self.b_back, self.counter, self.b_take, 5,
                  retro.Named(self.time, tr("Time")), 4, self.role, 4, self.input, 10):
            row.addSpacing(w) if isinstance(w, int) else row.addWidget(w)

    def _show_input_bars(self) -> None:
        """The VU meter is enough for one take; lamps for every channel only when several inputs are recorded."""
        self.meter.setVisible(self.input.value() == "several")

    def _show_inputs(self) -> None:
        """The third button is there only for those who set up several inputs."""
        rows = self.cfg["inputs"]
        if self.retro and isinstance(self.input, retro.Toggle):
            self.input.several(tr("Several") if rows else "")
            if self.cfg["input"] == "several" and not rows:
                self.cfg["input"] = "mono"
            self.input.set(self.cfg["input"])
            self._show_input_bars()
            return
        b = self.input.buttons["several"]
        b.setVisible(bool(rows)), b.setText(tr("Several") + f" ({len(rows)})")
        b.setToolTip(tr("Every input becomes its own track:") + "\n" + "\n".join(
            f"{' + '.join(map(str, r['channels']))}: {r['name']}" for r in rows))
        last = self.input.buttons["stereo"]
        last.setProperty("side", "mid" if rows else "right")
        last.style().unpolish(last), last.style().polish(last)
        if self.cfg["input"] == "several" and not rows:
            self.cfg["input"] = "mono"
        self.input.set(self.cfg["input"])

    def _channels(self) -> tuple[int, ...]:
        """The input channels of the next take, in the order of its tracks."""
        ch, how = int(self.cfg["channel"]), self.input.value()
        if how == "several":
            return tuple(c for r in self.cfg["inputs"] for c in r["channels"])
        return (ch, ch + 1) if how == "stereo" else (ch,)

    def _build_tempo_panel(self) -> QFrame:
        f = self.tempo_panel = QFrame()
        f.setObjectName("panel")
        row = QHBoxLayout(f)
        row.setContentsMargins(14, 9, 14, 9), row.setSpacing(8)

        def dim(t):
            lab = QLabel(t)
            lab.setObjectName("dim")
            return lab

        def small(text, icon, tip, fn):
            b = QToolButton()
            b.setToolTip(tip), b.clicked.connect(lambda: fn())
            if icon:
                b.setIcon(theme.icon(icon)), b.setObjectName("small")
            b.setText(text)
            return b
        self.section = QComboBox()
        self.section.setMinimumWidth(150), self.section.setMaximumWidth(320)
        self.section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.section.setToolTip(tr("Part of the jam these settings belong to"))
        self.section.activated.connect(self._section_picked)
        self.b_section = small("", "plus", tr("New section with its own tempo and meter: from the selected part, or from the cursor on"),
                               self.add_section)
        self.b_section_more = QToolButton()
        self.b_section_more.setObjectName("small"), self.b_section_more.setIcon(theme.icon("more"))
        self.b_section_more.setToolTip(tr("Rename, move or remove this section"))
        self.b_section_more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.b_section_more)
        menu.addAction(tr("Rename..."), self.rename_section)
        self.a_section_here = menu.addAction(tr("Start this section at the cursor"), self.move_section)
        self.a_section_rm = menu.addAction(tr("Remove section"), self.remove_section)
        self.b_section_more.setMenu(menu)
        self.bpm = TempoField()
        self.bpm.setToolTip(tr("Type the tempo; the drums follow"))
        self.bpm.valueChanged.connect(lambda v: self._edit_section(bpm=v))
        self.b_half = small("\u00f72", "", tr("Half the tempo"), lambda: self._scale_tempo(0.5))
        self.b_double = small("\u00d72", "", tr("Double the tempo"), lambda: self._scale_tempo(2))
        self.b_tap = small(tr("Tap"), "", tr("Tap the tempo: click here, or press T, in time with the music"), lambda: None)
        self.b_tap.pressed.connect(self.tap)              # the press, not the release, is the beat
        self.sig = QComboBox()
        self.sig.addItems(METERS)
        self.sig.setToolTip(tr("Beats in a bar. Set it before \"Find tempo\", it helps a lot."))
        self.sig.activated.connect(lambda: self._edit_section(time_sig=self.sig.currentText()))
        self.b_find = self._button(tr("Find tempo"), "tempo", tr("Listen to the recording and suggest the tempo"),
                                   self.find_tempo)
        self.b_beat_l = small("", "left", tr("Bar 1 starts one beat earlier"), lambda: self._shift_beat(-1))
        self.b_beat_r = small("", "right", tr("Bar 1 starts one beat later (if the kick lands on the wrong beat)"),
                              lambda: self._shift_beat(1))
        self.b_drums = self._button(tr("Add drums"), "drums", tr("Make a drum track that follows the tempo. With a part selected: only there."), self.add_drums,
                                    color=theme.ROLE["drums"])
        self.bars = BarsField()
        self.bars.setToolTip(tr("How many bars of drums to make. After a recording, 0 means as long as the recording."))
        self.bars.valueChanged.connect(self._set_bars)
        self.l_bars, self.l_beat = dim(tr("Bars")), dim(tr("Beat 1"))
        for w in (dim(tr("Section")), self.section, self.b_section, self.b_section_more, 14, dim(tr("Tempo")), self.bpm,
                  self.b_half, self.b_double, self.b_tap, 14, dim(tr("Meter")), self.sig, self.b_find, 14, self.l_beat,
                  self.b_beat_l, self.b_beat_r, self.l_bars, self.bars):
            row.addSpacing(w) if isinstance(w, int) else row.addWidget(w, 3 if w is self.section else 0)
        row.addStretch(1)
        row.addWidget(self.b_drums)
        return f

    def _build_ruler(self) -> QHBoxLayout:
        row = self.ruler_row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0), row.setSpacing(0)
        side = QWidget()
        side.setFixedWidth(HEADER_W)
        z = QHBoxLayout(side)
        z.setContentsMargins(12, 0, 12, 0), z.setSpacing(6)
        lab = QLabel(tr("Zoom"))
        lab.setObjectName("dim")
        z.addStretch(), z.addWidget(lab)
        for icon, tip, fn in (("minus", tr("Zoom out") + " (Ctrl+-)", lambda: self.zoom(1 / 1.5)),
                              ("plus", tr("Zoom in") + " (Ctrl++, Ctrl + " + tr("mouse wheel") + ")", lambda: self.zoom(1.5)),
                              ("fit", tr("Whole jam in the window") + " (Ctrl+0)", self.zoom_fit)):
            b = QToolButton()
            b.setObjectName("zoom"), b.setIcon(theme.icon(icon)), b.setToolTip(tip), b.setAccessibleName(tip)
            b.clicked.connect(lambda _=False, f=fn: f())
            z.addWidget(b)
        row.addWidget(side)
        self.ruler = Ruler(self.tl)
        self.ruler.seek.connect(self._seek_click)
        self.ruler.zoomed.connect(self.zoom), self.ruler.panned.connect(self._pan_view)
        self.ruler.mark_menu.connect(self._mark_menu)
        row.addWidget(self.ruler)
        return row

    def _build_time_bar(self) -> QHBoxLayout:
        row = self.time_row = QHBoxLayout()
        row.setContentsMargins(HEADER_W, 0, 0, 0)
        self.time_bar = QScrollBar(Qt.Orientation.Horizontal)
        self.time_bar.setAccessibleName(tr("Move along the jam"))
        self.time_bar.valueChanged.connect(self._time_bar_moved)
        row.addWidget(self.time_bar)
        return row

    def _build_master(self) -> QFrame:
        f = self.master_panel = QFrame()
        f.setObjectName("panel")
        row = QHBoxLayout(f)
        row.setContentsMargins(12, 6, 14, 6), row.setSpacing(8)
        name = QLabel(f"<b>{tr('Whole mix')}</b>")
        self.master = Slider(-300, 120, 0, snap=5)
        self.master_field = LevelField(self.cfg["level_unit"])
        tip = tr("Level of the whole mix, also in the export. Double-click: back to 100 %")
        name.setToolTip(tip), self.master.setToolTip(tip)
        self.master.setAccessibleName(tr("Whole mix"))
        self.master.valueChanged.connect(lambda: self._set_master(self.master.user_value() / 10))
        self.master_field.changed.connect(self._set_master)
        self.out_meter = Meter()
        self.out_meter.setToolTip(tr("Level of the mix. Red on the right means it is too loud: turn the mix down."))
        self.out_meter.reset(2)
        if self.vu:
            self.out_meter.fed.connect(lambda v: (self.vu[1].feed(v[0]), self.vu[2].feed(v[-1])))
        head = QWidget()
        head.setFixedWidth(HEADER_W - 24)
        h = QHBoxLayout(head)
        h.setContentsMargins(0, 0, 0, 0), h.setSpacing(8)
        h.addWidget(name), h.addWidget(self.master, 1), h.addWidget(self.master_field)
        row.addWidget(head), row.addSpacing(4), row.addWidget(self.out_meter, 1)
        return f

    def _build_tracks(self) -> QScrollArea:
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.verticalScrollBar().rangeChanged.connect(    # keep the ruler above the waveforms
            lambda lo, hi: (self.ruler_row.setContentsMargins(0, 0, SCROLLBAR_W if hi > lo else 0, 0),
                            self.time_row.setContentsMargins(HEADER_W, 0, SCROLLBAR_W if hi > lo else 0, 0)))
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        self.track_col = QVBoxLayout(inner)
        self.track_col.setContentsMargins(0, 0, 0, 0), self.track_col.setSpacing(8)
        self.empty = QLabel(tr("Press Record and play your idea.\nNo click, no setup. The tempo and the drums come after.\n\n"
                            "Or start with drums: set the tempo, meter and bars above, then Add drums."))
        self.empty.setObjectName("empty"), self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.track_col.addWidget(self.empty, 1)
        self.track_col.addStretch()
        self.scroll.setWidget(inner)
        return self.scroll

    # ---- jam: new, open, save -------------------------------------------------
    def _blank(self) -> Project:
        """A jam that exists only in memory until something is recorded in it."""
        name = f"{tr('Jam')} {datetime.now():%Y-%m-%d %H-%M}"
        return Project(path=free_path(jams_dir(self.cfg) / name), name=name)

    @property
    def on_disk(self) -> bool:
        return (self.project.path / PROJECT_FILE).exists()

    def _ensure_on_disk(self) -> None:
        if not self.on_disk:
            (self.project.path / "audio").mkdir(parents=True, exist_ok=True)
            self.project.save()
            self._remember()

    def _remember(self) -> None:
        me = str(self.project.path)
        recent = [me] + [r for r in self.cfg["recent"] if r != me]
        self._set_cfg(last_jam=me, recent=recent[:10])

    def _set_cfg(self, **kw) -> None:
        self.cfg.update(kw)
        try:
            config.save(self.cfg)
        except OSError as e:
            self.say(tr("The settings could not be saved: {e}", e=e), warn=True)

    def changed(self) -> None:
        self.save_timer.start()
        self._undo_buttons()

    # ---- undo ----------------------------------------------------------------------
    def _commit(self) -> None:
        """Every save is also an undo step when something changed; a whole slider move is one."""
        now = json.loads(json.dumps(self.project.state()))
        if self.past and now == self.past[-1]:
            self.merge_next = False
            return
        if self.merge_next and len(self.past) > 1:
            self.past.pop()
        self.merge_next = False
        self.past = (self.past + [now])[-UNDO_STEPS:]
        self.future = []
        self._undo_buttons()

    def _undo_buttons(self) -> None:
        free = self.engine.state != "record" and not self.busy
        self.a_undo.setEnabled(free and (len(self.past) > 1 or self.save_timer.isActive()))
        self.a_redo.setEnabled(free and bool(self.future))

    def _flush(self) -> None:
        """Changes still waiting for their timers become part of the jam now."""
        if self.drum_timer.isActive():
            self._render_drums()
        self._save_now()

    def undo(self) -> None:
        if self.engine.state == "record" or self.busy:
            return
        self._flush()
        if len(self.past) > 1:
            self.future.append(self.past.pop())
            self._restore(self.past[-1])
            self.say(tr("Undone."))

    def redo(self) -> None:
        if self.engine.state == "record" or self.busy:
            return
        self._flush()
        if self.future:
            self.past.append(self.future.pop())
            self._restore(self.past[-1])
            self.say(tr("Done again."))

    def _restore(self, state: dict) -> None:
        p = self.project
        old = [t for t in p.tracks if t.kind == "drums"]
        p.restore(state)
        try:
            kept = p.files_in_use()
            for t in old:
                if t.file not in kept:             # drums can be made again at any time
                    (p.path / t.file).unlink(missing_ok=True)
                    p._cache.pop(t.file, None)
            p.sort_files()                         # the drums need to know how long the takes are
            for t in p.tracks:
                if t.kind == "drums":
                    p.replace_audio(t, drums.render_drums(p))
            p.save()
        except (OSError, ValueError) as e:
            self.say(tr("The jam could not be saved: {e}", e=e), warn=True)
        self._show_project()

    def _save_now(self) -> bool:
        self.save_timer.stop()
        self._commit()
        if not self.on_disk:
            return True
        try:
            self.project.save()
            return True
        except OSError as e:
            self.say(tr("The jam could not be saved: {e}", e=e), warn=True)
            return False

    def _leave_jam(self) -> bool:
        """Before another jam takes over: stop and save."""
        if self.engine.state == "record":
            self.stop()
        self.stop()
        if self.drum_timer.isActive():
            self._render_drums()
        return self._save_now()

    def new_jam(self) -> None:
        if not self._leave_jam():
            return
        self._set_project(self._blank())
        self.say(tr("New jam. Press Record when you are ready."))

    def choose_jam(self) -> None:
        start = jams_dir(self.cfg)
        d = QFileDialog.getExistingDirectory(self, tr("Open a jam (choose its folder)"),
                                             str(start if start.exists() else Path.home()))
        if d:
            self.open_jam(d)

    def choose_zip(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, tr("Import a jam from a ZIP file"), str(Path.home()), "ZIP (*.zip)")
        if f:
            self.open_zip(f)

    def open_zip(self, f) -> None:
        """Unpacked among the other jams, then opened like any of them."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            path = bundle.open_zip(f, jams_dir(self.cfg))
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, tr("Import a jam from a ZIP file"), tr("This file could not be opened.\n\n{e}", e=e))
            return
        QApplication.restoreOverrideCursor()
        if self.open_jam(path):
            self.say(tr("Unpacked to {path}", path=path))

    def save_zip(self) -> None:
        self.stop()
        self._flush()
        d = ExportDialog(self, self.cfg["export_mix"], self.cfg["export_stems"], None)
        if not d.exec():
            return
        self._set_cfg(export_mix=d.mix(), export_stems=d.stems())
        name = folder_name(self.project.name)
        f, _ = QFileDialog.getSaveFileName(self, tr("Export as a ZIP file"), str(Path.home() / f"{name}.zip"),
                                           "ZIP (*.zip)")
        if f:
            self.write_zip(Path(f) if f.lower().endswith(".zip") else Path(f + ".zip"), d.mix(), d.stems())

    def write_zip(self, f: Path, mix=("wav",), stems: str = "wav") -> None:
        if self.drum_timer.isActive():
            self._render_drums()
        p = self.project

        def done(_, err):
            if self.project is p:
                self.busy = ""
                self._refresh()
            if err is not None:
                QMessageBox.warning(self, tr("Export as a ZIP file"), tr("The ZIP file could not be made.\n\n{err}", err=err))
                return
            self.say(tr("Saved: {f} ({mb:.1f} MB)", f=f, mb=f.stat().st_size / 1e6))
        self.busy = tr("Packing the jam...")
        self.say(self.busy)
        self._refresh()
        in_background(self, lambda: bundle.save_zip(p, f, mix, stems), done)

    def open_jam(self, path) -> bool:
        path = Path(path).expanduser().resolve()
        if not self._leave_jam():
            return False
        try:
            p = Project.load(path)
            for t in list(p.tracks):
                p.load_audio(t)
        except Exception as e:           # not a jam, damaged file, missing audio
            if not (path / PROJECT_FILE).exists():
                text = tr("There is no jam in this folder:\n{path}\n\nChoose the folder of one jam.", path=path)
            else:
                text = tr("This jam could not be opened:\n{path}\n\n{e}", path=path, e=e)
            QMessageBox.warning(self, tr("Open jam"), text)
            return False
        self._set_project(p)
        self._remember()
        self.say("")
        if any(t.kind == "drums" for t in p.tracks):
            self._render_drums()          # made by an older version: keep sound and MIDI the same
        return True

    def open_last(self) -> None:
        last = self.cfg.get("last_jam")
        if last and (Path(last) / PROJECT_FILE).exists():
            self.open_jam(last)

    def _fill_recent(self) -> None:
        self.recent_menu.clear()
        for r in self.cfg["recent"]:
            if (Path(r) / PROJECT_FILE).exists() and Path(r) != self.project.path:
                self.recent_menu.addAction(Path(r).name + self._recent_tags(r), lambda r=r: self.open_jam(r))
        if self.recent_menu.isEmpty():
            self.recent_menu.addAction(tr("(none)")).setEnabled(False)

    def _recent_tags(self, folder: str) -> str:
        try:
            d = json.loads((Path(folder) / PROJECT_FILE).read_text(encoding="utf-8"))
            text = self._tags_text(d.get("status", ""), d.get("tags", []))
        except (OSError, ValueError, AttributeError, TypeError):
            return ""
        return f"   ({text})" if text else ""

    def _set_project(self, p: Project) -> None:
        self.project = p
        self.busy = ""
        if self.engine.sr != p.sample_rate:
            self.engine.sr = p.sample_rate
            self._back_restart()
        self.tl.cursor = self.play_from = 0.0
        self.engine.clear_back()                 # what was played belongs to the jam before
        self.soloed, self.picked = set(), set()
        self.tl.chords = []
        self.bars_typed = False
        self.tl.show(0.0, math.inf)
        self.b_loop.setChecked(False)
        self.meter.reset()
        self._show_project()                    # also fills in the 100 % levels of older jams
        self.past, self.future, self.merge_next = [], [], False
        self._commit()

    def _rename_jam(self) -> None:
        p, name = self.project, self.title.text().strip()
        if not name or name == p.name:
            self.title.setText(p.name)
            return
        if self.engine.state != "idle":
            self.stop()
        p.name = name
        # keep the folder name in step, but only for folders this program made
        if p.path.parent == jams_dir(self.cfg):
            target = p.path.with_name(folder_name(name))
            if target != p.path:
                target = free_path(target)
                if self.on_disk:
                    old = str(p.path)
                    try:
                        p.path.rename(target)
                    except OSError as e:
                        self.say(tr("The jam is renamed, but its folder is not: {e}", e=e), warn=True)
                        target = p.path
                    self.cfg["recent"] = [r for r in self.cfg["recent"] if r != old]
                p.path = target
        self._save_now()
        if self.on_disk:
            self._remember()
        self.setWindowTitle(name)

    # ---- showing ----------------------------------------------------------------
    def say(self, text: str, warn: bool = False) -> None:
        self.status.setText(text)
        self.status.setProperty("warn", warn)
        self.status.style().unpolish(self.status), self.status.style().polish(self.status)

    def _show_project(self) -> None:
        self.title.setText(self.project.name)
        self.setWindowTitle(self.project.name)
        self.sel = None
        self._show_tags()
        for lane in self.lanes:
            self.track_col.removeWidget(lane)
            lane.hide(), lane.deleteLater()
        self.lanes = []
        self.bars.blockSignals(True)
        self.bars.setMinimum(1)
        self.bars.blockSignals(False)
        self._refresh_timeline()
        for t in self.project.tracks:
            self._add_lane(t)
        self._show_picks()
        self._refresh()
        self.centralWidget().setFocus()         # keys go to the window, not into some field

    def _add_lane(self, track) -> Lane:
        lane = Lane(self.project, track, self.tl, self.cfg["level_unit"])
        lane.edited.connect(self._mix_changed)
        lane.renamed.connect(lambda name, t=track: self._rename_track(t, name))
        lane.role_changed.connect(lambda _: self.changed())
        lane.remove.connect(lambda t=track: self.remove_track(t))
        lane.room_changed.connect(self._room_changed)
        lane.wave.seek.connect(self._seek_click)
        lane.wave.zoomed.connect(self.zoom), lane.wave.panned.connect(self._pan_view)
        lane.wave.selected.connect(lambda s, t=track: self._select(t, s))
        lane.wave.pick.connect(lambda at, t=track: self._pick_part(t, at))
        lane.wave.moved.connect(self._move_part)
        lane.wave.grabbed.connect(lambda a, b, to, t=track: self.move_recording(t, a, b, to))
        lane.wave.guided.connect(self._guide)
        lane.wave.menu.connect(lambda at, pos, t=track: self._part_menu(t, at, pos))
        lane.solo.setChecked(track.file in self.soloed)
        lane.solo_changed.connect(lambda ln=lane: self._solo_changed(ln))
        lane.picked.connect(lambda how, t=track: self.pick_track(t, how))
        lane.wave.picked.connect(lambda how, t=track: self.pick_track(t, how))
        lane.leveled.connect(lambda db, t=track: [x.shift_level(db) for x in self._peers(t)])
        lane.muted.connect(lambda on, t=track: [x.set_mute(on) for x in self._peers(t)])
        lane.wave.dragged.connect(lambda s, t=track: self._drag_peers(t, s))
        lane.reference_changed.connect(lambda on, t=track: self.set_reference(t, on))
        self.track_col.insertWidget(len(self.lanes), lane)
        self.lanes.append(lane)
        self.tl.edges += [(lane.wave, t) for c in lane.wave.clips for t in c]
        return lane

    def _refresh_timeline(self, total: float | None = None) -> None:
        """Longer or shorter; the sections and bookmarks anew."""
        self.tl.set_project(self.project, total or self.project.end() or 30.0)
        self._show_view()

    # ---- the last minute ---------------------------------------------------------
    def _back_restart(self, quiet: bool = False) -> None:
        """Keep listening whenever nothing else needs the input. Quiet: nobody asked for it just now."""
        want = self.cfg["always_back"] and self.engine.state != "record" and self.isVisible()
        self.engine.stop_back()
        if want:
            try:
                chans = self._channels()
                if len(chans) > 8:
                    raise ValueError(tr("The last 60 seconds can be kept for at most 8 channels at once."))
                self.engine.start_back(self.cfg["device"], chans)
                self.meter.reset(len(self.engine.back_meter))
            except Exception as e:
                if not quiet:
                    self.say(str(e), warn=True)
        self.back_timer.start() if self.engine.back_on else self.back_timer.stop()
        self._show_back()

    def _show_back(self) -> None:
        on, kept = self.engine.back_on, self.engine.back_seconds
        sec = int(kept) if on else 60
        if self.retro:
            self.counter.show_seconds(kept, on), self.b_back.shine(on), self.b_back.hold(on)
        text = f" {sec // 60}:{sec % 60:02d}" if on else " 60 s"
        if text != self.b_back.text():
            self.b_back.setText(text)
        if self.b_back.property("on") != on:
            self.b_back.setProperty("on", on)
            self.b_back.setIcon(theme.icon("back60", theme.REC if on else theme.TEXT))
            self.b_back.style().unpolish(self.b_back), self.b_back.style().polish(self.b_back)
            self.b_back.setToolTip(tr("The last 60 seconds are being kept. Click to stop that.") if on else
                                   tr("Click to always keep the last 60 seconds you played, without pressing Record"))
        self.a_back.setChecked(self.cfg["always_back"])
        self.b_back.setEnabled(self.engine.state != "record")
        self.b_take.setEnabled(self.engine.state != "record" and kept > 0)

    def _back_tick(self) -> None:
        if self.engine.back_lost:
            self.engine.stop_back()
            self.back_timer.stop()
            self.meter.rest()
            note("the device stopped while listening")
            self.say(tr("The audio device stopped working."), warn=True)
        elif self.engine.back_on:
            self.meter.feed(self.engine.read_back_meter())
        self._show_back()

    def keep_back(self, on: bool) -> None:
        self._set_cfg(always_back=on)
        self._back_restart()
        if not on:                               # a click by mistake must not lose what was just played
            self.meter.rest()
            self.say(tr("The last 60 seconds are no longer kept. What was played until now can still become a track (K)."))
        elif self.engine.back_on:
            self.say(tr("From now on the last 60 seconds are kept, in memory only. Liked something? Click the button \"To track\" (K). "
                        "Another click on the same button turns this off."))

    def save_back(self) -> None:
        """Turns what was just played into a track, as if Record had been pressed in time."""
        if self.engine.state == "record":
            return
        if not self.engine.back_seconds:
            if not self.engine.back_on:
                self.keep_back(True)
            return
        self.stop()
        got = self.engine.grab(self.cfg["latency_ms"], self.cfg["latency_adjust_ms"])
        if got is None or len(got[0]) < self.project.sample_rate // 2:
            self.say(tr("Nothing was heard in the last 60 seconds."))
            return
        take, start = got
        try:
            self._ensure_on_disk()
        except OSError as e:
            self.say(tr("The jam could not be saved: {e}", e=e), warn=True)
            return
        if start is None:                        # not played along: at the cursor, like a normal take
            start = self.tl.cursor if self.project.tracks else 0.0
            if start >= self.project.end() - 0.05:
                start = 0.0
        self.engine.clear_back()
        self.plan = self._plan(take.shape[1])
        self._keep_take(take, start, 0)
        self._refresh()

    # ---- zoom -------------------------------------------------------------------
    def _show_view(self) -> None:
        """Draw what the timeline shows now, and put the scroll bar in step."""
        tl, bar = self.tl, self.time_bar
        bar.blockSignals(True)
        bar.setRange(0, round((tl.total - tl.span) * 100))
        bar.setPageStep(max(1, round(tl.span * 100))), bar.setSingleStep(max(1, round(tl.span * 5)))
        bar.setValue(round(tl.start * 100))
        bar.setEnabled(bar.maximum() > 0)
        bar.blockSignals(False)
        tl.edges = [(x.wave, t) for x in self.lanes for c in x.wave.clips for t in c]
        self.ruler.refresh()
        for lane in self.lanes + ([self.rec_lane] if self.rec_lane else []):
            lane.wave.redraw()

    def _time_bar_moved(self, v: int) -> None:
        self.tl.show(v / 100, self.tl.span)
        self._show_view()
        self.follow = self._cursor_in_view()

    def _pan_view(self, part: float) -> None:
        self.time_bar.setValue(self.time_bar.value() + round(part * self.tl.span * 100))

    def _cursor_in_view(self) -> bool:
        return self.tl.start <= self.tl.cursor <= self.tl.start + self.tl.span

    def zoom(self, factor: float, at: float | None = None) -> None:
        """Closer (factor > 1) or further; the time at the mouse, or the cursor, stays where it is."""
        tl = self.tl
        if at is None:
            at = (tl.cursor - tl.start) / tl.span if self._cursor_in_view() else 0.5
        t = tl.start + at * tl.span
        span = max(MIN_SPAN, tl.span / factor)
        tl.show(t - at * span, span)
        self._show_view()
        self.follow = self._cursor_in_view()

    def zoom_fit(self) -> None:
        self.tl.show(0.0, math.inf)
        self._show_view()
        self.follow = True

    def zoom_part(self) -> None:
        if self.sel:
            _, a, b = self.sel
            self.tl.show(a - 0.05 * (b - a), 1.1 * (b - a))
            self._show_view()
            self.follow = self._cursor_in_view()

    def _turn_page(self) -> None:
        """While playing zoomed in: when the cursor leaves the picture, show the next part.
        Whoever scrolled away to look at something else is left alone."""
        tl = self.tl
        if self._cursor_in_view():
            self.follow = True
        elif self.follow:
            tl.show(tl.cursor - 0.03 * tl.span, tl.span)
            self._show_view()

    # ---- loop ---------------------------------------------------------------------
    def _loop_range(self) -> tuple[float, float] | None:
        """The selected part, else the section at the cursor, else the whole jam."""
        end = self.project.end()
        if self.sel:
            a, b = self.sel[1:]
        else:
            s, secs = self.current_section(), self.project.sorted_sections()
            i = secs.index(s) if s else -1
            a = s.start if s else 0.0
            b = secs[i + 1].start if s and i + 1 < len(secs) else end
        b = min(b, end)
        return (a, b) if b - a >= 0.1 else None

    def _loop_toggled(self, on: bool) -> None:
        self._set_loop(self._loop_range() if on else None)
        if on and self.tl.loop is None:
            self.b_loop.setChecked(False)
        elif on:
            a, b = self.tl.loop
            self.say(tr("Loop from {a} to {b}. Recording plays straight through.", a=window_time(a), b=window_time(b)))
            if self.engine.state == "play" and not a <= self.tl.cursor < b:
                self._seek(a)

    def _set_loop(self, loop) -> None:
        self.tl.loop = loop
        self.engine.set_loop(loop)
        self.ruler.update()

    def _refresh(self) -> None:
        """Bring buttons, tempo panel and the player in line with the jam."""
        p, state = self.project, self.engine.state
        idle, rec = state == "idle", state == "record"
        audio = p.takes()
        self.empty.setVisible(not p.tracks and not self.rec_lane)
        if self.retro:
            self.b_play.hold(state == "play"), self.b_rec.hold(rec)
        self.b_play.setText(tr(" Stop") if state == "play" else tr(" Play"))
        self.b_play.setIcon(theme.icon("stop" if state == "play" else "play"))
        self.b_rec.setText(tr(" Stop") if rec else tr(" Record"))
        self.b_rec.setIcon(theme.icon("stop" if rec else "record", "#ffffff"))
        self.b_play.setEnabled(bool(p.tracks) and not rec)
        self.b_start.setEnabled(not rec)
        for w in (self.role, self.input, self.title, self.b_new, self.b_open, self.a_new, self.a_open, self.a_unzip,
                  self.a_import, self.a_reference,
                  self.a_audio, self.a_timing, self.a_jams, self.recent_menu.menuAction()):
            w.setEnabled(not rec)
        for w in (self.b_compare, self.a_compare):
            w.setEnabled(len(p.tracks) >= 2 and not rec)
        played = any(t.kind == "audio" for t in p.tracks)
        for w in (self.a_harmony, self.a_tab):
            w.setEnabled(played and not rec)
        for w in (self.b_check, self.a_check, self.a_zip):
            w.setEnabled(bool(p.tracks) and not rec and not self.busy)
        for w in (self.b_export, self.a_export):
            w.setEnabled(any(not t.reference for t in p.tracks) and not rec and not self.busy)
        self.a_folder.setEnabled(self.on_disk)

        s = self.current_section()
        self.tempo_panel.setEnabled(not rec)
        self.section.clear()
        for x in p.sorted_sections():
            self.section.addItem(x.name)
        if s:
            self.section.setCurrentIndex(p.sorted_sections().index(s))
        self.section.setToolTip(tr("{name}: the settings here belong to this part", name=s.name) if s else "")
        for w in (self.section, self.b_section, self.b_section_more, self.b_beat_l, self.b_beat_r, self.b_half,
                  self.b_double):
            w.setEnabled(s is not None)
        has_drums = any(t.kind == "drums" for t in p.tracks)
        show = {w: bool(audio) for w in (self.l_beat, self.b_beat_l, self.b_beat_r, self.b_half, self.b_double,
                                         self.b_find)}                # corrections of what was found in a recording
        show.update({w: not audio or has_drums and p.drum_bars > 0 for w in (self.l_bars, self.bars)})
        show[self.b_drums] = not has_drums
        for w in sorted(show, key=show.get):      # hide first: all of them at once would widen the window
            w.setVisible(show[w])
        self.b_loop.setEnabled(bool(p.tracks) and not rec)
        if self.tl.loop and self.tl.loop[1] > p.end() + 0.01:
            self.b_loop.setChecked(False)        # the jam became shorter than the loop
        self.bars.blockSignals(True)
        self.bars.setMinimum(0 if audio else 1)
        if not (audio or has_drums and p.drum_bars or self.bars_typed):         # about a minute; the loop does the rest
            bar = s.bar_seconds() if s else 2.4                   # 100 BPM, 4/4
            self.bars.setValue(max(4, 4 * round(60 / bar / 4)))
        if has_drums and p.drum_bars or audio:
            self.bars.setValue(p.drum_bars)
        self.bars.blockSignals(False)
        self.a_section_rm.setEnabled(len(p.sections) > 1)
        self.bpm.blockSignals(True)
        self.bpm.setValue(s.bpm if s else 100)
        self.bpm.blockSignals(False)
        if s and self.sig.findText(s.time_sig) < 0:
            self.sig.addItem(s.time_sig)
        self.sig.setCurrentText(s.time_sig if s else "4/4")
        self.b_find.setEnabled(not self.busy)
        self.b_drums.setEnabled(s is not None or not audio)
        self.master_panel.setVisible(bool(p.tracks))
        self._show_master()
        self._edit_buttons()
        self._undo_buttons()
        self._show_back()
        self._load_voices()
        self._show_time()

    def _load_voices(self) -> None:
        solo = self.soloed & {t.file for t in self.project.tracks}
        self.engine.voices = tuple(voice(self.project, t, silent=bool(solo) and t.file not in solo)
                                   for t in self.project.tracks)
        self.engine.master = mixer.db_to_lin(self.project.master_db)

    def _solo_changed(self, lane: Lane) -> None:
        for x in self._peers(lane.track):
            x.solo.blockSignals(True)
            x.solo.setChecked(lane.solo.isChecked())
            x.solo.blockSignals(False)
        self.soloed = {lane.track.file for lane in self.lanes if lane.solo.isChecked()}
        self._load_voices()

    def _show_master(self) -> None:
        self.master.blockSignals(True)
        if not self.master.isSliderDown():
            self.master.setValue(round(self.project.master_db * 10))
        self.master.blockSignals(False)
        self.master_field.set_db(self.project.master_db)

    def _set_master(self, db: float) -> None:
        self.project.master_db = round(db, 2)
        self._show_master()
        self.out_meter.reset(2)
        self._mix_changed()

    def _show_time(self) -> None:
        t = int(self.tl.cursor * 10) / 10
        self.time.setText(f"{int(t // 60)}:{t % 60:04.1f}")
        self.ruler.move_cursor()
        for lane in self.lanes:
            lane.wave.move_cursor()
        if self.rec_lane:
            self.rec_lane.wave.move_cursor()

    # ---- playing and recording ------------------------------------------------------
    def _volume(self) -> None:
        db = self.volume.user_value() / 10
        self.engine.volume = 0.0 if self.volume.value() <= self.volume.minimum() else mixer.db_to_lin(db)
        self.cfg["volume_db"] = db
        self.volume_field.set_db(db if self.engine.volume else -60.0)

    def _volume_typed(self, db: float) -> None:
        self.volume.setValue(max(self.volume.minimum(), round(db * 10)))
        self._volume()

    def _seek(self, t: float) -> None:
        self.tl.cursor = self.play_from = t
        if self.engine.state == "play":
            self.engine.seek(t)
        self._show_time()

    def _seek_click(self, t: float) -> None:
        if self.engine.state == "record":
            return
        before = self.current_section()
        self._seek(t)
        if self.current_section() is not before:
            self._refresh()

    def to_start(self) -> None:
        if self.engine.state != "record":
            self._seek_click(0.0)

    def toggle_play(self) -> None:
        if self.engine.state == "record":
            self.stop()
            return
        if self.engine.state == "play":
            self.stop()
            return
        end = self.project.end()
        if not end:
            return
        if self.tl.loop:
            if not self.tl.loop[0] <= self.tl.cursor < self.tl.loop[1] - 0.05:
                self.tl.cursor = self.tl.loop[0]
        elif self.tl.cursor >= end - 0.05:
            self.tl.cursor = 0.0
        self.play_from = self.tl.cursor
        self.follow = True
        self._load_voices()
        self.out_meter.reset(2)
        try:
            self.engine.play(self.cfg["device"], self.tl.cursor, end)
        except Exception as e:
            QMessageBox.warning(self, tr("Cannot play"), str(e))
            self._back_restart()
            return
        if self.cfg["always_back"] and not self.engine.back_on:
            self._back_restart(quiet=True)
        self.tick.start()
        self._refresh()

    def toggle_record(self) -> None:
        if self.engine.state == "record":
            self.stop()
            return
        self.stop()
        if self.drum_timer.isActive():
            self._render_drums()
        try:
            self._ensure_on_disk()
        except OSError as e:
            QMessageBox.warning(self, tr("Cannot record"), tr("The jam folder could not be made.\n\n{e}\n\nChoose another place in Options > Folder "
                "for new jams.", e=e))
            return
        start = self.tl.cursor if self.project.tracks else 0.0
        if start >= self.project.end() - 0.05:
            start = 0.0
        self._load_voices()
        chans = self._channels()
        role = self.role.value()
        self.plan = self._plan(len(chans))
        self.meter.reset(len(chans))
        try:
            self.engine.record(self.cfg["device"], chans, start,
                               self.cfg["latency_ms"], self.cfg["latency_adjust_ms"])
        except Exception as e:
            QMessageBox.warning(self, tr("Cannot record"), str(e))
            self._back_restart()
            self._refresh()
            return
        self.tl.cursor = start
        self.follow = True
        self.rec_lane = RecordingLane(self.tl, ", ".join(x["name"] for x in self.plan), role, start)
        self.rec_lane.wave.zoomed.connect(self.zoom), self.rec_lane.wave.panned.connect(self._pan_view)
        self.track_col.insertWidget(len(self.lanes), self.rec_lane)
        QTimer.singleShot(0, lambda: self.rec_lane and self.scroll.ensureWidgetVisible(self.rec_lane))
        self._refresh_timeline(max(self.tl.total, start + 30.0))
        self.say(tr("Recording. Press Stop (or Space) when you are done."))
        self.tick.start()
        self._refresh()

    def _plan(self, channels: int) -> list[dict]:
        """What one take turns into: one track, or one for every input."""
        if self.input.value() == "several":
            plan, used = [], {t.name.lower() for t in self.project.tracks}
            for r in self.cfg["inputs"]:
                name, i = r["name"], 2
                while name.lower() in used:
                    name, i = f"{r['name']} {i}", i + 1
                used.add(name.lower())
                plan.append({"name": name, "role": r["role"], "channels": tuple(range(len(r["channels"])))})
            return plan
        role = self.role.value()
        first = not self.project.takes()
        base = tr("Guitar 1") if role == "guitar" and first else role_name(role)
        return [{"name": self.project.unique_name(base), "role": role, "channels": tuple(range(channels))}]

    def stop(self) -> None:
        state = self.engine.state
        if state == "idle":
            return
        self.tick.stop()
        start, problems = self.engine.rec_start, self.engine.problems
        take = self.engine.stop()
        if state == "record":
            lane, self.rec_lane = self.rec_lane, None
            self.track_col.removeWidget(lane)
            lane.hide(), lane.deleteLater()
            self.tl.cursor = start
            self.meter.rest()
        self.out_meter.rest()
        if state == "record":
            self._keep_take(take, start, problems)
            self._back_restart()
        self._refresh()

    def _tick(self) -> None:
        eng = self.engine
        if eng.ended:
            if eng.state == "record":
                note("the device stopped while recording")
                self.stop()
                QMessageBox.warning(self, tr("Recording stopped"), tr("The audio device stopped working. "
                                    "Everything played until then is saved."))
                return
            finished = eng.position >= self.project.end() - 0.5
            self.stop()
            self.tl.cursor = self.play_from
            if not finished:
                note("the device stopped while playing")
                self.say(tr("The audio device stopped working."), warn=True)
            self._refresh()
            return
        if eng.state == "record":
            self.tl.cursor = eng.rec_start + eng.recorded_seconds
            if self.tl.cursor > self.tl.total - 1:
                self._refresh_timeline(self.tl.total + 30.0)
            self.rec_lane.wave.set_peaks(eng.rec_peaks, 1024 / eng.sr)
            self.meter.feed(eng.read_meter())
            self.out_meter.feed(eng.read_out_peak())       # the other tracks are heard during a take too
        else:
            self.out_meter.feed(eng.read_out_peak())
            self.tl.cursor = min(eng.position, self.tl.total)
        self._turn_page()
        self._show_time()

    def _keep_take(self, take: np.ndarray, start: float, problems: int) -> None:
        p, sr = self.project, self.project.sample_rate
        first = not bool(p.takes())
        if len(take) < sr // 2:
            self._refresh_timeline()
            self.say(tr("That take was shorter than half a second, so it was not kept."))
            return
        new, col = [], 0
        for x in self.plan:
            n = len(x["channels"])
            data, col = take[:, col:col + n], col + n
            try:
                t = p.add_audio(data, x["name"], role=x["role"], offset=start)
                p.save()
            except Exception as e:        # full or read-only disk: do not lose the take
                p.tracks = [t for t in p.tracks if (p.path / t.file).exists() and t.name != x["name"]]
                self._rescue(data, x["name"], e)
                continue
            mixer.auto_level(p, only=t)
            new.append(t)
        self._refresh_timeline()
        for t in new:
            self._add_lane(t)
        self._save_now()
        if not new:
            return
        self._comment_take(take, new, problems)
        has_drums = any(t.kind == "drums" for t in p.tracks)
        if first and not has_drums:
            self.find_tempo(first=True)
        elif has_drums and drums.full_length(p) > p.track_end(next(t for t in p.tracks if t.kind == "drums")) + 0.01:
            self._render_drums()          # the new take is longer than the drums

    def _rescue(self, data, name: str, err: Exception) -> None:
        from .. import wavio
        while True:
            QMessageBox.warning(self, tr("Take not saved"), tr("\"{name}\" could not be saved in the jam's folder.\n\n{err}\n\nChoose another place "
                "to save it.", name=name, err=err))
            f, _ = QFileDialog.getSaveFileName(self, tr("Save the take"), str(Path.home() / f"{name}.wav"), "WAV (*.wav)")
            if not f:
                if QMessageBox.question(self, tr("Throw the take away?"), tr("Throw this take away?")) == \
                        QMessageBox.StandardButton.Yes:
                    return
                continue
            try:
                wavio.write_wav(f, data, self.project.sample_rate, 24)
                return
            except Exception as e:
                err = e

    def _comment_take(self, take: np.ndarray, new: list, problems: int) -> None:
        if len(new) > 1:
            self._comment_band(take, new, problems)
            return
        peak = float(np.abs(take).max())
        db = 20 * np.log10(peak + 1e-9)
        text = tr("{names}: {seconds:.1f} s recorded", names=', '.join((t.name for t in new)), seconds=len(take) / self.project.sample_rate)
        if db < -30:
            self.say(tr("{text}, but it is very quiet. Check the input in Options > Audio device.", text=text), warn=True)
        elif db > -0.1:
            self.say(tr("{text}, but it clips. Turn down the preset or the input and record again.", text=text), warn=True)
        elif problems:
            self.say(tr("{text}, but the computer could not keep up {problems} time(s); listen for clicks.", text=text, problems=problems), warn=True)
        elif take.shape[1] == 2 and float(np.abs(take[:, 0] - take[:, 1]).max()) <= 1e-3 * peak:
            self.say(tr("{text}. Left and right are identical, so Mono gives the same result.", text=text))
        else:
            self.say(tr("{text}, no clipping.", text=text))

    def _comment_band(self, take: np.ndarray, new: list, problems: int) -> None:
        """Which of the inputs were too loud, and which gave nothing."""
        peaks = [float(np.abs(self.project.load_audio(t)).max(initial=0.0)) for t in new]
        text = [tr("{n} tracks recorded, {seconds:.1f} s.", n=len(new), seconds=len(take) / self.project.sample_rate)]
        hot = ", ".join(t.name for t, v in zip(new, peaks) if v > 0.988)
        low = ", ".join(t.name for t, v in zip(new, peaks) if v < 0.03)
        if hot:
            text.append(tr("These clip, turn their inputs down: {names}.", names=hot))
        if low:
            text.append(tr("Very quiet or silent: {names}.", names=low))
        if problems:
            text.append(tr("The computer could not keep up {problems} time(s); listen for clicks.", problems=problems))
        self.say(" ".join(text), warn=bool(hot or low or problems))

    # ---- tracks --------------------------------------------------------------------
    def _mix_changed(self) -> None:
        self._load_voices()
        self.changed()

    def _rename_track(self, track, name: str) -> None:
        if name:
            others = {t.name.lower() for t in self.project.tracks if t is not track}
            i, base = 2, name
            while name.lower() in others:
                name, i = f"{base} {i}", i + 1
            track.name = name
            self.changed()

    # ---- several tracks at once ---------------------------------------------------
    def pick_track(self, track, how: str = "one") -> None:
        """how: one = only this one (again = none), add = Ctrl, range = Shift."""
        if self.engine.state == "record":
            return
        files, f = [x.track.file for x in self.lanes], track.file
        if how == "range":
            a, b = sorted((files.index(self.pick_from) if self.pick_from in files else 0, files.index(f)))
            self.picked = set(files[a:b + 1])
        else:
            self.picked = self.picked ^ {f} if how == "add" else set() if self.picked == {f} else {f}
            self.pick_from = f if f in self.picked else next((x for x in files if x in self.picked), "")
        self._select(None, None)
        self._show_picks()
        if len(self.picked) > 1:
            self.say(tr("{n} tracks selected. Level, mute, solo, moving and Delete now work on all of them. Esc: none.",
                        n=len(self.picked)))
        elif self.picked:
            self.say(tr("Ctrl + click adds another track, Shift + click everything in between."))

    def clear_picks(self) -> None:
        self.picked = set()
        self._select(None, None)
        self._show_picks()

    def _show_picks(self) -> None:
        self.picked &= {x.track.file for x in self.lanes}
        mine = [x for x in self.lanes if x.track.file in self.picked]
        moving = [x.wave for x in mine if x.track.kind != "drums" and x.wave.clips]
        self.tl.held = set(moving) if len(moving) > 1 else set()
        least = min(0.0, -min((w.everything()[0] for w in moving), default=0.0))
        for x in self.lanes:
            x.wave.least = least
            x.set_picked(x in mine, len(moving) > 1 and x.wave in moving)
        self._edit_buttons()

    def _peers(self, track) -> list[Lane]:
        """The other selected tracks, when this one is selected too."""
        return [x for x in self.lanes if x.track is not track and x.track.file in self.picked] \
            if track.file in self.picked else []

    def _together(self, track) -> list:
        """This recording and the ones that are cut and moved with it."""
        return [track] + [x.track for x in self._peers(track) if x.track.kind != "drums" and track.kind != "drums"]

    def _drag_peers(self, track, seconds: float) -> None:
        for x in self._peers(track):
            if x.track.kind != "drums":
                x.wave.ghost = seconds
                x.wave.update()

    def set_reference(self, track, on: bool) -> None:
        self.stop()
        self._flush()
        more = track.gain_db - mixer.reference_db(self.project, track)       # the player's own correction stays
        track.reference = on
        mixer.auto_level(self.project, only=track)
        track.gain_db = round(track.gain_db + more, 2)
        self.tl.chords = []
        if any(t.kind == "drums" for t in self.project.tracks):
            self._render_drums(show=False)          # they follow the recordings, not the reference
        self._save_now()
        self._show_project()
        self.say(tr("{name} is a reference now: you hear it, but it is not in the export.", name=track.name) if on else
                 tr("{name} is an ordinary track again.", name=track.name))

    def remove_track(self, track) -> None:
        self.remove_tracks([track])

    def remove_tracks(self, tracks: list) -> None:
        """One question and one undo step, however many there are."""
        if self.engine.state == "record" or not tracks:
            return
        if len(tracks) > 1:
            if QMessageBox.question(self, tr("Remove tracks"), tr("Remove these {n} tracks from this jam?\n\n{names}\n\nUndo brings "
                                    "them back.", n=len(tracks), names="\n".join(t.name for t in tracks))) != \
                    QMessageBox.StandardButton.Yes:
                return
        elif (track := tracks[0]).kind != "drums" and QMessageBox.question(
                self, tr("Remove track"), tr("Remove \"{name}\" from this jam?\n\nUndo brings it back. The recording itself is kept "
                "in the jam's \"removed\" folder.", name=track.name)) != QMessageBox.StandardButton.Yes:
            return
        self.stop()
        p = self.project
        self._flush()
        self.tl.chords = []
        for track in tracks:
            p.tracks.remove(track)
        try:
            for track in tracks:
                if track.kind == "drums":
                    (p.path / track.file).unlink(missing_ok=True)       # can be made again at any time
                    p.drum_parts, p.drum_bars = None, 0
                    p._cache.pop(track.file, None)
            p.sort_files()
        except OSError as e:                # the track is gone from the jam, only its file stayed
            self.say(tr("The jam could not be saved: {e}", e=e), warn=True)
        self.tl.cursor = min(self.tl.cursor, p.end())
        if any(t.kind == "drums" for t in p.tracks) and p.length():
            self._render_drums(show=False)
        self._save_now()
        self._show_project()

    # ---- parts of a track ------------------------------------------------------------
    def _lane(self, track) -> Lane:
        return next(x for x in self.lanes if x.track is track)

    def _select(self, track, part) -> None:
        self.sel = (track, *part) if part else None
        mine = self._together(track) if part else []
        for lane in self.lanes:
            lane.wave.sel = part if any(lane.track is t for t in mine) else None
            lane.wave.update()
        if part and self.b_loop.isChecked() and part[1] - part[0] >= 0.1:
            self._set_loop(self._loop_range())        # a new selection moves the loop
        self._edit_buttons()

    def _pick_part(self, track, t: float) -> None:
        if track.kind != "drums":
            self._select(track, edit.part_at(self.project, track, t))

    def _edit_buttons(self) -> None:
        free = self.engine.state != "record"
        for a in (self.a_del, self.a_copy, self.a_cut):
            a.setEnabled(free and self.sel is not None)
        self.a_del.setText(tr("Remove the selected tracks...") if self.picked and not self.sel else tr("Delete part"))
        self.a_del.setEnabled(free and (self.sel is not None or bool(self.picked)))
        if self.sel and self.sel[0].kind == "drums":           # they are made from the tempo, not recorded
            self.a_copy.setEnabled(False), self.a_cut.setEnabled(False)
        audio = [t for t in self.project.tracks if t.kind == "audio"]
        self.a_level.setEnabled(free and bool(audio))
        self.a_align.setEnabled(free and bool(audio) and len(self.project.tracks) > 1)
        self.a_zoom_sel.setEnabled(self.sel is not None)
        self.a_drums_on.setEnabled(free and self.sel is not None and bool(self.project.sections))
        self.a_section_part.setEnabled(self.a_drums_on.isEnabled())
        self.a_drums_off.setEnabled(self.a_drums_on.isEnabled() and any(t.kind == "drums" for t in self.project.tracks))
        self.a_split.setEnabled(free and any(t.kind == "audio" for t in self.project.tracks))
        self.a_paste.setEnabled(free and self._can_paste())
        self.a_mark.setEnabled(bool(self.project.tracks) or not free)

    def _can_paste(self) -> bool:
        return self.clipboard is not None and self.clipboard[0] is self.project \
            and any(t.kind == "audio" for t in self.project.tracks)

    def _edited(self, *tracks) -> None:
        """After a cut: same tracks, new sound."""
        p = self.project
        self.tl.chords = []
        had = self.tl.total
        self._load_voices()
        for t in tracks:
            self._lane(t).reload_audio()
        if any(t.kind == "drums" for t in p.tracks) and p.length() and abs(drums.full_length(p) - p.track_end(
                next(t for t in p.tracks if t.kind == "drums"))) > 0.01:
            self._render_drums()                 # the jam became longer or shorter
        elif had != (p.end() or 30.0):
            self._refresh_timeline()
        else:
            self._show_view()
        self.ruler.refresh()
        self._save_now()
        self._show_picks()
        self._refresh()

    def split_here(self) -> None:
        """Cut the selected track or tracks, or all of them, at the cursor."""
        if self.engine.state == "record":
            return
        at = self.tl.snap(self.tl.cursor, self.ruler.width(), 3)
        only = {t.file for t in self._together(self.sel[0])} if self.sel else self.picked
        done = [t for t in self.project.tracks if t.kind == "audio" and (not only or t.file in only)
                and edit.split(self.project, t, at)]
        self._select(None, None)
        if done:
            self._edited(*done)
            self.say(tr("Split. Double-click a part to select it, then drag, copy or delete it."))
        else:
            self.say(tr("There is nothing to split at the cursor."))

    def delete_part(self) -> None:
        if self.sel and self.sel[0].kind == "drums":
            self.drums_in_part(False)
        elif self.sel:
            t, a, b = self.sel
            tracks = self._together(t)
            for t in tracks:
                edit.delete(self.project, t, a, b)
            self._select(None, None)
            self._edited(*tracks)
            self.say(tr("Deleted. The recording itself is untouched; Undo brings the part back."))
        elif self.picked:
            self.remove_tracks([t for t in self.project.tracks if t.file in self.picked])

    def copy_part(self) -> None:
        if self.sel:
            t, a, b = self.sel
            self.clipboard = (self.project, edit.copy(self.project, t, a, b), b - a, t)
            self._edit_buttons()
            self.say(tr("Copied. Click where it should go and paste."))

    def cut_part(self) -> None:
        self.copy_part()
        self.delete_part()

    def paste_part(self, track=None, at: float | None = None) -> None:
        """Onto the given track, else the one the part came from."""
        if not self._can_paste():
            return
        p = self.project
        _, clips, length, source = self.clipboard
        t = track or next((x for x in p.tracks if x is source or x.file == source.file),
                          next(x for x in p.tracks if x.kind == "audio"))
        at = self.tl.snap(self.tl.cursor if at is None else at, self.ruler.width())
        try:
            for f in {c.file for c in clips}:    # the source track may have been removed since
                away = p.path / "removed" / Path(f).name
                if not (p.path / f).exists() and away.exists():
                    away.replace(p.path / f)
            edit.paste(p, t, clips, at, length)
        except OSError as e:
            self.say(tr("The part could not be pasted: {e}", e=e), warn=True)
            return
        self._edited(t)
        self._select(t, (at, at + length))

    def _guide(self, t: float | None) -> None:
        """A line over all tracks where the moved recording has caught on something."""
        if t != self.tl.guide:
            self.tl.guide = t
            self.ruler.update()
            for lane in self.lanes:
                lane.wave.update()

    def move_recording(self, track, a: float, b: float, to: float) -> None:
        """A whole recording, or one piece of it between cuts, dragged by its strip."""
        tracks = self._together(track)
        if len(tracks) > 1:
            for t in tracks:
                self._lane(t).wave.ghost = 0.0
                t.offset = round(t.offset + to - a, 6)
        elif track.clips is None:
            track.offset = round(to, 6)
        else:
            edit.move(self.project, track, a, b, to)
        self._select(None, None)
        self._edited(*tracks)
        if len(tracks) > 1:
            self.say(tr("{n} tracks moved together by {s:.2f} s.", n=len(tracks), s=abs(to - a)))
            return
        self.say(tr("{name} now starts at {time}. Hold Shift while dragging to move it freely.", name=track.name,
                    time=window_time(max(0.0, to))))

    def _move_part(self, to: float) -> None:
        t, a, b = self.sel
        tracks = self._together(t)
        for x in tracks:
            edit.move(self.project, x, a, b, to)
        self._edited(*tracks)
        self._select(t, (to, to + b - a))

    def drums_in_part(self, on: bool) -> None:
        """Drums only added or only taken away in the selected range, on whole bars."""
        p = self.project
        if not self.sel or not p.sections or self.engine.state == "record":
            return
        _, a, b = self.sel
        track = next((t for t in p.tracks if t.kind == "drums"), None)
        if track is None:
            if not on:
                return
            p.drum_parts, p.drum_bars = [], 0
        drums.set_part(p, a, b, on)
        self._select(None, None)
        if p.drum_parts == []:                   # nothing left of them
            self.remove_track(track)
        else:
            self._render_drums()
        self.say(tr("Drums added in that part, on whole bars.") if on else tr("No drums in that part now."))

    def _part_menu(self, track, at: float, pos) -> None:
        if self.engine.state == "record":
            return
        if track.kind == "drums":
            m = QMenu(self)
            m.addActions([self.a_drums_on, self.a_drums_off, self.a_section_part])
            m.exec(pos)
            return
        if not (self.sel and self.sel[0] is track and self.sel[1] <= at <= self.sel[2]):
            self._pick_part(track, at)
        m = QMenu(self)
        m.addAction(tr("Split here"), lambda: self._split_at(track, at))
        if self.sel:
            m.addAction(tr("Delete part"), self.delete_part)
            m.addAction(tr("Copy part"), self.copy_part)
            m.addAction(tr("Cut part"), self.cut_part)
            m.addSeparator()
            m.addActions([self.a_drums_on, self.a_drums_off, self.a_section_part])
            m.addSeparator()
        a = m.addAction(tr("Paste here"), lambda: self.paste_part(track, at))
        a.setEnabled(self._can_paste())
        m.exec(pos)

    def _split_at(self, track, at: float) -> None:
        self._seek_click(at)
        self._select(track, (at, at))
        self.split_here()

    # ---- level and time of the tracks -----------------------------------------------------
    def level_all(self) -> None:
        """Measure how loud every track really sounds, make them even, and turn the whole mix down
        if it would clip. One undo step."""
        self._flush()
        p, old = self.project, {t.file: t.gain_db for t in self.project.tracks}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            mixer.auto_level(p)
            lower = mixer.make_room(p)
            clipped = [(t, compare.clip_events(p.load_audio(t), p.sample_rate, t.offset))
                       for t in p.tracks if t.kind == "audio"]
        finally:
            QApplication.restoreOverrideCursor()
        for lane in self.lanes:
            lane.show_level()
        self._show_master()
        self.out_meter.reset(2)
        self._mix_changed()
        self._save_now()
        text = []
        for t in p.tracks:
            d = t.gain_db - old[t.file]
            if abs(d) >= 0.5:
                text.append(tr("{name}: {much} louder", name=t.name, much=self._much(d)) if d > 0 else
                            tr("{name}: {much} quieter", name=t.name, much=self._much(d)))
        text = [", ".join(text) + "."] if text else [tr("The tracks already sound equally loud.")]
        if lower:
            text.append(tr("The whole mix is {much} quieter, so that it does not clip.", much=self._much(lower)))
        bad = [(t, times) for t, times in clipped if times]
        for t, times in bad:
            text.append(tr("{name} clipped while it was recorded ({times}). Levels cannot repair that: turn the input down and "
                           "record it again.", name=t.name, times=compare._times(times, 3)))
        self.say(" ".join(text), warn=bool(bad))

    def _much(self, db: float) -> str:
        """A change of level in the unit the levels are shown in."""
        if self.cfg["level_unit"] == "dB":
            return f"{abs(db):.1f} dB"
        return f"{abs(round(100 * (2 ** (db / 10) - 1)))} %"

    def align(self) -> None:
        self.stop()
        self._flush()
        d = AlignDialog(self, self.project, self.engine, self.cfg, self.sel)
        ok = d.exec()
        self._load_voices()
        if ok and d.shift():
            self.shift_track(d.moving(), d.shift(), d.part())

    def shift_track(self, track, seconds: float, part: tuple[float, float] | None = None) -> None:
        """Move a whole recording, or only the selected part of it, by a few milliseconds."""
        if part:
            to = max(0.0, part[0] + seconds)
            edit.move(self.project, track, *part, to)
        else:
            track.offset = round(track.offset + seconds, 6)
        self._select(None, None)
        self._edited(track)
        ms = abs(seconds) * 1000
        self.say(tr("{name} moved {ms:.1f} ms earlier.", name=track.name, ms=ms) if seconds < 0 else
                 tr("{name} moved {ms:.1f} ms later.", name=track.name, ms=ms))

    # ---- bookmarks ------------------------------------------------------------------
    def bookmark(self) -> None:
        """One key while listening, playing or recording; the name can wait."""
        p = self.project
        if not p.tracks and self.engine.state != "record":
            return
        at = round(self.tl.cursor, 3)
        if any(abs(m.time - at) < 0.05 for m in p.markers):
            return
        names, n = {m.text for m in p.markers}, 1
        while tr("Mark {n}", n=n) in names:
            n += 1
        p.markers.append(Marker(time=at, text=tr("Mark {n}", n=n)))
        self.tl.marks = sorted((m.time, m.text) for m in p.markers)
        self.ruler.refresh()
        for w in [x.wave for x in self.lanes] + ([self.rec_lane.wave] if self.rec_lane else []):
            w.update()
        self.changed()
        self.say(tr("Bookmark at {time}. Right-click its flag to rename or remove it.", time=window_time(at)))

    def _mark_menu(self, i: int, pos) -> None:
        if self.engine.state == "record":
            return
        mark = sorted(self.project.markers, key=lambda m: (m.time, m.text))[i]
        m = QMenu(self)
        m.addAction(tr("Rename..."), lambda: self.rename_mark(mark))
        m.addAction(tr("Remove bookmark"), lambda: self.remove_mark(mark))
        m.exec(pos)

    def rename_mark(self, mark: Marker) -> None:
        name, ok = QInputDialog.getText(self, tr("Rename bookmark"), tr("Name:"), text=mark.text)
        if ok and name.strip():
            mark.text = name.strip()
            self._refresh_timeline()
            self.changed()

    def remove_mark(self, mark: Marker) -> None:
        self.project.markers.remove(mark)
        self._refresh_timeline()
        self.changed()

    # ---- tags and status ---------------------------------------------------------------
    @staticmethod
    def _status_names() -> dict[str, str]:
        return {"": tr("No status"), "idea": tr("Idea"), "progress": tr("In progress"), "done": tr("Finished")}

    def _tags_text(self, status: str, tags: list[str]) -> str:
        return " \u00b7 ".join(([self._status_names().get(status, status)] if status else [])
                               + ([", ".join(tags)] if tags else []))

    def _show_tags(self) -> None:
        text = self._tags_text(self.project.status, self.project.tags)
        self.b_tags.setText(self.b_tags.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 260))
        self.b_tags.setVisible(bool(text))

    def edit_tags(self) -> None:
        d = QDialog(self)
        d.setWindowTitle(tr("Tags and status"))
        d.setMinimumWidth(420)
        status = QComboBox()
        for key, name in self._status_names().items():
            status.addItem(name, key)
        status.setCurrentIndex(max(0, status.findData(self.project.status)))
        tags = QLineEdit(", ".join(self.project.tags))
        tags.setPlaceholderText(tr("riff, E minor, slow..."))
        form = QFormLayout()
        form.setVerticalSpacing(12), form.setHorizontalSpacing(16)
        form.addRow(tr("Status"), status), form.addRow(tr("Tags"), tags)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.accepted.connect(d.accept), b.rejected.connect(d.reject)
        box = QVBoxLayout(d)
        box.setContentsMargins(20, 20, 20, 16), box.setSpacing(14)
        box.addLayout(form), box.addWidget(b)
        if d.exec():
            self.set_tags(status.currentData(), tags.text())

    def set_tags(self, status: str, tags: str) -> None:
        self.project.status = status
        self.project.tags = list(dict.fromkeys(t.strip() for t in tags.split(",") if t.strip()))
        try:
            self._ensure_on_disk()
        except OSError as e:
            self.say(tr("The jam could not be saved: {e}", e=e), warn=True)
        self._save_now()
        self._show_tags()
        self._refresh()

    def import_file(self, reference: bool = False) -> None:
        f, _ = QFileDialog.getOpenFileName(self, tr("Add a reference track") if reference else tr("Add an audio file"), str(Path.home()),
                                           tr("Audio (*.wav *.flac *.ogg *.mp3 *.aiff *.aif);;All files (*)"))
        if f:
            self.add_file(f, reference)

    def add_file(self, f: str, reference: bool = False) -> None:
        from math import gcd
        from scipy.signal import resample_poly
        from .. import wavio
        self.stop()
        p = self.project
        try:
            data, sr = wavio.read_wav(f)
            if not len(data):
                raise ValueError(tr("The file is empty."))
            data = data[:, :2]
            if sr != p.sample_rate:
                g = gcd(sr, p.sample_rate)
                data = resample_poly(data, p.sample_rate // g, sr // g, axis=0).astype(np.float32)
            first = not bool(p.takes())
            self._ensure_on_disk()
            t = p.add_audio(data, Path(f).stem, role="other" if reference else self.role.value(), offset=0.0)
            t.reference = reference
        except Exception as e:
            QMessageBox.warning(self, tr("Add an audio file"), tr("This file could not be added.\n\n{e}", e=e))
            return
        mixer.auto_level(p, only=t)
        self._refresh_timeline()
        self._add_lane(t)
        self._save_now()
        self.tl.chords = []
        self.say(tr("{name} is a reference now: you hear it, but it is not in the export.", name=t.name) if reference else
                 tr("Added {name}.", name=t.name))
        if reference:
            pass
        elif first and not any(x.kind == "drums" for x in p.tracks):
            self.find_tempo(first=True)
        elif any(x.kind == "drums" for x in p.tracks):
            self._render_drums()
        self._refresh()

    # ---- tempo, sections, drums -----------------------------------------------------
    def current_section(self) -> Section | None:
        secs = self.project.sorted_sections()
        # half a hundredth: the cursor put "at" a section start belongs to that section
        return next((s for s in reversed(secs) if s.start <= self.tl.cursor + 0.005), secs[0] if secs else None)

    def _tempo_changed(self) -> None:
        self._refresh_timeline()
        self._refresh()
        self.changed()
        if any(t.kind == "drums" for t in self.project.tracks):
            self.drum_timer.start()

    def _edit_section(self, **kw) -> None:
        s = self.current_section()
        if s is None:
            s = Section(name=tr("Section 1"))
            self.project.sections.append(s)
        for k, v in kw.items():
            setattr(s, k, v)
        self._tempo_changed()

    def _scale_tempo(self, k: float) -> None:
        s = self.current_section()
        if s and 30 <= s.bpm * k <= 300:
            self._edit_section(bpm=round(s.bpm * k, 1))

    def _shift_beat(self, n: int) -> None:
        s = self.current_section()
        if s:
            beat = 4.0 / s.sig()[1] * 60.0 / s.bpm
            self._edit_section(downbeat=round(s.downbeat + n * beat, 4))

    def _section_picked(self, i: int) -> None:
        self._seek(self.project.sorted_sections()[i].start)
        self._refresh()

    def _section_name(self) -> str:
        names = {s.name for s in self.project.sections}
        n = len(names) + 1
        while tr("Section {n}", n=n) in names:
            n += 1
        return tr("Section {n}", n=n)

    def section_from_part(self) -> None:
        """The selected range becomes a section of its own; after it everything goes on as before."""
        p, end = self.project, drums.full_length(self.project)
        a, b = drums.whole_bars(p, *self.sel[1:], end)
        name, ok = QInputDialog.getText(self, tr("New section"), tr("Name (Verse, Chorus...):"), text=self._section_name())
        if not ok:
            return
        secs = p.sorted_sections()
        first = next((s for s in reversed(secs) if s.start <= a + 0.01), secs[0])
        last = next((s for s in reversed(secs) if s.start < b - 0.01), secs[0])
        a = 0.0 if a < 0.5 else round(a, 4)
        new = Section(name=name.strip() or self._section_name(), start=a, bpm=first.bpm, time_sig=first.time_sig,
                      downbeat=a if a else first.downbeat)
        p.sections = [s for s in secs if not a - 0.01 <= s.start < b - 0.01] + [new]
        if b < end - 0.5 and not any(abs(s.start - b) < 0.5 for s in p.sections):
            p.sections.append(Section(name=self._section_name(), start=round(b, 4), bpm=last.bpm, time_sig=last.time_sig,
                                      downbeat=round(b, 4)))
        self._select(None, None)
        self._seek(a)
        self._tempo_changed()
        self.say(tr("{name} goes from {a} to {b}. Set its tempo and meter above.", name=new.name, a=window_time(a),
                    b=window_time(b)))

    def add_section(self) -> None:
        if self.sel:
            self.section_from_part()
            return
        cur = self.current_section()
        at, where = self._on_the_beat(cur, self.tl.cursor)
        if at < 0.5 or at > self.project.length() - 0.5 or any(abs(s.start - at) < 0.5
                                                                 for s in self.project.sections):
            self.say(tr("Click in the recording where the new section should start, then press + again."))
            return
        name, ok = QInputDialog.getText(self, tr("New section"), tr("Name (Verse, Chorus...):"), text=self._section_name())
        if ok:
            self.project.sections.append(Section(name=name.strip() or self._section_name(), start=at, bpm=cur.bpm,
                                                 time_sig=cur.time_sig, downbeat=at))
            self._seek(at)
            self._tempo_changed()
            self.say(tr("The new section starts at {time}{where}.", time=window_time(at), where=where))

    def _on_the_beat(self, s: Section, t: float) -> tuple[float, str]:
        """A click close to a beat means that beat; the reach grows when a pixel covers more time."""
        beat, bar_line = drums.nearest_beat(s, t)
        px = self.tl.span / max(1, self.ruler.width())
        if beat > 0 and abs(beat - t) <= max(drums.close_enough(s), 5 * px):
            return round(beat, 4), tr(", on the bar line") if bar_line else tr(", on the beat")
        return round(t, 3), ""

    def rename_section(self) -> None:
        s = self.current_section()
        name, ok = QInputDialog.getText(self, tr("Rename section"), tr("Name:"), text=s.name)
        if ok and name.strip():
            s.name = name.strip()
            self._tempo_changed()

    def move_section(self) -> None:
        s = self.current_section()
        s.start, _ = self._on_the_beat(s, self.tl.cursor)
        self._seek(s.start)
        self._tempo_changed()

    def remove_section(self) -> None:
        self.project.sections.remove(self.current_section())
        self._tempo_changed()

    def find_tempo(self, first: bool = False) -> None:
        """Estimate tempo, meter and first beat; the result is a suggestion to correct by ear."""
        p, s = self.project, self.current_section()
        band = [t for t in p.takes() if t.role in ("guitar", "acoustic")]         # a guitar says more about the tempo than a voice
        track = next(iter(band or p.takes() or [t for t in p.tracks if t.reference]), None)
        if track is None or self.busy:
            return
        lo, hi = 0.0, p.end() if track.reference else p.duration()
        if s:
            secs = p.sorted_sections()
            i = secs.index(s)
            lo, hi = s.start, secs[i + 1].start if i + 1 < len(secs) else hi
        a = max(0.0, lo - track.offset)
        data = p.load_audio(track)[int(a * p.sample_rate): max(0, int((hi - track.offset) * p.sample_rate))]
        beats = known = None
        if first and s:                     # tempo typed or tapped before playing: only find beat 1
            known = s.bpm
        if not first or s:                  # the meter chosen by the player is respected
            n, d = self.sig.currentText().split("/")
            beats = int(n) if d == "4" else None
        self.busy = tr("Finding the tempo...")
        before = self.status.text()
        if not first:
            self.say(self.busy)
        self._refresh()

        def done(res, err):
            if self.project is not p:
                return
            self.busy = ""
            self.merge_next = first and err is None     # the first take and its tempo are one undo step
            if err is not None:
                text = tr("No tempo found: {err}", err=err) if isinstance(err, ValueError) else tr("No tempo found ({err}).", err=err)
                self.say(tr("{before}  {text} You can type the tempo.", before=before, text=text) if first else text, warn=not first)
                self._refresh()
                return
            base = track.offset + a
            target = s
            if target is None or target not in p.sections:
                if p.sections:              # set by hand in the meantime; that wins
                    self._refresh()
                    return
                target = Section(name=tr("Section 1"))
                p.sections.append(target)
            target.bpm, target.downbeat = res.bpm, round(res.downbeat + base, 4)
            if (first and not known) or beats is not None:
                target.time_sig = res.time_sig
            others = tr(" or ").join(f"{b:g}" for b in res.alt_bpm)
            text = tr("Tempo: about {bpm:g} BPM, {meter}.", bpm=res.bpm, meter=target.time_sig)
            if known:
                text = tr("Beat 1 found for {bpm:g} BPM, {meter}.", bpm=res.bpm, meter=target.time_sig)
            elif res.confidence == "low":
                text += tr(" Not sure about it; it could also be {others}.", others=others) if others else tr(" Not sure about it.")
            text += tr(" Next: Add drums.") if not any(t.kind == "drums" for t in p.tracks) else ""
            self.say(f"{before}  {text}" if first else text)
            self._tempo_changed()
        in_background(self, lambda: analysis.analyze(data, p.sample_rate, beats, known), done)

    def tap(self) -> None:
        """Beats tapped by hand; the tempo is used when the tapping stops."""
        if self.engine.state == "record":
            return
        now = time.monotonic()
        if self.taps and now - self.taps[-1] > 2.1:          # slower than 30 BPM: a new start
            self.taps = []
        self.taps = (self.taps + [now])[-9:]
        self.tap_timer.start(900)
        if len(self.taps) < 3:
            self.say(tr("Keep tapping..."))
            return
        self.tap_timer.start(max(900, int(2000 * (now - self.taps[-2]))))
        self.bpm.blockSignals(True)
        self.bpm.setValue(self._tapped_bpm())
        self.bpm.blockSignals(False)

    def _tapped_bpm(self) -> float:
        gaps = [b - a for a, b in zip(self.taps, self.taps[1:])]
        mid = statistics.median(gaps)
        good = [g for g in gaps if abs(g - mid) < 0.25 * mid]          # leave out a missed tap
        return max(30.0, min(300.0, round(60.0 * len(good) / sum(good), 1)))

    def _use_taps(self) -> None:
        taps, bpm = len(self.taps), self._tapped_bpm() if len(self.taps) >= 3 else None
        self.taps = []
        if bpm is None:
            self.say(tr("Tap at least three times in time with the music."))
            self._refresh()
        else:
            self.say(tr("Tempo from {taps} taps: {bpm:g} BPM.", taps=taps, bpm=bpm))
            self._edit_section(bpm=bpm)

    def _set_bars(self, n: int) -> None:
        if any(t.kind == "drums" for t in self.project.tracks):
            self.project.drum_bars = n
            self._tempo_changed()
        else:
            self.bars_typed = True

    def _room_changed(self) -> None:
        self.changed()
        self.drum_timer.start()

    def add_drums(self) -> None:
        p = self.project
        audio = bool(p.takes())
        if audio:                           # new drums follow the recordings, whatever was asked for before
            p.drum_bars = 0
        if audio and self.sel and p.sections:
            self.drums_in_part(True)
            return
        if not audio:                       # drums first, then play along
            p.drum_bars = self.bars.value()
            if not p.sections:
                p.sections.append(Section(name=tr("Section 1"), bpm=self.bpm.value(), time_sig=self.sig.currentText()))
            try:
                self._ensure_on_disk()
            except OSError as e:
                self.say(tr("The jam could not be saved: {e}", e=e), warn=True)
                return
        self._render_drums()
        self.say(tr("Drums added. If the kick lands on the wrong beat, use the Beat 1 arrows.") if audio else
                 tr("Drums added. Press Record and play along."))

    def _render_drums(self, show: bool = True) -> None:
        self.drum_timer.stop()
        p = self.project
        if not p.sections or not p.length():
            return
        t = next((x for x in p.tracks if x.kind == "drums"), None)
        try:
            data = drums.render_drums(p)
            if t is None:
                t = p.add_audio(data, tr("Drums"), role="drums", kind="drums")
                mixer.auto_level(p, only=t)
                self._refresh_timeline()
                self._add_lane(t)
            else:
                p.replace_audio(t, data)
                if not show:                    # the caller draws everything anew
                    return
                self._refresh_timeline()
                next(x for x in self.lanes if x.track is t).reload_audio()
        except Exception as e:
            self.say(tr("The drums could not be made: {e}", e=e), warn=True)
            return
        self._save_now()
        self._refresh()

    # ---- analysis, export --------------------------------------------------------------
    def analyse(self, mode: str) -> None:
        self.stop()
        if self.drum_timer.isActive():
            self._render_drums()
        AnalysisDialog(self, self.project, mode, self.cfg["level_unit"]).exec()

    def show_harmony(self) -> None:
        self.stop()
        self._flush()
        d = HarmonyDialog(self, self.project)
        d.exec()
        if d.chords is not None:
            self.tl.chords = d.chords
            self.ruler.refresh()

    def show_tab(self) -> None:
        self.stop()
        self._flush()
        one = self.sel[0].file if self.sel else next(iter(self.picked)) if len(self.picked) == 1 else ""
        TabDialog(self, self.project, one, self.sel[1:] if self.sel else None).exec()

    def export(self) -> None:
        self.project.sort_files()
        old = self.project.removed_files()
        d = ExportDialog(self, self.cfg["export_mix"], self.cfg["export_stems"], self.cfg["export_daw"], self.cfg["export_removed"], old)
        if d.exec():
            self._set_cfg(export_mix=d.mix(), export_stems=d.stems(), export_daw=d.projects(),
                          export_removed=d.removed() if old else self.cfg["export_removed"])
            self.write_export(d.mix(), d.stems(), d.projects(), d.removed())

    def write_export(self, mix=("wav",), stems: str = "wav", projects=(), removed: bool = False) -> None:
        self.stop()
        if self.drum_timer.isActive():
            self._render_drums()
        self._save_now()
        p = self.project
        p.sort_files()
        out = free_path(p.path / "export" / f"{datetime.now():%Y-%m-%d %H-%M}")

        def done(files, err):
            if self.project is p:
                self.busy = ""
                self._refresh()
            if err is not None:
                QMessageBox.warning(self, tr("Export"), tr("The export failed.\n\n{err}", err=err))
                return
            self.say(tr("Exported to {out}", out=out))
            what = ([tr("the mix")] if mix else []) + ([tr("every track separately")] if stems else [])
            what += [tr("a project for {name}", name={"reaper": "REAPER", "ardour": "Ardour"}[x]) for x in projects]
            box = QMessageBox(QMessageBox.Icon.Information, tr("Export"), tr("Exported:") + " " + ", ".join(what)
                              + (tr(", drums as MIDI") if any(f.name == "drums.mid" for f in files) else "")
                              + (tr(", deleted recordings") if any(f.parent.name == "removed" for f in files) else "")
                              + tr(" and notes."), parent=self)
            box.setInformativeText(str(out))
            show = box.addButton(tr("Open folder"), QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Close)
            box.exec()
            if box.clickedButton() is show:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(out)))
        self.busy = tr("Exporting...")
        self.say(self.busy)
        self._refresh()
        in_background(self, lambda: bundle.write_all(p, out, mix, stems, projects, removed), done)

    def show_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project.path)))

    # ---- options, notes, help -------------------------------------------------------------
    def audio_device(self) -> None:
        self.stop()
        self.engine.stop_back()
        if AudioDialog(self, self.engine, self.cfg).exec():
            self._set_cfg()
            self._show_inputs()
        self._back_restart()

    def ai_dialog(self) -> None:
        LinkDialog(self, self.link, self.cfg).exec()
        self._set_cfg()

    # ---- voice commands -------------------------------------------------------------------
    def voice_dialog(self) -> None:
        if self.engine.state == "record":
            return
        self.stop()
        VoiceDialog(self, self.voice, self.cfg).exec()
        self._set_cfg()
        self._show_voice()

    def _show_voice(self, text: str = "") -> None:
        self.b_voice.setVisible(self.voice.on)
        self.b_voice.setText(text)
        self.menuBar().adjustSize()

    def obey(self, phrase: str) -> None:
        """The same as pressing the button; it never answers a question in a dialog."""
        if busy_with_dialog():
            return
        self._show_voice(phrase)
        state = self.engine.state
        what = COMMANDS[phrase]
        if what == "stop":
            self.stop()
        elif what == "play" and state != "play":
            self.toggle_play()
        elif what == "record" and state != "record":
            self.toggle_record()
        elif what == "save" and self.engine.back_on:
            self.save_back()
        elif what == "start":
            self.to_start()
        elif what == "loop" and self.b_loop.isEnabled():
            self.b_loop.click()
        elif what in ("undo", "bookmark"):
            getattr(self, what)()

    def timing(self) -> None:
        v, ok = QInputDialog.getDouble(
            self, tr("Timing of new takes"), tr("If a new take sounds late against the older tracks, raise this number;\n"
            "if it sounds early, lower it. It is used for the next takes.\n\nMove new takes earlier by (ms):"),
            self.cfg["latency_adjust_ms"], -500, 500, 1)
        if ok:
            self._set_cfg(latency_adjust_ms=v)

    def set_unit(self, unit: str) -> None:
        self._set_cfg(level_unit=unit)
        for lane in self.lanes:
            lane.level_field.set_unit(unit)
        self.master_field.set_unit(unit), self.volume_field.set_unit(unit)

    def set_language(self, code: str) -> None:
        """All texts are made anew, so the window is too; the jam stays."""
        if code == self.cfg["language"] or not self._leave_jam():
            return
        self._set_cfg(language=code)
        set_language(code)
        self.reopen(self)

    def keep_history(self, old) -> None:
        """The same jam in a new window (another look or language): undo goes on working."""
        if self.past and old.past and self.past[-1] == old.past[-1]:
            self.past, self.future = old.past, old.future
            self._refresh()

    def set_theme(self, name: str) -> None:
        if name == self.cfg["theme"]:
            return
        if not self._leave_jam():
            for a, on in zip((a for a in self.look_menu.actions() if not a.isSeparator()), self._look_marks()):
                a.setChecked(on)                           # nothing changed, so the marks go back
            return
        self._set_cfg(theme=name)
        self._new_look()

    def _look_marks(self) -> list[bool]:
        style, light = theme.split(self.cfg["theme"])
        return [style == x for x in ("retro", "modern")] + [light == x for x in ("light", "dark", "system")]

    def _new_look(self) -> None:
        theme.use(self.cfg["theme"])
        theme.dress(QApplication.instance())
        self.reopen(self)

    def _scheme_changed(self, _=None) -> None:
        QTimer.singleShot(0, self, self.system_look)

    def system_look(self) -> None:
        """The desktop went from light to dark or back. Never in the middle of playing or a question."""
        if theme.split(self.cfg["theme"])[1] != "system" or not self.isVisible():
            return
        if self.engine.state != "idle" or self.busy or QApplication.activeModalWidget() or QApplication.activePopupWidget():
            QTimer.singleShot(3000, self, self.system_look)
            return
        if theme.name != theme.resolve(self.cfg["theme"]) and self._leave_jam():
            self._new_look()

    def choose_jams_dir(self) -> None:
        now = jams_dir(self.cfg)
        d = QFileDialog.getExistingDirectory(self, tr("Folder for new jams"), str(now if now.exists() else Path.home()))
        if d:
            self._set_cfg(jams_dir=d)
            if not self.on_disk:
                self.project.path = free_path(Path(d) / folder_name(self.project.name))
            self.say(tr("New jams go to {d}", d=d))

    def edit_notes(self) -> None:
        d = QDialog(self)
        d.setWindowTitle(tr("Notes"))
        d.resize(520, 340)
        text = QPlainTextEdit(self.project.notes)
        text.setPlaceholderText(tr("Tuning, preset, ideas..."))
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.accepted.connect(d.accept), b.rejected.connect(d.reject)
        box = QVBoxLayout(d)
        box.addWidget(text), box.addWidget(b)
        if d.exec():
            self.project.notes = text.toPlainText().strip()
            try:
                self._ensure_on_disk()
            except OSError as e:
                self.say(tr("The jam could not be saved: {e}", e=e), warn=True)
            self._save_now()
            self._refresh()

    def guide(self) -> None:
        d = QDialog(self)
        d.setWindowTitle(tr("Quick guide"))
        text = QLabel(tr("<b>1.</b> Options &gt; Audio device: choose your sound card and play; the level should move.<br><br>"
            "<b>2.</b> Record, play your idea freely, Stop. The program suggests the tempo.<br><br>"
            "<b>3.</b> Add drums. Wrong tempo? Type it, or try \u00f72 and \u00d72. Kick on the wrong beat? Use the Beat 1 "
            "arrows. The drums follow every change.<br><br>"
            "<b>4.</b> Record again for the second guitar, the bass or another instrument or vocal; you hear what is already "
            "there. Click in the recording to start from that point.<br><br>"
            "<b>5.</b> Set level and pan with the sliders or knobs, or type an exact value. Ctrl + click or Shift + click on "
            "track names selects several tracks, and one change then works on all of them. A click on a track's picture "
            "changes the instrument.<br><br>"
            "<b>6.</b> Drag a recording by the strip at its top to move it; it catches on the start of the others. Drag over "
            "the waveform to select a part, then drag, copy or delete it. Undo brings everything back. Press <b>B</b> to "
            "bookmark a good moment; notes for the whole jam are in the Jam menu.<br><br>"
            "<b>7.</b> With a part selected you can loop it (<b>L</b>), have drums only there or leave them out, or give it "
            "its own tempo (the + beside Section).<br><br>"
            "<b>8.</b> Do your best ideas come when nobody records? The last 60 seconds are always kept, even without Record:"
            " click \"To track\" (<b>K</b>) and they become a track. The button \"Keep\" turns this on and off.<br><br>"
            "<b>9.</b> The Analysis menu compares two tracks, checks the bass and treble, and writes the key, the chords and "
            "a simple tab. Explain copies a ready question for any AI chat.<br><br>"
            "<b>10.</b> Export gives you the mix, every track (WAV, FLAC or MP3) and also the drums as MIDI, all in one "
            "folder. The Jam menu exports the same in one ZIP file, for sending.<br><br>"
            "Everything is saved as you go.<br><br>"
            "Keys: <b>Space</b> play / stop, <b>Ctrl+R</b> record / stop, <b>Home</b> back to the start, <b>S</b> split, "
            "<b>B</b> bookmark, <b>L</b> loop, <b>Ctrl+Z</b> undo, <b>Ctrl</b> + mouse wheel zoom."))
        text.setWordWrap(True), text.setTextFormat(Qt.TextFormat.RichText)
        text.setFixedWidth(900)                    # wide rather than tall, for small screens
        text.setMinimumHeight(text.heightForWidth(900))
        ok = QPushButton(tr("Close"))
        ok.clicked.connect(d.accept)
        col = QVBoxLayout(d)
        col.setContentsMargins(24, 20, 24, 16), col.setSpacing(14)
        col.addWidget(text), col.addWidget(ok, 0, Qt.AlignmentFlag.AlignRight)
        col.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        d.exec()

    def help(self) -> None:
        if self.help_window is None:
            self.help_window = HelpDialog(self)
            self.help_window.destroyed.connect(lambda: setattr(self, "help_window", None))
        self.help_window.show(), self.help_window.raise_(), self.help_window.activateWindow()

    def about(self) -> None:
        AboutDialog(self).exec()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.cfg["always_back"] and not self.engine.back_on:
            # macOS asks about the microphone here and the program waits for the answer: first let the window be drawn
            QTimer.singleShot(1000 if sys.platform == "darwin" else 0, self, lambda: self._back_restart(quiet=True))
        if self.cfg["ai"] and not self.link.on:
            QTimer.singleShot(0, self, self._start_link)
        if self.cfg["voice"] and not self.voice.on:
            QTimer.singleShot(0, self, self._start_voice)

    def _start_link(self) -> None:
        try:
            self.link.start()
        except OSError as e:
            self.say(str(e), warn=True)

    def _start_voice(self) -> None:
        try:
            if ready():
                self.voice.start()
        except Exception as e:
            self.say(str(e), warn=True)
        self._show_voice()

    def closeEvent(self, e) -> None:
        if not self._leave_jam():
            if QMessageBox.question(self, tr("Close"), tr("The jam could not be saved. Close anyway?")) != \
                    QMessageBox.StandardButton.Yes:
                e.ignore()
                return
        self._set_cfg()
        self.back_timer.stop()
        self.engine.stop_back()
        self.voice.stop()
        self.link.stop()
        if self.voice._before_refresh in before_refresh:
            before_refresh.remove(self.voice._before_refresh)
        e.accept()
