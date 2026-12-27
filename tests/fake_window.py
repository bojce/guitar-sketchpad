# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""For the tests of the window: no screen and no audio device; a fake sounddevice plays a riff."""
import os, shutil, sys, tempfile, threading, time, types
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":               # without a screen Qt does not find the fonts of Windows by itself
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))
tmp = Path(tempfile.mkdtemp()).resolve()  # the program resolves its paths: /var on macOS and RUNNER~1 on Windows have a longer name
NARROW = 1440 if sys.platform == "darwin" else 1280           # the narrowest screen; Macs with Apple silicon begin at 1440
os.environ["SKETCHPAD_CONFIG_DIR"] = str(tmp / "settings")
import numpy as np
from make_test_audio import riff

SR = 48000
SPEED = 10                                # the fake device runs this much faster than real time
SOURCE = np.stack([riff(SR, 120, 4, 8), riff(SR, 120, 4, 8) * 0.5], 1)
fail_open = [0]


class CallbackStop(Exception): pass
class PortAudioError(Exception): pass


class Stream:
    active = True

    def __init__(self, samplerate, device=None, channels=None, dtype=None, callback=None, finished_callback=None, latency=None):
        if fail_open[0]:
            fail_open[0] -= 1
            raise PortAudioError("Device unavailable")
        self.cb, self.ch, self.fin, self.run = callback, channels, finished_callback, True
        self.kind = "io" if isinstance(channels, tuple) else type(self).__name__
        self.latency = (0.01, 0.02) if self.kind == "io" else 0.02

    def start(self):
        self.t = threading.Thread(target=self._loop, daemon=True)
        self.t.start()

    def _loop(self):
        i, n = 0, 480
        while self.run:
            if self.kind != "OutputStream":
                c = self.ch[0] if self.kind == "io" else self.ch
                x = np.zeros((n, c), np.float32)
                s = SOURCE[i:i + n]
                x[:len(s)] = np.resize(s, (len(s), c)) if c > 2 else s[:, :c]
            try:
                if self.kind == "io":
                    self.cb(x, np.zeros((n, self.ch[1]), np.float32), n, None, None)
                elif self.kind == "OutputStream":
                    self.cb(np.zeros((n, self.ch), np.float32), n, None, None)
                else:
                    self.cb(x, n, None, None)
            except CallbackStop:
                break
            i += n
            time.sleep(n / SR / SPEED)
        self.active = False
        if self.fin:
            self.fin()

    def stop(self):
        self.run = False
        self.t.join(5)
    abort = stop

    def close(self, ignore_errors=True): self.run = False


class OutputStream(Stream): pass
class InputStream(Stream): pass


INPUTS = []                               # what a test wants to hear on every channel; empty = SOURCE
DEVS = [{"name": "Studio: USB Audio (hw:2,0)", "max_input_channels": 2, "max_output_channels": 2},
        {"name": "sysdefault", "max_input_channels": 2, "max_output_channels": 2},
        {"name": "Webcam: USB Audio (hw:3,0)", "max_input_channels": 1, "max_output_channels": 0}]
sd = types.ModuleType("sounddevice")
sd.Stream, sd.OutputStream, sd.InputStream, sd.CallbackStop = Stream, OutputStream, InputStream, CallbackStop
sd._terminate = sd._initialize = lambda: None
sd.query_devices = lambda device=None, kind=None: DEVS if device is None and kind is None else DEVS[device or 0]
for d in DEVS:
    d["hostapi"] = 0
sd.default, sd.WasapiSettings = types.SimpleNamespace(), lambda **k: k           # Windows only
sd.query_hostapis = lambda i=None: {"name": "Windows WASAPI", "default_input_device": 0, "default_output_device": 0} if i is not None else (
    {"name": "Windows WASAPI"},)
sys.modules["sounddevice"] = sd

from PySide6.QtCore import QEvent, QEventLoop, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QFont, QFontDatabase, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox
from sketchpad import config, drums
from sketchpad.gui import dialogs, engine, theme, widgets, window
from sketchpad.project import Project


def crash(k, v, t):
    import traceback
    traceback.print_exception(k, v, t)
    os._exit(1)
sys.excepthook = crash
warnings = []
QMessageBox.warning = staticmethod(lambda parent, title, text, *a: warnings.append(text))
QMessageBox.question = staticmethod(lambda *a: QMessageBox.StandardButton.Yes)


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(cond, what, ms=15000):
    t = time.time()
    while not cond():
        assert time.time() - t < ms / 1000, f"timed out: {what}"
        wait(20)


app = QApplication([])
for family in ("Ubuntu", "Segoe UI"):      # the font of the desktop: some tests measure the width of the window
    if sys.platform != "darwin" and family in QFontDatabase.families():
        app.setFont(QFont(family))
        break
app.setStyleSheet(theme.stylesheet())
cfg = config.load()
cfg.update(jams_dir=str(tmp / "Jams"), device="Studio")
config.save(cfg)
w = window.Window()
w.show()

