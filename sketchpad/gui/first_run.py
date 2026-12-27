# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""The first start of a finished package: where to put the program, shortcuts, and the download of what
the small package leaves out. Only Qt is needed here; the other libraries may not be there yet."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
                               QRadioButton, QVBoxLayout)

from .. import VERSION_NAME, config, place
from ..fetch import Stopped
from ..i18n import languages, set_language, tr
from . import theme
from .background import in_background


def mb(n: float) -> str:
    return f"{n / 1e6:.0f}"


class FirstRun(QDialog):
    """accepted = the program may start; `elsewhere` = it was installed there, and that copy has to be started."""

    def __init__(self, cfg: dict):
        super().__init__()
        self.cfg, self.cancel, self.working = cfg, False, False
        if old := place.old_settings():
            try:
                cfg["language"] = json.loads(old.read_text(encoding="utf-8")).get("language", cfg["language"])
            except (OSError, ValueError):
                pass
        self.elsewhere: Path | None = None
        self.target = place.default_target()
        self.again = place.mode() is not None                 # only the download was interrupted
        self.now = ("", 0, 0)
        self.setWindowTitle("Guitar SketchPad")
        self.setMinimumWidth(640)

        picture = QLabel()
        picture.setPixmap(theme.app_icon().pixmap(72, 72))
        self.title, self.intro = QLabel(), QLabel()
        self.title.setStyleSheet("font-size: 21px; font-weight: 600;")
        self.intro.setWordWrap(True)
        self.language = QComboBox()
        self.language.setToolTip("Language")
        for code, name in languages():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(cfg["language"])))
        self.language.currentIndexChanged.connect(self._texts)
        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(picture, 0), head.addWidget(self.title, 1)
        head.addWidget(self.language)

        self.install, self.portable = QRadioButton(), QRadioButton()
        self.install.setChecked(True)
        self.install.toggled.connect(self._show)
        self.path, self.change = QLabel(), QPushButton()
        self.path.setObjectName("dim"), self.path.setWordWrap(True)
        self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.change.clicked.connect(self._choose)
        where = QHBoxLayout()
        where.setContentsMargins(28, 0, 0, 0)
        where.addWidget(self.path, 1), where.addWidget(self.change)
        self.here = QLabel()
        self.here.setObjectName("dim"), self.here.setWordWrap(True), self.here.setContentsMargins(28, 0, 0, 0)
        self.menu, self.desktop = QCheckBox(), QCheckBox()
        self.menu.setChecked(True)

        self.need = QLabel()
        self.need.setWordWrap(True)
        self.bar, self.state = QProgressBar(), QLabel()
        self.bar.setRange(0, 1000), self.bar.setTextVisible(False), self.bar.hide()
        self.state.setObjectName("dim"), self.state.setWordWrap(True)
        self.ok, self.no = QPushButton(), QPushButton()
        self.ok.setDefault(True), self.no.setAutoDefault(False), self.change.setAutoDefault(False)
        self.ok.clicked.connect(self._start), self.no.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addStretch(), row.addWidget(self.no), row.addWidget(self.ok)

        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 18), box.setSpacing(12)
        box.addLayout(head), box.addWidget(self.intro), box.addSpacing(6)
        box.addWidget(self.install), box.addLayout(where)
        box.addWidget(self.portable), box.addWidget(self.here)
        box.addSpacing(6), box.addWidget(self.menu), box.addWidget(self.desktop)
        box.addSpacing(6), box.addWidget(self.need), box.addWidget(self.bar), box.addWidget(self.state)
        box.addStretch(), box.addLayout(row)
        for w in (self.install, self.path, self.change, self.portable, self.here, self.menu, self.desktop):
            w.setVisible(not self.again)
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self._progress)
        self._texts()

    def _texts(self) -> None:
        self.cfg["language"] = self.language.currentData()
        set_language(self.cfg["language"])
        self.title.setText(f"Guitar SketchPad {VERSION_NAME}")
        self.intro.setText(tr("The download was not finished last time. It goes on where it stopped.") if self.again else
                           tr("Welcome! Choose where the program will live. No administrator password is needed."))
        self.install.setText(tr("Install it for me"))
        self.change.setText(tr("Change..."))
        self.portable.setText(tr("Leave it in this folder (portable, for example on a USB stick)"))
        self.here.setText(str(place.APP))
        self.menu.setText(tr("Shortcut in the applications menu")), self.desktop.setText(tr("Shortcut on the desktop"))
        self.no.setText(tr("Cancel"))
        self._show()

    def _show(self) -> None:
        self.path.setText(str(self.target))
        self.change.setEnabled(self.install.isChecked())
        old = self.install.isChecked() and place.is_ours(self.target)
        todo = sum(p["size"] for p in place.missing())
        text = []
        if old and not self.again:
            text.append(tr("There is already a version of the program there. It will be replaced; its settings and your jams stay."))
        if todo:
            text.append(tr("The sound and analysis libraries will be downloaded once: {mb} MB. After that no internet is needed.", mb=mb(todo)))
        elif not self.again:
            text.append(tr("Everything is in this package. No internet is needed."))
        if self.install.isChecked() and not self.again:
            text.append(tr("Space needed on the disk: about {mb} MB.", mb=mb(place.size_of() + todo * 3.2)))
        self.need.setText(" ".join(text))
        for w in (self.intro, self.need, self.path, self.here):          # never cut a longer translation
            w.setMinimumHeight(w.heightForWidth(self.minimumWidth() - 170))
        self.ok.setText(tr("Go on") if self.again else tr("Install") if self.install.isChecked() else tr("Start"))

    def _choose(self) -> None:
        start = self.target if self.target.exists() else next(p for p in self.target.parents if p.exists())
        d = QFileDialog.getExistingDirectory(self, tr("Where to install"), str(start))
        if d:
            self.target = place.target_in(Path(d))
            self._show()

    # ---- the work ----
    def _start(self) -> None:
        installing = not self.again and self.install.isChecked()
        app = self.target if installing else place.APP
        # the small package is copied before the download: only one of the two copies grows
        menu, desktop, cfg = self.menu.isChecked(), self.desktop.isChecked(), dict(self.cfg)
        old = place.old_settings()

        def copying(a, b):
            self.now = (tr("Copying the program: {a} of {b} MB", a=mb(a), b=mb(b)), a, b)

        def loading(name, a, b):
            self.now = (tr("Downloading {name}: {a} of {b} MB", name=name, a=mb(a), b=mb(b)), a, b)

        def work():
            if installing:
                place.copy_to(app, copying, lambda: self.cancel)
            place.settings(app).mkdir(parents=True, exist_ok=True)
            own = place.settings(app) / "config.json"
            if old and not own.exists():
                shutil.copy2(old, own)
            place.download(app, loading, lambda: self.cancel)
            if not self.again:
                place.remember(app, "installed" if installing else "portable")

        def done(_, err):
            self.working = False
            self.timer.stop(), self.bar.hide(), self.state.clear()
            if err is None:
                try:
                    self._language(app, cfg["language"])
                    if not self.again:
                        place.make_shortcuts(app, menu, desktop, installing)
                except Exception as e:                       # the program itself is in place
                    QMessageBox.warning(self, "Guitar SketchPad", tr("The program is ready, but the shortcut could not be made.\n\n{e}", e=e))
                self.elsewhere = app if installing else None
                return self.accept()
            self._busy(False)
            if not isinstance(err, Stopped):
                QMessageBox.warning(self, "Guitar SketchPad", tr("This did not work:\n\n{e}\n\nYou can try again.", e=err)
                                    + ("" if not place.missing(app) else "\n" + tr("For the download the computer has to be on the internet.")))
        self.cancel = False
        self._busy(True)
        self.now = (tr("Preparing..."), 0, 0)
        self.timer.start()
        in_background(self, work, done)

    @staticmethod
    def _language(app: Path, code: str) -> None:
        f = place.settings(app) / "config.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        f.write_text(json.dumps(d | {"language": code}, indent=2), encoding="utf-8")

    def _busy(self, on: bool) -> None:
        self.working = on
        for w in (self.install, self.portable, self.change, self.menu, self.desktop, self.language, self.ok):
            w.setEnabled(not on)
        self.bar.setVisible(on), self.bar.setValue(0)
        self.state.clear()
        if not on:
            self._show()

    def _progress(self) -> None:
        text, a, b = self.now
        self.state.setText(text)
        self.bar.setRange(0, 1000 if b else 0)
        if b:
            self.bar.setValue(int(1000 * a / b))

    def reject(self) -> None:
        if self.working:
            self.cancel = True                               # the work stops by itself in a moment
            self.now = (tr("Stopping..."), 0, 0)
        else:
            super().reject()

    def closeEvent(self, e) -> None:
        if self.working:
            e.ignore()
        self.reject()


def ask_uninstall() -> bool:
    box = QMessageBox(QMessageBox.Icon.Question, "Guitar SketchPad", tr("Remove Guitar SketchPad from this computer?"))
    box.setInformativeText(tr("The program, its settings and shortcuts are removed. Your jams stay where they are.") + f"\n\n{place.APP}")
    yes = box.addButton(tr("Remove"), QMessageBox.ButtonRole.DestructiveRole)
    box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
    box.exec()
    return box.clickedButton() is yes
