# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Audio device, analysis (compare, sound check) and the alignment of two recordings."""
from __future__ import annotations

import shutil
import tempfile
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFontDatabase, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .. import align, compare, facts, mixer, tone
from ..i18n import tr
from . import engine, theme
from .background import in_background
from ..project import ROLES
from .widgets import Meter, db_to_percent, role_name


def explain_button(note: QLabel, text) -> QPushButton:
    """Copies a ready question; the program itself sends nothing anywhere."""
    b = QPushButton(theme.icon("explain"), " " + tr("Explain"))
    b.setAutoDefault(False)
    b.setToolTip(tr("Copies a ready question with the measured numbers. Paste it into any AI chat.\n"
                    "Only text is copied, never the recording."))

    def copy():
        QApplication.clipboard().setText(text())
        note.setText(tr("The question is copied. Open any AI chat and paste it (Ctrl+V)."))
    b.clicked.connect(copy)
    return b


# ---- audio device ----------------------------------------------------------
class _InputRow(QWidget):
    """One input of a band: which channel, what it is, what the track is called."""
    changed = Signal()
    gone = Signal()

    def __init__(self, r: dict, count: int):
        super().__init__()
        self.want = tuple(r["channels"])
        self.channel, self.role, self.name = QComboBox(), QComboBox(), QLineEdit(r["name"])
        for role in ROLES:
            self.role.addItem(theme.icon(role, theme.ROLE[role]), role_name(role), role)
        self.role.setCurrentIndex(max(0, self.role.findData(r["role"])))
        self.name.setPlaceholderText(tr("Name of the track"))
        rm = QToolButton()
        rm.setObjectName("small"), rm.setIcon(theme.icon("minus")), rm.setToolTip(tr("Remove this input"))
        rm.clicked.connect(lambda: self.gone.emit())
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 6, 0), row.setSpacing(8)
        row.addWidget(self.channel), row.addWidget(self.role), row.addWidget(self.name, 1), row.addWidget(rm)
        self.fill(count)
        self.channel.currentIndexChanged.connect(lambda _: self.changed.emit())

    def fill(self, count: int) -> None:
        now = self.channel.currentData() or self.want
        self.channel.blockSignals(True)
        self.channel.clear()
        for c in range(1, count + 1):
            self.channel.addItem(str(c), (c,))
        for c in range(1, count):
            self.channel.addItem(tr("{c} + {next} (stereo)", c=c, next=c + 1), (c, c + 1))
        i = next((i for i in range(self.channel.count()) if tuple(self.channel.itemData(i)) == tuple(now)), 0)
        self.channel.setCurrentIndex(i)
        self.channel.blockSignals(False)

    def value(self) -> dict:
        role = self.role.currentData()
        return {"name": self.name.text().strip() or role_name(role), "role": role, "channels": list(self.channel.currentData())}


class AudioDialog(QDialog):
    """Device, input channel and a live level, so the choice can be tried by playing."""

    def __init__(self, parent, eng: engine.Engine, cfg: dict):
        super().__init__(parent)
        self.setWindowTitle(tr("Audio device"))
        self.setMinimumWidth(480)
        self.eng, self.cfg = eng, cfg
        self.device = QComboBox()
        self.channel = QComboBox()
        self.meter = Meter()
        self.message = QLabel()
        self.message.setWordWrap(True), self.message.setObjectName("dim")
        self.message.setMinimumHeight(40)
        form = QFormLayout()
        form.setVerticalSpacing(12), form.setHorizontalSpacing(16)
        form.addRow(tr("Device"), self.device)
        form.addRow(tr("Input"), self.channel)
        form.addRow(tr("Level"), self.meter)
        self.several = QCheckBox(tr("Record several inputs at once (experimental)"))
        self.several.setToolTip(tr("For a band or a mixer. Not tried with a real multichannel card yet, so it may not work with yours."))
        self.several.setChecked(bool(cfg["inputs"]))
        self.rows: list[_InputRow] = []
        self.list = QWidget()
        self.list_col = QVBoxLayout(self.list)
        self.list_col.setContentsMargins(0, 0, 0, 0), self.list_col.setSpacing(6)
        self.list_col.addStretch()
        self.area = QScrollArea()
        self.area.setWidgetResizable(True), self.area.setWidget(self.list), self.area.setFrameShape(self.area.Shape.NoFrame)
        self.area.setMinimumHeight(190)
        self.add_b = QPushButton(theme.icon("plus"), " " + tr("Add an input"))
        self.add_b.setAutoDefault(False)
        self.add_b.clicked.connect(lambda: (self._add_row(), self._listen()))
        again = QPushButton(tr("Look again"))
        again.setToolTip(tr("Look for devices that were plugged in just now"))
        again.clicked.connect(self._fill)
        ok, cancel = QPushButton(tr("Use this")), QPushButton(tr("Cancel"))
        ok.setDefault(True)
        ok.clicked.connect(self.accept), cancel.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(again), row.addStretch(), row.addWidget(cancel), row.addWidget(ok)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 20, 20, 16), box.setSpacing(14)
        box.addLayout(form), box.addWidget(self.several), box.addWidget(self.area, 1)
        self.refused = QLabel()                    # Windows: a card that is there but cannot be used
        self.refused.setObjectName("warning"), self.refused.setWordWrap(True)
        box.addWidget(self.add_b, 0, Qt.AlignmentFlag.AlignLeft), box.addWidget(self.refused), box.addWidget(self.message), box.addLayout(row)
        self.several.toggled.connect(self._several)
        self.timer = QTimer(self, interval=50)
        self.timer.timeout.connect(self._tick)
        self.device.currentIndexChanged.connect(self._device_changed)
        self.channel.currentIndexChanged.connect(self._listen)
        self._fill()

    def _fill(self) -> None:
        want = self.device.currentData()["value"] if self.device.count() else self.cfg["device"]
        self.eng.stop()
        self.device.blockSignals(True)
        self.device.clear()
        self.device.addItem(tr("System default"), {"value": None, "inputs": 2})
        try:
            engine.refresh()
            for d in engine.input_devices():
                self.device.addItem(d["name"], d)
        except Exception as e:             # no PortAudio or no sound system at all
            engine.note(e)
            self.message.setText(str(e))
        text = engine.refused_text()
        self.refused.setText(text), self.refused.setVisible(bool(text))
        if text:
            engine.note(text.split("\n")[0])
        pick = 0
        if want not in (None, ""):
            try:
                idx = engine.find_device(want)
                pick = next((i for i in range(1, self.device.count())
                             if self.device.itemData(i)["index"] == idx), 0)
            except Exception:
                pass
            if not pick:                   # keep the stored choice visible even when unplugged
                self.device.addItem(tr("{name} (not connected)", name=want), {"value": want, "inputs": 2})
                pick = self.device.count() - 1
        self.device.setCurrentIndex(pick)
        self.device.blockSignals(False)
        self._device_changed()

    def _device_changed(self) -> None:
        n = max(1, min(32, self.device.currentData()["inputs"]))
        want = self.channel.currentData() or int(self.cfg["channel"])
        self.channel.blockSignals(True)
        self.channel.clear()
        for c in range(1, n + 1):
            self.channel.addItem(f"{c}" + (tr("   (stereo: {c} + {next})", c=c, next=c + 1) if c < n else ""), c)
        self.channel.setCurrentIndex(max(0, self.channel.findData(want)))
        self.channel.blockSignals(False)
        self.several.setVisible(n > 2 or bool(self.cfg["inputs"]))
        if not self.several.isVisibleTo(self):
            self.several.setChecked(False)
        for r in self.rows:
            r.fill(self.channel.count())
        self._several(self.several.isChecked())

    # ---- several inputs ----
    def _several(self, on: bool) -> None:
        if on and not self.rows:
            for r in self.cfg["inputs"] or [{"name": f"{tr('Input')} {c}", "role": "other", "channels": [c]}
                                            for c in range(1, self.channel.count() + 1)]:
                self._add_row(r)
        self.channel.setEnabled(not on)
        self.area.setVisible(on), self.add_b.setVisible(on)
        self._listen()
        self._fit()

    def _fit(self) -> None:
        """A label with several lines does not ask for enough height by itself."""
        for label in (self.refused, self.message):
            label.ensurePolished()
            label.setMinimumHeight(max(40, label.heightForWidth(max(self.width(), 480) - 40)) if label.text() else 0)
        self.adjustSize()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._fit()

    def _add_row(self, r: dict | None = None) -> None:
        used = {c for x in self.rows for c in x.value()["channels"]}
        free = next((c for c in range(1, self.channel.count() + 1) if c not in used), 1)
        row = _InputRow(r or {"name": f"{tr('Input')} {free}", "role": "other", "channels": [free]}, self.channel.count())
        row.changed.connect(self._listen)
        row.gone.connect(lambda row=row: self._drop_row(row))
        self.rows.append(row)
        self.list_col.insertWidget(len(self.rows) - 1, row, 0, Qt.AlignmentFlag.AlignTop)

    def _drop_row(self, row) -> None:
        self.rows.remove(row)
        row.hide(), row.deleteLater()
        self._listen()

    def inputs(self) -> list[dict]:
        return [r.value() for r in self.rows] if self.several.isChecked() else []

    def _listen(self) -> None:
        c = self.channel.currentData()
        chans = (c, c + 1) if self.cfg["input"] == "stereo" and c < self.channel.count() else (c,)
        if self.inputs():
            chans = tuple(c for r in self.inputs() for c in r["channels"])
        self.meter.reset(len(chans))
        try:
            self.eng.listen(self.device.currentData()["value"], chans)
            self.message.setText(tr("Play something: the level should move, and stay out of the red."))
            self.timer.start()
        except Exception as e:
            self.timer.stop()
            text = str(e)                      # not the same long advice twice
            self.message.setText("" if self.refused.text() and text.startswith(self.refused.text()) else text)

    def _tick(self) -> None:
        self.meter.feed(self.eng.read_meter())

    def done(self, r: int) -> None:
        self.timer.stop()
        self.eng.stop()
        if r:
            self.cfg["device"] = self.device.currentData()["value"]
            self.cfg["channel"] = self.channel.currentData()
            before, self.cfg["inputs"] = self.cfg["inputs"], self.inputs()
            if self.cfg["inputs"] and not before:              # just set up: that is what will be recorded
                self.cfg["input"] = "several"
        super().done(r)


# ---- analysis --------------------------------------------------------------
class Chart(QLabel):
    """A picture that keeps its proportions when the window is resized."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(560, 280)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.full = QPixmap()

    def show_file(self, path) -> None:
        self.full = QPixmap(str(path))
        self._fit()

    def resizeEvent(self, e):
        self._fit()

    def _fit(self) -> None:
        if not self.full.isNull():
            r = self.devicePixelRatioF()
            pm = self.full.scaled(self.size() * r, Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(r)
            self.setPixmap(pm)


class AnalysisDialog(QDialog):
    """mode 'compare': two tracks; mode 'check': low and high end of the mix or one track."""

    def __init__(self, parent, project, mode: str, unit: str = "%"):
        super().__init__(parent)
        self.project, self.mode, self.unit = project, mode, unit
        self.setWindowTitle(tr("Compare two tracks") if mode == "compare" else tr("Check sound"))
        self.resize(980, 780)
        self.tmp = Path(tempfile.mkdtemp(prefix="sketchpad-"))
        self.result, self.run_no = None, 0
        names = [t.name for t in project.tracks]
        self.a, self.b, self.section = QComboBox(), QComboBox(), QComboBox()
        self.section.addItem(tr("Whole jam"), None)
        secs = project.sorted_sections()
        for i, s in enumerate(secs):
            end = secs[i + 1].start if i + 1 < len(secs) else project.length()
            self.section.addItem(s.name, (s.start, end))
        top = QHBoxLayout()
        if mode == "compare":
            self.a.addItems(names), self.b.addItems(names)
            audio = [i for i, t in enumerate(project.tracks) if t.kind == "audio"]
            if len(parent.picked) == 2:                        # the two that are selected in the window
                audio = [i for i, t in enumerate(project.tracks) if t.file in parent.picked]
            pair = (audio + [i for i in range(len(names)) if i not in audio])[:2]
            self.a.setCurrentIndex(pair[0]), self.b.setCurrentIndex(pair[1])
            top.addWidget(self.a), top.addWidget(QLabel(tr("with"))), top.addWidget(self.b)
        else:
            self.a.addItem(tr("The whole mix"), None)
            for n in names:
                self.a.addItem(n, n)
            top.addWidget(self.a)
        if len(secs) > 1:
            top.addWidget(QLabel(tr("in"))), top.addWidget(self.section)
        top.addStretch()
        for c in (self.a, self.b, self.section):
            c.setMinimumWidth(170)
            c.currentIndexChanged.connect(self._run)
        self.chart = Chart()
        self.summary = QLabel()
        self.summary.setWordWrap(True), self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.details = QPlainTextEdit(readOnly=True)
        self.details.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.details.setStyleSheet(f"font-family: '{self.details.font().family()}', monospace; font-size: 13px;")
        self.details.setMinimumHeight(210)
        self.details.hide()
        self.more = QPushButton(tr("Details"), checkable=True)
        self.more.toggled.connect(self.details.setVisible)
        self.save_b = QPushButton(tr("Save report and chart"))
        self.save_b.clicked.connect(self._save)
        self.folder_b = QPushButton(theme.icon("open"), tr("Open folder"))
        self.folder_b.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.project.path / "analysis"))))
        self.folder_b.setVisible((project.path / "analysis").is_dir())
        self.note = QLabel()
        self.note.setObjectName("dim")
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.accept)
        self.explain = explain_button(self.note, lambda: facts.question(project, mode, self.result[1]))
        for b in (self.more, self.save_b, self.folder_b, close):
            b.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(self.explain), row.addWidget(self.more), row.addWidget(self.save_b), row.addWidget(self.folder_b)
        row.addWidget(self.note, 1), row.addWidget(close)
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 16), box.setSpacing(12)
        box.addLayout(top), box.addWidget(self.chart, 1), box.addWidget(self.summary)
        box.addWidget(self.details), box.addLayout(row)
        self._run()

    def _run(self) -> None:
        self.run_no += 1
        no, p, png = self.run_no, self.project, self.tmp / f"{self.run_no}.png"
        self.result = None
        self.save_b.setEnabled(False), self.explain.setEnabled(False)
        self.note.clear()
        self.summary.setText(tr("Working..."))
        start, end = self.section.currentData() or (None, None)
        now = datetime.now()
        sec = self.section.currentText() if self.section.currentData() else ""
        when = now.strftime("%Y-%m-%d %H:%M") + (tr(", section {sec}", sec=sec) if sec else "")
        suffix = f" ({mixer._safe(sec)})" if sec else ""
        if self.mode == "compare":
            ta, tb = p.tracks[self.a.currentIndex()], p.tracks[self.b.currentIndex()]
            if ta is tb:
                self.summary.setText(tr("Choose two different tracks."))
                return

            ref = {t.name: mixer.reference_db(p, t) for t in (ta, tb)}

            def show(name, db):
                rel = db - ref[name]
                return f"{db_to_percent(rel)} %" if self.unit == "%" else f"{rel:+.1f} dB"

            def work():
                c = compare.compare(p, ta, tb, start, end)
                name = f"{now:%Y-%m-%d %H-%M-%S} {mixer._safe(ta.name)} vs {mixer._safe(tb.name)}{suffix}"
                return (compare.comments(c, gui=show), compare.report(c), compare.full_report(c, when, gui=show),
                        name, compare.plot(c, png))
        else:
            track = self.a.currentData()

            def work():
                c = tone.check(p, track, start, end)
                name = f"{now:%Y-%m-%d %H-%M-%S} check {mixer._safe(track) if track else 'mix'}{suffix}"
                full = tone.report(c, when)
                return tone.comments(c), full.split("\n-------\n", 1)[-1], full, name, tone.plot(c, png)

        def done(res, err):
            if no != self.run_no:
                return                      # another choice was made meanwhile
            if err is not None:
                self.chart.full = QPixmap()
                self.chart.clear()
                self.summary.setText(str(err))
                self.details.clear()
                return
            comments, details, full, name, has_png = res
            self.summary.setText("\n".join(f"\u2022 {c}" for c in comments))
            self.details.setPlainText(details)
            if has_png:
                self.chart.show_file(png)
            self.result = (name, full, png if has_png else None)
            self.save_b.setEnabled(True), self.explain.setEnabled(True)
        in_background(self, work, done)

    def _save(self) -> None:
        name, full, png = self.result
        out = self.project.path / "analysis"
        try:
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{name}.txt").write_text(full, encoding="utf-8")
            if png:
                shutil.copyfile(png, out / f"{name}.png")
        except OSError as e:
            QMessageBox.warning(self, tr("Not saved"), tr("The report could not be saved.\n\n{e}", e=e))
            return
        self.save_b.setEnabled(False)
        self.folder_b.show()
        self.note.setText(tr("Saved in the jam's analysis folder."))

    def done(self, r: int) -> None:
        self.run_no += 1
        QThreadPool.globalInstance().waitForDone(5000)   # a chart may still be being written
        shutil.rmtree(self.tmp, ignore_errors=True)
        super().done(r)


class AlignDialog(QDialog):
    """Finds how late or early one recording is, lets it be heard, and moves nothing until confirmed."""

    def __init__(self, parent, project, eng: engine.Engine, cfg: dict, sel=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Align two recordings"))
        self.setMinimumWidth(520)
        self.project, self.eng, self.cfg = project, eng, cfg
        self.loop, eng.loop = eng.loop, None           # listening here goes straight through
        self.sel = sel if sel and sel[0].kind == "audio" and sel[2] - sel[1] >= 1.0 else None
        self.still, self.move_ = QComboBox(), QComboBox()
        for i, t in enumerate(project.tracks):
            self.still.addItem(t.name, i)
            if t.kind == "audio":
                self.move_.addItem(t.name, i)
        audio = [i for i, t in enumerate(project.tracks) if t.kind == "audio"]
        chosen = project.tracks.index(self.sel[0]) if self.sel else audio[-1]
        self.move_.setCurrentIndex(self.move_.findData(chosen))
        self.still.setCurrentIndex(next(i for i in range(self.still.count()) if self.still.itemData(i) != chosen))
        self.ms = QDoubleSpinBox()
        self.ms.setRange(-1000, 1000), self.ms.setDecimals(1), self.ms.setSingleStep(1)
        self.ms.setButtonSymbols(self.ms.ButtonSymbols.NoButtons)
        self.ms.setSuffix(" ms"), self.ms.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.ms.setToolTip(tr("Minus is earlier, plus is later"))
        self.message = QLabel()
        self.message.setWordWrap(True), self.message.setMinimumHeight(44)
        self.listen = QPushButton(theme.icon("play"), " " + tr("Listen to both"))
        self.listen.setCheckable(True)
        self.listen.toggled.connect(self._listen)
        ok, cancel = QPushButton(tr("Move")), QPushButton(tr("Cancel"))
        ok.setDefault(True)
        ok.clicked.connect(self.accept), cancel.clicked.connect(self.reject)
        form = QFormLayout()
        form.setVerticalSpacing(12), form.setHorizontalSpacing(16)
        form.addRow(tr("Stays"), self.still), form.addRow(tr("Moves"), self.move_)
        form.addRow(tr("Move by"), self.ms)
        row = QHBoxLayout()
        row.addWidget(self.listen), row.addStretch(), row.addWidget(cancel), row.addWidget(ok)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 20, 20, 16), box.setSpacing(14)
        box.addLayout(form), box.addWidget(self.message), box.addLayout(row)
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(lambda: self.eng.ended and self.listen.setChecked(False))
        self.finished.connect(self._closed)
        self.still.currentIndexChanged.connect(lambda _: self._picked(self.move_))
        self.move_.currentIndexChanged.connect(lambda _: self._picked(self.still))
        self.ms.valueChanged.connect(lambda _: self.listen.isChecked() and self._voices())
        self._find()

    def choose(self, still, move) -> None:
        for box, t in ((self.still, still), (self.move_, move)):
            box.blockSignals(True)
            box.setCurrentIndex(box.findData(self.project.tracks.index(t)))
            box.blockSignals(False)
        self._find()

    def _picked(self, other: QComboBox) -> None:
        """The same track cannot be both: the other box moves on to another one when it can."""
        if self._other() is self.moving():
            mine = self.still if other is self.move_ else self.move_
            i = next((i for i in range(other.count()) if other.itemData(i) != mine.currentData()), None)
            if i is not None:
                other.blockSignals(True)
                other.setCurrentIndex(i)
                other.blockSignals(False)
        self._find()

    def moving(self):
        return self.project.tracks[self.move_.currentData()]

    def part(self) -> tuple[float, float] | None:
        return self.sel[1:] if self.sel and self.moving() is self.sel[0] else None

    def shift(self) -> float:
        return self.ms.value() / 1000 if self.moving() is not self._other() else 0.0

    def _other(self):
        return self.project.tracks[self.still.currentData()]

    def _range(self) -> tuple[float, float]:
        """The time in which both can be compared."""
        a, b, p = self._other(), self.moving(), self.project
        lo, hi = max(a.offset, b.offset, 0.0), min(p.track_end(a), p.track_end(b))
        if self.part():
            lo, hi = max(lo, self.sel[1]), min(hi, self.sel[2])
        return lo, hi

    def _find(self) -> None:
        self.listen.setChecked(False)
        a, b, sr = self._other(), self.moving(), self.project.sample_rate
        self.ms.setValue(0)
        if a is b:
            self.message.setText(tr("Choose two different tracks."))
            return
        lo, hi = self._range()

        def cut(t):
            i, j = (int(round((x - t.offset) * sr)) for x in (lo, hi))
            return self.project.load_audio(t)[max(0, i):max(0, j)]
        try:
            r = align.find_shift(cut(a), cut(b), sr)
        except ValueError:
            self.message.setText(tr("They do not play together long enough to compare. You can type the shift."))
            return
        ms = round(r.seconds * 1000, 1)
        self.ms.setValue(ms)
        if abs(ms) < 2:
            text = tr("They are already together (under 2 ms).")
        elif ms < 0:
            text = tr("{name} is about {ms:g} ms late. Suggestion: move it earlier.", name=b.name, ms=-ms)
        else:
            text = tr("{name} is about {ms:g} ms early. Suggestion: move it later.", name=b.name, ms=ms)
        if self.part():
            text += " " + tr("Only the selected part moves.")
        if not r.sure:
            text += " " + tr("Not sure about it: listen before you move it.")
        self.message.setText(text)

    def _voices(self) -> None:
        a, b, sr = self._other(), self.moving(), self.project.sample_rate
        va, vb = engine.voice(self.project, a), engine.voice(self.project, b)
        self.eng.voices = (va, replace(vb, start=vb.start + int(round(self.shift() * sr))))

    def _listen(self, on: bool) -> None:
        self.listen.setIcon(theme.icon("stop" if on else "play"))
        self.timer.stop()
        self.eng.stop()
        if on:
            lo, hi = self._range()
            self._voices()
            try:
                self.eng.play(self.cfg["device"], max(0.0, lo), max(hi, lo + 0.1))
                self.timer.start()
            except Exception as e:
                self.message.setText(str(e))
                self.listen.setChecked(False)

    def _closed(self) -> None:
        self.listen.setChecked(False)
        self.eng.loop = self.loop
