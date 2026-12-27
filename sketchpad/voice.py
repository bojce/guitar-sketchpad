# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Spoken commands in English, recognised on this computer.

Nothing is needed until voice commands are turned on. Then two things are downloaded into
settings/voice/: the ONNX Runtime library (from PyPI) and a small English speech model
(NVIDIA NeMo Conformer-CTC small, prepared by the sherpa-onnx project on GitHub).

A command is a short burst of speech with quiet before and after it. The model only has to say
which of a few known phrases it was, or none of them, which works far better with an accent than
writing down free speech. Talking, singing or playing goes on longer and is ignored.
"""
from __future__ import annotations

import importlib
import json
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from . import fetch
from .fetch import Stopped  # noqa: F401 (used by the dialog)

SR = 16000
COMMANDS = {                                   # what is said -> what it does
    "play": "play", "start playing": "play",
    "record": "record", "start recording": "record",
    "stop": "stop", "stop playing": "stop", "stop recording": "stop",
    "save that": "save", "save it": "save",
    "loop": "loop", "undo": "undo", "bookmark": "bookmark", "from the start": "start",
}
SHOWN = ["play", "record", "stop", "save that", "loop", "undo", "bookmark", "from the start"]
NOT_COMMANDS = ["start", "okay", "go", "no", "yes"]      # sound alike, must not do anything
SURE, APART = -8.0, 2.0                        # how close to the sound; how much better than the next one

MODEL = "sherpa-onnx-nemo-ctc-en-conformer-small"
MODEL_URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{MODEL}.tar.bz2"
MODEL_MB, LIBRARY_MB = 76, 28
FILES = ("model.int8.onnx", "tokens.txt")


def folder() -> Path:
    own = Path(__file__).resolve().parents[1] / "voice"          # the full package brings it along
    if own.is_dir():
        return own
    from .config import config_path
    return config_path().parent / "voice"


def _library_dir() -> Path:
    return folder() / f"python{sys.version_info[0]}.{sys.version_info[1]}"


def ready() -> bool:
    return all((folder() / f).exists() for f in FILES) and (_library_dir() / "onnxruntime").is_dir()


# ---- download ------------------------------------------------------------------
def _wheel() -> tuple[str, str]:
    """(address, sha256) of the ONNX Runtime file for this Python and system."""
    try:
        from packaging.tags import sys_tags                 # comes with matplotlib
        from packaging.utils import parse_wheel_filename
        from packaging.version import Version
    except ImportError:
        from pip._vendor.packaging.tags import sys_tags
        from pip._vendor.packaging.utils import parse_wheel_filename
        from pip._vendor.packaging.version import Version
    with urllib.request.urlopen("https://pypi.org/pypi/onnxruntime/json", timeout=30, context=fetch.context()) as r:
        info = json.load(r)
    tags = {t: i for i, t in enumerate(sys_tags())}
    for v in sorted((v for v in map(Version, info["releases"]) if not v.is_prerelease), reverse=True):
        found = []
        for f in info["releases"].get(str(v), []):
            if f["packagetype"] == "bdist_wheel" and not f["yanked"]:
                fits = [tags[t] for t in parse_wheel_filename(f["filename"])[3] if t in tags]
                if fits:
                    found.append((min(fits), f["url"], f["digests"]["sha256"]))
        if found:
            return min(found)[1:]
    raise OSError("there is no ONNX Runtime for this Python version yet")


def install(progress, stop=lambda: False) -> None:
    """progress(step 1 or 2, done bytes, all bytes). Safe to repeat after a failure."""
    d = folder()
    d.mkdir(parents=True, exist_ok=True)
    try:
        if not (_library_dir() / "onnxruntime").is_dir():
            url, digest = _wheel()
            whl = d / "library.whl"
            fetch.get(url, whl, lambda a, b: progress(1, a, b), stop, digest)
            tmp = d / "library.tmp"
            shutil.rmtree(tmp, ignore_errors=True)
            fetch.unpack_wheel(whl, tmp)
            shutil.rmtree(_library_dir(), ignore_errors=True)
            tmp.rename(_library_dir())
        if not all((d / f).exists() for f in FILES):
            pack = d / "model.tar.bz2"
            fetch.get(MODEL_URL, pack, lambda a, b: progress(2, a, b), stop)
            with tarfile.open(pack, "r:bz2") as t:
                for name in FILES:
                    src = t.extractfile(f"{MODEL}/{name}")
                    with open(d / (name + ".part"), "wb") as f:
                        shutil.copyfileobj(src, f)
                    (d / (name + ".part")).replace(d / name)
    finally:
        for name in ("library.whl", "library.whl.part", "model.tar.bz2", "model.tar.bz2.part"):
            (d / name).unlink(missing_ok=True)


def can_remove() -> bool:
    """Only what was downloaded, not what belongs to the package."""
    return folder().parent != Path(__file__).resolve().parents[1]


def remove() -> None:
    if can_remove():
        shutil.rmtree(folder(), ignore_errors=True)


# ---- recognition ------------------------------------------------------------------
def _mel() -> np.ndarray:
    def hz(m):
        return np.where(m < 15, m * 200 / 3, 1000 * np.exp((m - 15) * np.log(6.4) / 27))
    f = hz(np.linspace(0, 15 + np.log(8.0) / np.log(6.4) * 27, 82))
    b = np.arange(257) * SR / 512
    up = (b - f[:-2, None]) / (f[1:-1] - f[:-2])[:, None]
    down = (f[2:, None] - b) / (f[2:] - f[1:-1])[:, None]
    return np.maximum(0, np.minimum(up, down)) * (2 / (f[2:] - f[:-2]))[:, None]


class Recognizer:
    def __init__(self):
        sys.path.append(str(_library_dir()))
        try:
            ort = importlib.import_module("onnxruntime")
        finally:
            sys.path.remove(str(_library_dir()))
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = 2
        self.net = ort.InferenceSession(str(folder() / FILES[0]), opt, providers=["CPUExecutionProvider"])
        self.names = [i.name for i in self.net.get_inputs()]
        words = [line.rstrip("\n").rsplit(" ", 1)[0] for line in open(folder() / FILES[1], encoding="utf-8")]
        self.blank = len(words) - 1
        self.ids = {w: i for i, w in enumerate(words)}
        self.phrases = {p: self._spellings(p) for p in [*COMMANDS, *NOT_COMMANDS]}
        self.mel, self.win = _mel(), np.pad(np.hanning(400), 56)

    def _spellings(self, phrase: str) -> list[list[int]]:
        """Ways to put the phrase together from the pieces the model knows, the shortest ones."""
        out = []

        def go(rest, have):
            if len(out) > 60:
                return
            if not rest:
                out.append(have)
                return
            for n in range(min(len(rest), 9), 0, -1):
                if rest[:n] in self.ids:
                    go(rest[n:], have + [self.ids[rest[:n]]])
        go("\u2581" + phrase.replace(" ", "\u2581"), [])
        return sorted(out, key=len)[:12]

    def _listen(self, x: np.ndarray) -> np.ndarray:
        x = np.concatenate([x[:1], x[1:] - 0.97 * x[:-1]])
        fr = np.lib.stride_tricks.sliding_window_view(np.pad(x, 256), 512)[::160] * self.win
        f = np.log(np.abs(np.fft.rfft(fr)) ** 2 @ self.mel.T + 2 ** -24)
        f = ((f - f.mean(axis=0)) / (f.std(axis=0) + 1e-5)).T.astype(np.float32)[None]
        return self.net.run(None, {self.names[0]: f, self.names[1]: np.array([f.shape[2]], np.int64)})[0][0]

    def _fit(self, lp: np.ndarray, ids: list[int]) -> float:
        """log P(phrase | sound), CTC."""
        row = [self.blank]
        for i in ids:
            row += [i, self.blank]
        a = np.full(len(row), -np.inf)
        a[0], a[1] = lp[0, row[0]], lp[0, row[1]]
        skip = np.array([j >= 3 and j % 2 == 1 and row[j] != row[j - 2] for j in range(len(row))])
        for t in range(1, len(lp)):
            b = a.copy()
            b[1:] = np.logaddexp(b[1:], a[:-1])
            j = np.flatnonzero(skip)
            b[j] = np.logaddexp(b[j], a[j - 2])
            a = b + lp[t, row]
        return float(np.logaddexp(a[-1], a[-2]))

    def command(self, x: np.ndarray) -> str | None:
        """What was said (one of COMMANDS), or None. x: one utterance at 16 kHz."""
        x = x / (np.abs(x).max() + 1e-9) * 0.4
        lp = self._listen(np.pad(x, 4000).astype(np.float32))
        free = float(lp.max(axis=1).sum())
        score = sorted(((max(self._fit(lp, s) for s in ways) - free, p) for p, ways in self.phrases.items()), reverse=True)
        best, phrase = score[0]
        does = COMMANDS.get(phrase)
        if does is None or best < SURE:
            return None
        next_best = next(v for v, p in score if COMMANDS.get(p) != does)
        return phrase if best - next_best >= APART else None


# ---- finding the words in the sound ---------------------------------------------------
class Ears:
    """Cuts short utterances out of the microphone signal. feed() returns a finished one or None."""
    STEP = 320                 # 20 ms
    LEAST, MOST, REST = 0.22, 1.9, 0.36         # seconds: shortest, longest, quiet after the last sound

    def __init__(self):
        self.left = np.zeros(0, np.float32)
        self.past: list[np.ndarray] = []            # the last moments, with the running utterance in them
        self.levels: list[float] = []               # dB, about 4 s
        self.on = self.off = 0
        self.level = -90.0

    def feed(self, x: np.ndarray) -> np.ndarray | None:
        x = np.concatenate([self.left, x])
        got = None
        n = len(x) // self.STEP
        for i in range(n):
            got = self._step(x[i * self.STEP:(i + 1) * self.STEP]) or got if got is None else got
        self.left = x[n * self.STEP:]
        return got[0] if got else None

    def _step(self, b: np.ndarray):
        db = 10 * np.log10(float((b ** 2).mean()) + 1e-10)
        self.level = db
        self.levels = (self.levels + [db])[-200:]
        floor = float(np.percentile(self.levels, 15))
        loud = db > max(floor + 11, -58.0)
        self.past.append(b)
        if not self.on:
            self.past = self.past[-12:]
            if loud:
                self.on, self.off = 1, 0
            return None
        self.on += 1
        self.off = 0 if loud else self.off + 1
        sec = self.STEP / SR
        if self.on * sec > self.MOST + self.REST:            # somebody talks, sings or plays
            if self.off * sec >= self.REST:
                self.on = 0
            self.past = self.past[-12:]
            return None
        if self.off * sec < self.REST:
            return None
        spoken, self.on = (self.on - self.off) * sec, 0
        out = np.concatenate(self.past)
        return (out,) if spoken >= self.LEAST else None


def to_16k(x: np.ndarray, sr: int) -> np.ndarray:
    from math import gcd
    g = gcd(sr, SR)
    return x if sr == SR else resample_poly(x, SR // g, sr // g).astype(np.float32)
