# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Voice commands in the window: a microphone of their own, a thread that listens, and the dialog.
Nothing that is said is stored or leaves the computer."""
from __future__ import annotations

import queue
import threading

import numpy as np
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QVBoxLayout)

from .. import voice
from ..i18n import tr
from . import engine
from .dialogs import in_background
from .widgets import Meter


class VoiceControl(QObject):
    heard = Signal(str)                  # what was said
    failed = Signal(str)

    def __init__(self, parent, cfg: dict):
        super().__init__(parent)
        self.cfg = cfg
        self.level = 0.0
        self.words = None                # the recogniser stays loaded; it takes a moment to start
        self._stream = self._thread = None
        self._queue: queue.Queue = queue.Queue()
        engine.before_refresh.append(self._before_refresh)

    @property
    def on(self) -> bool:
        return self._thread is not None

    def start(self) -> None:
        """Raises an error with a readable text when the microphone cannot be opened."""
        self.stop()
        ch = max(1, int(self.cfg["voice_channel"]))
        dev = engine.find_device(self.cfg["voice_device"])
        sd = engine._sd()
        info = sd.query_devices(dev, "input") if dev is not None else sd.query_devices(kind="input")
        sr = 48000
        q = self._queue = queue.Queue()

        def cb(data, frames, time_info, status):
            q.put(data[:, ch - 1].copy())
        try:
            if info["max_input_channels"] < ch:
                raise ValueError(tr("This device has no channel {ch}.", ch=ch))
            self._stream = sd.InputStream(samplerate=sr, device=dev, channels=ch, dtype="float32", latency="high", callback=cb)
            self._stream.start()
        except Exception as e:
            self._close()
            raise engine._friendly(e) from e
        self._thread = threading.Thread(target=self._work, args=(q, sr), daemon=True)
        self._thread.start()

    def _close(self) -> None:
        s, self._stream = self._stream, None
        if s is not None:
            try:
                s.abort()
            except Exception:
                pass
            s.close(ignore_errors=True)

    def stop(self) -> None:
        self._close()
        t, self._thread = self._thread, None
        if t is not None:
            self._queue.put(None)
            t.join(3)
        self.level = 0.0

    def _before_refresh(self) -> None:
        """Looking for devices again closes every stream; ours comes back right after."""
        if self.on:
            self.stop()
            QTimer.singleShot(0, self, self._again)

    def _again(self) -> None:
        if self.cfg["voice"] and not self.on:
            try:
                self.start()
            except Exception as e:
                self.failed.emit(str(e))

    def _work(self, q, sr: int) -> None:
        try:
            if self.words is None:
                self.words = voice.Recognizer()
            ears, have, got = voice.Ears(), [], 0
            while (x := q.get()) is not None:
                have.append(x)
                got += len(x)
                if got < sr // 10:
                    continue
                x, have, got = np.concatenate(have), [], 0
                self.level = max(self.level, float(np.abs(x).max()))
                said = ears.feed(voice.to_16k(x, sr))
                if said is not None and (phrase := self.words.command(said)):
                    self.heard.emit(phrase)
        except Exception as e:
            self.failed.emit(str(e))

    def read_level(self) -> float:
        v, self.level = self.level, 0.0
        return v


def meanings() -> list[tuple[str, str]]:
    return [("play", tr("plays")), ("stop", tr("stops playing or recording")), ("record", tr("starts recording")),
            ("save that", tr("saves the last 60 seconds as a track")), ("from the start", tr("goes back to the start")),
            ("loop", tr("turns the loop on and off")), ("bookmark", tr("puts a bookmark at the cursor")), ("undo", tr("undoes the last change"))]


class VoiceDialog(QDialog):
    progress = Signal(int, int, int)

    def __init__(self, parent, control: VoiceControl, cfg: dict):
        super().__init__(parent)
        self.control, self.cfg = control, cfg
        self.cancel = self.loading = False
        self.setWindowTitle(tr("Voice commands"))
        self.setMinimumWidth(560)
        intro = QLabel(tr("Experimental. You say a short word in English and the program does it, for example while your hands are on the "
                          "guitar. You need a microphone near you, not the guitar input. Say the word on its own, with a short "
                          "silence before and after it. Everything stays on this computer."))
        intro.setWordWrap(True)
        self.state = QLabel()
        self.state.setWordWrap(True), self.state.setObjectName("dim")
        self.bar = QProgressBar()
        self.bar.hide()
        self.get_b = QPushButton(tr("Download"))
        self.get_b.clicked.connect(self._download)
        self.rm_b = QPushButton(tr("Remove the download"))
        self.rm_b.clicked.connect(self._remove)
        self.on = QCheckBox(tr("Listen to voice commands"))
        self.on.toggled.connect(self._toggle)
        self.device, self.channel = QComboBox(), QComboBox()
        self.device.addItem(tr("System default"), {"value": None, "inputs": 2})
        try:
            for d in engine.input_devices():
                self.device.addItem(d["name"], d)
                if d["value"] == cfg["voice_device"]:
                    self.device.setCurrentIndex(self.device.count() - 1)
        except Exception as e:
            self.state.setText(str(e))
        self._channels()
        self.device.currentIndexChanged.connect(lambda _: (self._channels(), self._changed()))
        self.channel.currentIndexChanged.connect(lambda _: self._changed())
        self.meter = Meter()
        self.meter.setToolTip(tr("Say something: the level should move."))
        self.said = QLabel(tr("Say something..."))
        form = QFormLayout()
        form.setVerticalSpacing(12), form.setHorizontalSpacing(16)
        form.addRow(tr("Microphone"), self.device), form.addRow(tr("Input"), self.channel)
        form.addRow(tr("Level"), self.meter), form.addRow(tr("Heard"), self.said)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16), grid.setVerticalSpacing(4)
        for i, (word, does) in enumerate(meanings()):
            grid.addWidget(QLabel(f"<b>{word}</b>"), i, 0), grid.addWidget(QLabel(does), i, 1)
            grid.itemAtPosition(i, 0).widget().setMinimumHeight(20), grid.itemAtPosition(i, 1).widget().setMinimumHeight(20)
        grid.setColumnStretch(1, 1)
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.accept)
        for b in (self.get_b, self.rm_b, close):
            b.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(self.get_b), row.addWidget(self.rm_b), row.addWidget(self.bar, 1), row.addStretch(), row.addWidget(close)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 20, 20, 16), box.setSpacing(14)
        for w in (intro, self.on, form, grid, self.state, row):
            box.addWidget(w) if not isinstance(w, (QFormLayout, QGridLayout, QHBoxLayout)) else box.addLayout(w)
        self.timer = QTimer(self, interval=60)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self.progress.connect(self._progress)
        control.heard.connect(self._heard), control.failed.connect(self.state.setText)
        self._show()

    def _show(self) -> None:
        have = voice.ready()
        self.get_b.setVisible(not have), self.rm_b.setVisible(have and not self.loading and voice.can_remove())
        self.bar.setVisible(self.loading)
        self.get_b.setText(tr("Cancel") if self.loading else tr("Download"))
        for w in (self.on, self.device, self.channel):
            w.setEnabled(have)
        self.on.blockSignals(True)
        self.on.setChecked(have and self.control.on)
        self.on.blockSignals(False)
        if not have and not self.loading:
            self.state.setText(tr("This part is not installed yet. It downloads about {mb} MB once and takes about {disk} MB on the disk. "
                                  "Later it works without the internet.", mb=voice.MODEL_MB + voice.LIBRARY_MB, disk=120))
        elif have:
            self.state.clear()

    def _channels(self) -> None:
        self.channel.blockSignals(True)
        self.channel.clear()
        for c in range(1, max(1, min(32, self.device.currentData()["inputs"])) + 1):
            self.channel.addItem(str(c), c)
        self.channel.setCurrentIndex(max(0, self.channel.findData(self.cfg["voice_channel"])))
        self.channel.blockSignals(False)

    def _changed(self) -> None:
        self.cfg["voice_device"], self.cfg["voice_channel"] = self.device.currentData()["value"], self.channel.currentData()
        if self.control.on:
            self._toggle(True)

    def _toggle(self, on: bool) -> None:
        self.cfg["voice"] = on
        self.state.clear()
        self.meter.reset(1)
        if not on:
            self.control.stop()
            return
        try:
            self.control.start()
        except Exception as e:
            self.cfg["voice"] = False
            self._show()
            self.state.setText(str(e))

    def _tick(self) -> None:
        if self.control.on:
            self.meter.feed([self.control.read_level()])

    def _heard(self, phrase: str) -> None:
        self.said.setText(f"<b>{phrase}</b>")

    # ---- download ----
    def _download(self) -> None:
        if self.loading:
            self.cancel = True
            return
        self.loading, self.cancel = True, False
        self._show()
        self.bar.setRange(0, 0)
        self.state.setText(tr("Connecting..."))

        def done(_, err):
            self.loading = False
            self._show()
            if isinstance(err, voice.Stopped):
                self.state.setText(tr("Stopped. Nothing was installed."))
            elif err is not None:
                self.state.setText(tr("The download did not work: {err}", err=err))
            else:
                self.state.setText(tr("Installed. Now turn listening on."))
        in_background(self, lambda: voice.install(self._report, lambda: self.cancel), done)

    def _report(self, step: int, done: int, whole: int) -> None:
        self.progress.emit(step, done, whole)

    def _progress(self, step: int, done: int, whole: int) -> None:
        self.bar.setRange(0, max(1, whole // 1000)), self.bar.setValue(done // 1000)
        self.state.setText(tr("Downloading part {step} of 2: {done:.0f} of {whole:.0f} MB", step=step, done=done / 1e6, whole=whole / 1e6)
                           if done < whole else tr("Unpacking..."))

    def _remove(self) -> None:
        self.on.setChecked(False)
        self.control.stop()
        self.control.words = None
        voice.remove()
        self._show()

    def done(self, r: int) -> None:
        self.cancel = True
        self.timer.stop()
        super().done(r)


def busy_with_dialog() -> bool:
    return QApplication.activeModalWidget() is not None
