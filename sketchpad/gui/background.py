# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Work off the window's thread."""
from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal


class _Signals(QObject):
    done = Signal(object, object)          # result, error


class _Job(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn, self.signals = fn, _Signals()

    def run(self):
        try:
            res, err = self.fn(), None
        except Exception as e:             # handed to the window, which shows it
            res, err = None, e
        try:
            self.signals.done.emit(res, err)
        except RuntimeError:               # the program was closed meanwhile
            pass


_jobs: set = set()


def in_background(owner: QObject, fn, done) -> None:
    """Run fn() off the window's thread, then done(result, error) back on it."""
    job = _Job(fn)
    job.setAutoDelete(False)
    _jobs.add(job)                         # Python must keep it alive until it has reported

    def finish(res, err):
        _jobs.discard(job)
        try:
            owner.objectName()             # raises if the window is gone
        except RuntimeError:
            return
        done(res, err)
    job.signals.done.connect(finish, Qt.ConnectionType.QueuedConnection)
    QThreadPool.globalInstance().start(job)
