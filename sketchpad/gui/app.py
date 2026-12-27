# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Start the window:  python -m sketchpad.gui [JAM_FOLDER]"""
from __future__ import annotations

import sys
import traceback

from PySide6.QtCore import QLockFile, QTranslator
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from .. import config, place
from ..i18n import set_language, tr
from . import theme


class ButtonTexts(QTranslator):
    """OK, Cancel, Yes... on the standard dialogs, from the same language file."""

    def translate(self, context, source, disambiguation=None, n=-1):
        if context in ("QPlatformTheme", "QDialogButtonBox", "QGnomeTheme", "QMessageBox"):
            text = source.replace("&", "")
            if text in ("OK", "Cancel", "Yes", "No", "Close", "Show Details...", "Hide Details..."):
                return tr(text)
        return None

    def isEmpty(self):
        return False


def window_lock() -> QLockFile | None:
    """None = the program is already open."""
    config.config_path().parent.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(config.config_path().parent / "window.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100) and lock.error() == QLockFile.LockError.LockFailedError:
        return None
    return lock


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    QGuiApplication.setDesktopFileName("guitar-sketchpad")     # ties the window to the menu shortcut
    app = QApplication(["guitar-sketchpad"])
    app.setApplicationName("guitar-sketchpad")
    app.setApplicationDisplayName("Guitar SketchPad")
    app.setStyle("Fusion")
    cfg = config.load()
    theme.use(cfg["theme"])
    theme.dress(app)
    app.setWindowIcon(theme.app_icon())

    set_language(cfg["language"])
    app.installTranslator(ButtonTexts(app))

    if argv[:1] == ["--uninstall"]:
        from .first_run import ask_uninstall
        if place.mode() == "installed":
            lock = window_lock()
            if lock is None:                         # files in use could not be removed
                QMessageBox.information(None, "Guitar SketchPad", tr("Guitar SketchPad is already open."))
                return 0
            lock.unlock()
            if ask_uninstall():
                place.uninstall()
        return 0
    if place.needs_first_run():
        from .first_run import FirstRun
        first = FirstRun(cfg)
        if not first.exec():
            return 0
        if first.elsewhere:
            place.start(first.elsewhere)
            return 0
        cfg = config.load()                      # settings of an earlier version may have arrived
        theme.use(cfg["theme"])
        theme.dress(app)

    # two windows on the same jam would overwrite each other's changes
    lock = window_lock()
    if lock is None:
        QMessageBox.information(None, "Guitar SketchPad", tr("Guitar SketchPad is already open."))
        return 0

    from .window import Window
    win = Window()

    def reopen(old) -> None:
        nonlocal win
        win = Window()
        win.restoreGeometry(old.saveGeometry())
        win.show()
        if old.on_disk:
            win.open_jam(old.project.path)
            win.keep_history(old)
        old.close()
        old.deleteLater()
    Window.reopen = staticmethod(reopen)

    def on_error(kind, value, tb):
        """A bug must not close the program and lose a jam: show it and carry on."""
        text = "".join(traceback.format_exception(kind, value, tb))
        sys.stderr.write(text)
        box = QMessageBox(QMessageBox.Icon.Warning, tr("Something went wrong"),
                          tr("Something went wrong. Your recordings are safe; you can carry on."), parent=win)
        box.setDetailedText(text)
        box.exec()
    sys.excepthook = on_error

    win.show()
    if argv:
        win.open_jam(argv[0])
    else:
        win.open_last()
    code = app.exec()
    lock.unlock()
    return code
