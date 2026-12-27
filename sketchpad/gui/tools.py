# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Export, key and chords, tablature: the smaller dialogs that only read the jam."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QLabel, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from .. import facts, harmony, mixer, tab
from ..i18n import tr
from .dialogs import explain_button, in_background


def mono(w: QPlainTextEdit) -> QPlainTextEdit:
    w.setReadOnly(True)
    w.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    family = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
    w.setStyleSheet(f"font-family: '{family}', monospace; font-size: 13px;")
    return w


def sections_box(project) -> QComboBox:
    box = QComboBox()
    box.addItem(tr("Whole jam"), None)
    secs = project.sorted_sections()
    for i, s in enumerate(secs):
        box.addItem(s.name, (s.start, secs[i + 1].start if i + 1 < len(secs) else project.length()))
    box.setVisible(len(secs) > 1)
    return box


class ExportDialog(QDialog):
    """For a folder, or with daw=None for a ZIP file, which holds the recordings instead of a REAPER or Ardour project.
    `removed_files` are the deleted recordings that can go along, `removed` says whether they do."""

    def __init__(self, parent, mix, stems: str, daw=(), removed: bool = False, removed_files=()):
        super().__init__(parent)
        self.setWindowTitle(tr("Export") if daw is not None else tr("Export as a ZIP file"))
        self.boxes = {}
        for f, text, tip in (("wav", "WAV", tr("Full quality, for further work")),
                             ("flac", "FLAC", tr("The same quality in a smaller file")),
                             ("mp3", "MP3", tr("Small, to send or to play on a phone"))):
            self.boxes[f] = QCheckBox(f"{text}   ({tip})")
            self.boxes[f].setChecked(f in mix)
            self.boxes[f].toggled.connect(self._check)
        self.stem = QComboBox()
        for v, text in (("wav", "WAV"), ("flac", "FLAC"), ("", tr("No, only the mix"))):
            self.stem.addItem(text, v)
        self.stem.setCurrentIndex(max(0, self.stem.findData(stems)))
        grid = QGridLayout()
        grid.setVerticalSpacing(10), grid.setHorizontalSpacing(16)
        grid.addWidget(QLabel(tr("The whole mix")), 0, 0)
        for i, b in enumerate(self.boxes.values()):
            grid.addWidget(b, i, 1)
        grid.addWidget(QLabel(tr("Every track separately")), 3, 0), grid.addWidget(self.stem, 3, 1)
        self.daw = {}
        self.zip = daw is None
        for i, (k, text) in enumerate(() if self.zip else (("reaper", "REAPER"), ("ardour", "Ardour"))):
            self.daw[k] = QCheckBox(text)
            self.daw[k].setToolTip(tr("Every track with its parts, level and pan, the tempo map and the bookmarks, ready to go on in {name}", name=text))
            self.daw[k].setChecked(k in daw)
            self.daw[k].toggled.connect(self._check)
            grid.addWidget(self.daw[k], 4 + i, 1)
        if not self.zip:
            grid.addWidget(QLabel(tr("A project to go on in")), 4, 0)
            size = sum(f.stat().st_size for f in removed_files) / 1e6
            self.old = QCheckBox(tr("Add them   ({n}, {mb:.1f} MB)", n=len(removed_files), mb=size) if removed_files else tr("There are none"))
            self.old.setToolTip(tr("Useful for a backup. A finished jam does not need them."))
            self.old.setChecked(removed and bool(removed_files)), self.old.setEnabled(bool(removed_files))
            grid.addWidget(QLabel(tr("Deleted recordings")), 6, 0), grid.addWidget(self.old, 6, 1)
        grid.setColumnStretch(1, 1), grid.setColumnMinimumWidth(1, 250)       # no fixed width: long texts make the window wider
        note = QLabel(tr("The recordings, the drums as MIDI and the notes are always in it.\nDeleted recordings are not. The whole jam can be opened "
                         "again\nwith Jam > Import a jam from a ZIP file.") if self.zip else tr("The drums as MIDI and the notes are always added."))
        note.setObjectName("dim")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Export"))
        self.buttons.accepted.connect(self.accept), self.buttons.rejected.connect(self.reject)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 20, 20, 16), box.setSpacing(14)
        box.addLayout(grid), box.addWidget(note), box.addWidget(self.buttons)
        self._check()

    def _check(self) -> None:
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.zip or bool(self.mix() or self.projects()))

    def mix(self) -> list[str]:
        return [f for f, b in self.boxes.items() if b.isChecked()]

    def projects(self) -> list[str]:
        return [k for k, b in self.daw.items() if b.isChecked()]

    def stems(self) -> str:
        return self.stem.currentData()

    def removed(self) -> bool:
        return not self.zip and self.old.isChecked()


class HarmonyDialog(QDialog):
    """Key and chords of the whole jam or of one track."""

    def __init__(self, parent, project):
        super().__init__(parent)
        self.project, self.run_no, self.result = project, 0, None
        self.chords = None                   # for the row above the tracks
        self.setWindowTitle(tr("Key and chords"))
        self.resize(820, 640)
        self.track = QComboBox()
        self.track.addItem(tr("All tracks together"), None)
        for t in project.tracks:
            if t.kind == "audio":
                self.track.addItem(t.name, t.file)
        self.section = sections_box(project)
        top = QHBoxLayout()
        for c in (self.track, self.section):
            c.setMinimumWidth(190)
            c.currentIndexChanged.connect(self._run)
            top.addWidget(c)
        top.addStretch()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.details = mono(QPlainTextEdit())
        self.above = QCheckBox(tr("Show the chords above the tracks"))
        self.above.setChecked(True)
        self.note = QLabel()
        self.note.setObjectName("dim")
        self.save_b, close = QPushButton(tr("Save report")), QPushButton(tr("Close"))
        self.save_b.clicked.connect(self._save), close.clicked.connect(self.accept)
        self.explain = explain_button(self.note, lambda: facts.question(project, "harmony", self.result[1]))
        for b in (self.save_b, close):
            b.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(self.explain), row.addWidget(self.save_b), row.addWidget(self.note, 1), row.addWidget(close)
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 16), box.setSpacing(12)
        box.addLayout(top), box.addWidget(self.summary), box.addWidget(self.details, 1)
        box.addWidget(self.above), box.addLayout(row)
        self._run()

    def _run(self) -> None:
        self.run_no += 1
        no, p, part = self.run_no, self.project, self.section.currentData()
        track = next((t for t in p.tracks if t.file == self.track.currentData()), None)
        self.result = None
        for b in (self.save_b, self.explain):
            b.setEnabled(False)
        self.note.clear()
        self.summary.setText(tr("Working..."))
        now = datetime.now()

        def work():
            h = harmony.find(p, [track] if track else None, *(part or (None, None)))
            return h, harmony.comments(h), harmony.details(p, h), harmony.report(p, h, f"{now:%Y-%m-%d %H:%M}")

        def done(res, err):
            if no != self.run_no:
                return
            if err is not None:
                self.summary.setText(str(err))
                self.details.clear()
                return
            h, comments, details, full = res
            self.summary.setText("\n".join(f"\u2022 {c}" for c in comments))
            self.details.setPlainText(details)
            base = f"{now:%Y-%m-%d %H-%M-%S} {mixer._safe(tr('Key and chords'))}"
            self.result = (base, full, [(c.start, c.end, c.name(h.flats), c.sure) for c in h.chords])
            for b in (self.save_b, self.explain):
                b.setEnabled(True)
        in_background(self, work, done)

    def _save(self) -> None:
        out = self.project.path / "analysis"
        try:
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{self.result[0]}.txt").write_text(self.result[1], encoding="utf-8")
        except OSError as e:
            QMessageBox.warning(self, tr("Not saved"), tr("The report could not be saved.\n\n{e}", e=e))
            return
        self.save_b.setEnabled(False)
        self.note.setText(tr("Saved in the jam's analysis folder."))

    def done(self, r: int) -> None:
        self.run_no += 1
        if not self.above.isChecked():
            self.chords = []
        elif self.result:
            self.chords = self.result[2]
        super().done(r)


class TabDialog(QDialog):
    """Plain text: it can be copied into a message or a forum as it is."""

    def __init__(self, parent, project, file: str = "", part=None):
        super().__init__(parent)
        self.project, self.run_no, self.text = project, 0, ""
        self.setWindowTitle(tr("Tablature"))
        self.resize(1080, 700)
        self.track = QComboBox()
        for t in project.tracks:
            if t.kind == "audio":
                self.track.addItem(t.name, t.file)
        self.track.setCurrentIndex(max(0, self.track.findData(file)))
        self.section = sections_box(project)
        if part and part[1] - part[0] >= 1.0:
            self.section.insertItem(1, tr("Selected part"), part)
            self.section.setCurrentIndex(1), self.section.setVisible(True)
        self.tuning = QComboBox()
        self.tuning.setToolTip(tr("The program guesses the tuning from the lowest note. Choose yours if it is wrong."))
        top = QHBoxLayout()
        for c in (self.track, self.section, self.tuning):
            c.setMinimumWidth(190)
            top.addWidget(c)
        top.addStretch()
        self.about = QLabel(tr("Single notes are followed one by one. Chords, above all distorted ones, are only a sketch: the program hears "
                               "which chord it is, not how it was held. A clean recording of one guitar gives the best tab."))
        self.about.setWordWrap(True), self.about.setObjectName("dim")
        self.view = mono(QPlainTextEdit())
        self.note = QLabel()
        self.note.setObjectName("dim")
        self.copy_b, self.save_b, close = QPushButton(tr("Copy")), QPushButton(tr("Save as text...")), QPushButton(tr("Close"))
        self.copy_b.clicked.connect(self._copy), self.save_b.clicked.connect(self._save), close.clicked.connect(self.accept)
        for b in (self.copy_b, self.save_b, close):
            b.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(self.copy_b), row.addWidget(self.save_b), row.addWidget(self.note, 1), row.addWidget(close)
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 16), box.setSpacing(12)
        box.addLayout(top), box.addWidget(self.about), box.addWidget(self.view, 1), box.addLayout(row)
        self._tunings()
        self.track.currentIndexChanged.connect(lambda _: (self._tunings(), self._run()))
        self.section.currentIndexChanged.connect(self._run), self.tuning.currentIndexChanged.connect(self._run)
        self._run()

    def _tunings(self) -> None:
        self.tuning.blockSignals(True)
        self.tuning.clear()
        self.tuning.addItem(tr("Tuning: guess it"), None)
        for name in tab.BASS if self._track().role == "bass" else tab.GUITAR:
            self.tuning.addItem(name, name)
        self.tuning.blockSignals(False)

    def _track(self):
        return next(t for t in self.project.tracks if t.file == self.track.currentData())

    def _run(self) -> None:
        self.run_no += 1
        no, t, part, tuning = self.run_no, self._track(), self.section.currentData() or (None, None), self.tuning.currentData()
        for b in (self.copy_b, self.save_b):
            b.setEnabled(False)
        self.note.clear()
        self.view.setPlainText(tr("Working..."))

        def done(res, err):
            if no != self.run_no:
                return
            self.text = "" if err is not None else res.text
            self.view.setPlainText(str(err) if err is not None else res.text)
            for b in (self.copy_b, self.save_b):
                b.setEnabled(err is None)
        in_background(self, lambda: tab.make(self.project, t, *part, tuning), done)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.text)
        self.note.setText(tr("Copied. For straight lines, paste it in a fixed-width font."))

    def _save(self) -> None:
        name = f"{mixer._safe(self._track().name)} tab.txt"
        f, _ = QFileDialog.getSaveFileName(self, tr("Save as text"), str(self.project.path / name), "TXT (*.txt)")
        if f:
            try:
                Path(f).write_text(self.text, encoding="utf-8")
                self.note.setText(tr("Saved: {f}", f=f))
            except OSError as e:
                QMessageBox.warning(self, tr("Not saved"), tr("The file could not be saved.\n\n{e}", e=e))

    def done(self, r: int) -> None:
        self.run_no += 1
        super().done(r)
