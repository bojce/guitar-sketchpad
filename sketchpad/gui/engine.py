# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Live audio for the window: play and record with levels that can change while it runs.

The mix is made in the audio callback from the raw takes, so moving a slider is heard
at once. Latency handling is the same as in audio_io.record_take.
"""
from __future__ import annotations

import re
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass

import numpy as np

from .. import mixer
from ..audio_io import _sd, host_api, set_up
from ..i18n import tr

# ALSA helper devices that only confuse; "System default" covers them.
_HIDDEN = re.compile(r"^(default|sysdefault|dmix|dsnoop|samplerate|speexrate|speex|lavrate|upmix|vdownmix|"
                     r"front|rear|side|center_lfe|surround\d+|iec958|spdif|hdmi|oss|null|a52|usbstream)\b")
METER_FRAMES = 1024
BACK_SECONDS = 60          # how much is kept for "save what I just played"
QUIET = 10 ** (-50 / 20)   # below this nobody is playing


class AudioError(RuntimeError):
    """An audio problem worded for the person using the program."""


class TooFewInputs(AudioError):
    pass


@dataclass(frozen=True)
class Voice:
    """One track as the mixer sees it."""
    data: np.ndarray           # [frames, 1 or 2]
    start: int                 # position on the timeline, samples
    left: float
    right: float


def voice(project, track, silent: bool = False) -> Voice:
    gl, gr = mixer.pan_gains(track.pan)
    g = 0.0 if track.mute or silent else mixer.db_to_lin(track.gain_db)
    return Voice(project.load_audio(track), int(round(track.offset * project.sample_rate)), gl * g, gr * g)


# ---- devices -------------------------------------------------------------
def short_name(name: str) -> str:
    """'Studio: USB Audio (hw:2,0)' -> 'Studio: USB Audio'. The number can change
    after a restart, so it is not stored."""
    return re.sub(r"\s*\(hw:\d+,\d+\)$", "", name)


before_refresh: list = []                  # called before all streams are closed


def refresh() -> None:
    """Look for devices again (PortAudio only does that when it starts). Only when nothing plays."""
    for fn in before_refresh:
        fn()
    sd = _sd()
    sd._terminate()
    sd._initialize()
    set_up(sd)


def input_devices() -> list[dict]:
    """Devices that can record: [{'index', 'name', 'value', 'inputs'}]."""
    api = host_api(_sd())
    devs = [(i, d) for i, d in enumerate(_sd().query_devices()) if d["max_input_channels"] > 0
            and (api is None or d["hostapi"] == api) and not _HIDDEN.match(d["name"])]
    shorts = [short_name(d["name"]) for _, d in devs]
    return [{"index": i, "name": s if shorts.count(s) == 1 else d["name"],
             "value": s if shorts.count(s) == 1 else d["name"], "inputs": d["max_input_channels"]}
            for (i, d), s in zip(devs, shorts)]


def refused_cards() -> list[str]:
    """Windows only: cards that are connected but set to a sound format they do not take. PortAudio then lists them in
    WASAPI without a name and without channels; DirectSound still knows the name. "" = the name is not known."""
    if sys.platform != "win32":
        return []
    try:
        sd = _sd()
        api, devs = host_api(sd), list(sd.query_devices())
        mine = [d["name"].strip() for d in devs if d["hostapi"] == api]
        if api is None or all(mine):
            return []
        direct = next((i for i, a in enumerate(sd.query_hostapis()) if a["name"] == "Windows DirectSound"), None)
        lost = [d for d in devs if d["hostapi"] == direct and "(" in d["name"] and d["name"] not in mine]
        names = [d["name"] for d in lost if d["max_input_channels"] > 0] or [d["name"] for d in lost]
        return sorted(set(names)) or [""]
    except Exception:                      # this only explains another problem, it must not make one
        return []


def refused_text() -> str:
    """What to do about such a card, or an empty text."""
    cards = refused_cards()
    if not cards:
        return ""
    name = ", ".join(f"\u201c{c}\u201d" for c in cards if c)
    return ((tr("The audio card {name} is plugged in, but Windows has set it to a sound format it does not accept, so it cannot be used.", name=name) if name else
             tr("An audio card is plugged in, but Windows has set it to a sound format it does not accept, so it cannot be used.")) + "\n\n" +
            tr("What to do: open the Windows sound settings, find the card under Recording, then Properties > Advanced, and choose 48000 Hz. The "
               "same under Playback. Then press Look again. If the card is still not in the list, try 44100 Hz and the other formats "
               "offered there in the same way.") + "\n\n" +
            tr("If there is nothing to choose there: in Device Manager right-click the card, Uninstall device (leave the box for the driver "
               "unticked), unplug the card and plug it in again."))


_noted: list[str] = [""]


def note(problem) -> None:
    """An audio problem goes to settings/last-run.log, with the devices as the sound system lists them."""
    text = f"{type(problem).__name__}: {problem}" if isinstance(problem, Exception) else str(problem)
    if text == _noted[0]:                  # the same again, for example at every start of listening
        return
    _noted[0] = text
    lines = [f"{time.strftime('%Y-%m-%d %H:%M:%S')}  audio: {text}"]
    try:
        sd = _sd()
        apis = [a["name"] for a in sd.query_hostapis()]
        lines += [f"    {i:3} {apis[d['hostapi']]}: {d['name']!r}, in {d['max_input_channels']}, out {d['max_output_channels']}, "
                  f"{d.get('default_samplerate', 0):.0f} Hz" for i, d in enumerate(sd.query_devices())]
    except Exception as e:
        lines.append(f"    no list of devices: {e}")
    try:
        print("\n".join(lines), file=sys.stderr, flush=True)
    except (OSError, ValueError, AttributeError):
        pass


def find_device(value) -> int | None:
    """Setting (None, number, full name or part of it) -> device number."""
    if value is None or value == "":
        return None
    if isinstance(value, int) or str(value).isdigit():
        return int(value)
    api = host_api(_sd())
    devs = [(i, d["name"]) for i, d in enumerate(_sd().query_devices()) if api is None or d["hostapi"] == api]
    v = str(value).lower()
    for test in (lambda n: n == v, lambda n: short_name(n) == v, lambda n: all(w in n for w in v.split())):
        hits = [i for i, n in devs if test(n.lower())]
        if hits:
            with_input = [i for i in hits if _sd().query_devices(i)["max_input_channels"] > 0]
            return (with_input or hits)[0]
    if refused := refused_text():
        raise AudioError(refused)
    raise AudioError(tr("The audio device \"{value}\" was not found. Is it plugged in and switched on? You "
                "can pick another one in Options > Audio device.", value=value))


def _friendly(e: Exception) -> AudioError:
    if isinstance(e, AudioError):
        return e
    if refused := refused_text():
        return AudioError(f"{refused}\n\n({e})")
    return AudioError(tr("The audio device could not be opened. Another program may be using it, or it was "
                "unplugged. You can pick another one in Options > Audio device.\n\n({e})", e=e))


def _moment(info, field: str, otherwise: float) -> float:
    """When the first sample of this block is heard or was played, on this computer's clock."""
    now = time.monotonic()
    try:
        there, current = getattr(info, field), info.currentTime
        if there > 0 and current > 0 and abs(there - current) < 2.0:
            return now + there - current
    except AttributeError:
        pass
    return now + otherwise


def _runs(heard: list[tuple[float, int]], sr: int) -> list[tuple[float, float, float]]:
    """Playing without a jump, as (from, to, position at the start); moments in seconds."""
    out: list[list] = []
    for t, pos in heard:
        last = out[-1] if out else None
        if last and abs((pos - last[2]) / sr - (t - last[0])) < 0.05:
            last[1] = t
            last[3].append(t - pos / sr)
        else:
            if last and t - last[1] < 0.3:
                last[1] = t                        # it went on until the jump
            out.append([t, t, pos, [t - pos / sr]])
    return [(float(np.median(d)) + pos / sr, b, pos) for a, b, pos, d in out if b - a > 0.3]


def _length(run) -> float:
    return run[1] - run[0]


def _sound(x: np.ndarray, sr: int) -> tuple[int, int] | None:
    """From a moment before the first sound to a moment after the last one."""
    k = sr // 20
    n = len(x) // k
    if n == 0:
        return None
    loud = np.flatnonzero(np.sqrt((x[: n * k].reshape(n, -1) ** 2).mean(axis=1)) > QUIET)
    if not len(loud):
        return None
    return max(0, loud[0] * k - sr // 4), min(len(x), (loud[-1] + 1) * k + sr // 2)


class Engine:
    """States: 'idle', 'play', 'record', 'listen' (level meter only)."""

    def __init__(self, sample_rate: int = 48000):
        self.sr = sample_rate
        self.state = "idle"
        self.voices: tuple[Voice, ...] = ()
        self.volume = 1.0          # listening only
        self.master = 1.0          # level of the mix, also in the export
        self.out_peak = np.zeros(2)
        self._stream = None
        self.loop: tuple[int, int] | None = None     # samples; playing only
        self._wrapped = False
        self._pos = 0
        self._end = 0
        self._ended = threading.Event()
        self._out_latency = 0.0
        self.problems = 0
        self._back = None                                # the stream that keeps the last minute
        self._back_chunks: deque = deque()               # (first sample, audio, moment it was played)
        self._back_count = 0
        self.back_meter = np.zeros(1)
        self._heard: deque = deque(maxlen=60000)         # (moment it was heard, position), one per block
        self._reset_take(1)

    def _reset_take(self, n: int) -> None:
        self._chunks: list[np.ndarray] = []
        self.rec_start = 0.0
        self.meter = np.zeros(n)          # highest level since the window last read it
        self.rec_peaks: list[float] = []  # one value per METER_FRAMES, for the live waveform
        self._acc, self._acc_n = 0.0, 0

    # ---- information for the window ----
    @property
    def position(self) -> float:
        """What is heard right now, in seconds."""
        t, lp = self._pos / self.sr - self._out_latency, self.loop
        if self.state == "play" and lp and self._wrapped and t < lp[0] / self.sr:
            t = max(lp[0] / self.sr, t + (lp[1] - lp[0]) / self.sr)      # still the end of the last round
        return max(self.rec_start if self.state == "record" else 0.0, t)

    def set_loop(self, loop: tuple[float, float] | None) -> None:
        self.loop = (int(loop[0] * self.sr), int(loop[1] * self.sr)) if loop else None
        self._wrapped = False

    @property
    def ended(self) -> bool:
        """Playback reached the end, or the device went away."""
        return self._ended.is_set() or (self._stream is not None and not self._stream.active)

    @property
    def recorded_seconds(self) -> float:
        return len(self.rec_peaks) * METER_FRAMES / self.sr

    def read_meter(self) -> np.ndarray:
        m, self.meter = self.meter, np.zeros_like(self.meter)
        return m

    def read_out_peak(self) -> np.ndarray:
        m, self.out_peak = self.out_peak, np.zeros(2)
        return m

    def seek(self, t: float) -> None:
        self._pos = max(0, int(t * self.sr))
        self._wrapped = False

    # ---- audio thread ----
    def _play_block(self, out: np.ndarray) -> None:
        """The next piece of the jam; with a loop it jumps back exactly on the sample."""
        i = 0
        while i < len(out):
            lp = self.loop
            limit = lp[1] if lp and self._pos < lp[1] else self._end
            n = min(len(out) - i, limit - self._pos)
            if n <= 0:
                if not lp:
                    self._mix(out[i:])                     # past the end: silence, the caller stops
                    return
                self._pos, self._wrapped = lp[0], True
                self._log(i)
                continue
            a = self._pos
            self._mix(out[i:i + n])
            if lp and lp[0] <= a < lp[1]:                  # 2 ms down and up at the seam, no click
                k = np.arange(a, a + n)
                g = np.minimum(1.0, (lp[1] - k) / 96)
                if self._wrapped:
                    g = np.minimum(g, (k - lp[0]) / 48)
                out[i:i + n] *= g[:, None].astype(np.float32)
                if self._pos == lp[1]:
                    self._pos, self._wrapped = lp[0], True
                    self._log(i + n)
            i += n
    def _mix(self, out: np.ndarray) -> None:
        a = self._pos
        n = len(out)
        buf = np.zeros((n, 2), dtype=np.float32)
        for v in self.voices:
            i0, i1 = max(a, v.start), min(a + n, v.start + len(v.data))
            if i1 <= i0 or (v.left == 0 and v.right == 0):
                continue
            seg = v.data[i0 - v.start: i1 - v.start]
            buf[i0 - a: i1 - a, 0] += seg[:, 0] * v.left
            buf[i0 - a: i1 - a, 1] += seg[:, -1] * v.right
        buf *= self.master
        if n:
            self.out_peak = np.maximum(self.out_peak, np.abs(buf).max(axis=0))
        buf *= self.volume
        np.clip(buf, -1.0, 1.0, out=buf)
        if out.shape[1] == 1:
            out[:, 0] = buf.mean(axis=1)
        else:
            out[:] = 0
            out[:, :2] = buf
        self._pos = a + n

    def _take_in(self, x: np.ndarray, keep: bool) -> None:
        level = np.abs(x).max(axis=0) if len(x) else np.zeros(x.shape[1])
        self.meter = np.maximum(self.meter, level)
        if not keep:
            return
        self._chunks.append(x)
        i = 0
        while i < len(x):
            k = min(METER_FRAMES - self._acc_n, len(x) - i)
            self._acc = max(self._acc, float(np.abs(x[i:i + k]).max()))
            self._acc_n += k
            i += k
            if self._acc_n == METER_FRAMES:
                self.rec_peaks.append(self._acc)
                self._acc, self._acc_n = 0.0, 0

    # ---- control ----
    def _open(self, make):
        """Open a stream; if that fails, look for devices once more (just plugged in) and retry."""
        sd = _sd()
        for attempt in (0, 1):
            stream = None
            try:
                stream = make(sd)
                stream.start()
                return stream
            except Exception as e:       # PortAudioError, ValueError from device lookup, AudioError
                if stream is not None:
                    stream.close(ignore_errors=True)
                if attempt or isinstance(e, TooFewInputs):
                    note(e.__cause__ or e)
                    raise _friendly(e) from e
                self.stop_back()             # looking again closes every stream
                refresh()

    @staticmethod
    def _output(sd, dev):
        """(output device, channels): the same device if it can play, else the system default."""
        if dev is not None and (d := sd.query_devices(dev))["max_output_channels"] < 1:
            # Windows lists the two directions of a card apart: "Microphone (Card)", "Speakers (Card)"
            card = d["name"].partition(" (")[2]
            dev = next((i for i, o in enumerate(sd.query_devices()) if card and o["max_output_channels"] > 0
                        and o["hostapi"] == d["hostapi"] and o["name"].partition(" (")[2] == card), None)
        info = sd.query_devices(dev, "output") if dev is not None else sd.query_devices(kind="output")
        return dev, (2 if info["max_output_channels"] >= 2 else 1)

    @staticmethod
    def _check_inputs(sd, dev, channels) -> None:
        info = sd.query_devices(dev, "input") if dev is not None else sd.query_devices(kind="input")
        if info["max_input_channels"] < max(channels):
            raise TooFewInputs(tr("This device has only {count} input channel(s), but channel {channel} is needed. "
                "Choose Mono, or another channel in Options > Audio device.", count=info['max_input_channels'], channel=max(channels)))

    def play(self, device, start: float, end: float) -> None:
        self.stop()
        self._ended.clear()
        self._pos, self._end = int(start * self.sr), int(end * self.sr)
        self._wrapped = False

        def make(sd):
            dev, ch = self._output(sd, find_device(device))

            def cb(outdata, frames, time_info, status):
                self._block_at = _moment(time_info, "outputBufferDacTime", self._out_latency)
                self._log(0)
                self._play_block(outdata)
                if self._pos >= self._end and not self.loop:
                    raise sd.CallbackStop
            return sd.OutputStream(samplerate=self.sr, device=dev, channels=ch, dtype="float32",
                                   callback=cb, finished_callback=self._ended.set)
        self._stream = self._open(make)
        self._out_latency = float(self._stream.latency)
        self.state = "play"

    # ---- the last minute ----
    def _log(self, i: int) -> None:
        if self._back is not None:
            self._heard.append((self._block_at + i / self.sr, self._pos))

    def start_back(self, device, channels: tuple[int, ...]) -> None:
        """Keep the last minute of the input, also while the jam is playing."""
        self.stop_back()
        idx = [c - 1 for c in channels]

        def make(sd):
            dev = find_device(device)
            self._check_inputs(sd, dev, channels)

            def cb(indata, frames, time_info, status):
                x = indata[:, idx].copy()
                self._back_chunks.append((self._back_count, x, _moment(time_info, "inputBufferAdcTime",
                                                                       -self._back_latency - frames / self.sr)))
                self._back_count += len(x)
                while self._back_count - self._back_chunks[0][0] - len(self._back_chunks[0][1]) >= BACK_SECONDS * self.sr:
                    self._back_chunks.popleft()
                self.back_meter = np.maximum(self.back_meter, np.abs(x).max(axis=0))
            return sd.InputStream(samplerate=self.sr, device=dev, channels=max(channels), dtype="float32",
                                  latency="high", callback=cb)
        self.clear_back()
        self.back_meter = np.zeros(len(channels))
        self._back_latency = 0.0
        self._back = self._open(make)
        self._back_latency = float(self._back.latency)

    def stop_back(self) -> None:
        stream, self._back = self._back, None
        if stream is not None:
            try:
                stream.abort()
            except Exception:              # the device is gone
                pass
            stream.close(ignore_errors=True)

    def clear_back(self) -> None:
        self._back_chunks.clear(), self._heard.clear()

    @property
    def back_on(self) -> bool:
        return self._back is not None

    @property
    def back_lost(self) -> bool:
        return self._back is not None and not self._back.active

    @property
    def back_seconds(self) -> float:
        c = list(self._back_chunks)
        return min(BACK_SECONDS, (c[-1][0] + len(c[-1][1]) - c[0][0]) / self.sr) if c else 0.0

    def read_back_meter(self) -> np.ndarray:
        m, self.back_meter = self.back_meter, np.zeros_like(self.back_meter)
        return m

    def grab(self, latency_ms=None, adjust_ms=0.0) -> tuple[np.ndarray, float | None] | None:
        """What was just played: (take, start). Played along with the jam, it gets the place where it
        was heard; otherwise start is None and silence before and after is left out. None = silence."""
        chunks, heard = list(self._back_chunks), list(self._heard)
        if not chunks:
            return None
        sr, first = self.sr, chunks[0][0]
        data = np.concatenate([c[1] for c in chunks])
        zero = float(np.median([at - (n - first) / sr for n, _, at in chunks]))     # moment of data[0]
        runs = _runs(heard, sr)
        if runs:
            # what the driver says about delays is corrected by what was measured, as in a normal take
            late = 0.0
            if latency_ms is not None:
                late = latency_ms / 1000.0 - (self._back_latency + self._out_latency)
            late += adjust_ms / 1000.0
            i = -1
            if len(runs) > 1 and _length(runs[-1]) < 0.5 * _length(runs[-2]) and runs[-1][0] - runs[-2][1] < 0.3:
                i = -2                     # the loop has just started again: the round before is meant
            t0, t1, pos = runs[i]
            a, b = (int(round((t - zero + late) * sr)) for t in (t0, t1))
            after = data[max(0, int(round((runs[-1][1] - zero + late) * sr))):]
            if len(after) < 5 * sr or _sound(after, sr) is None:
                skip = max(0, -a)
                take = data[a + skip: max(0, b)]
                return (take, (pos + skip) / sr) if _sound(take, sr) else None
            data = after                   # the jam was stopped and something new was played
        s = _sound(data, sr)
        return (data[s[0]:s[1]], None) if s else None

    def record(self, device, channels: tuple[int, ...], start: float, latency_ms=None, adjust_ms=0.0) -> None:
        self.stop(), self.stop_back()
        self._ended.clear()
        idx = [c - 1 for c in channels]
        self._latency_setting = (latency_ms, adjust_ms)

        def make(sd):
            self._reset_take(len(channels))
            self.rec_start = start
            self.problems = 0
            self._pos = int(round(start * self.sr))
            dev = find_device(device)
            self._check_inputs(sd, dev, channels)
            out, ch = self._output(sd, dev)

            def cb(indata, outdata, frames, time_info, status):
                if status and (status.input_overflow or status.output_underflow):
                    self.problems += 1
                self._mix(outdata)
                self._take_in(indata[:, idx].copy(), True)
            return sd.Stream(samplerate=self.sr, device=(dev, out), channels=(max(channels), ch),
                             dtype="float32", callback=cb, finished_callback=self._ended.set)
        # with something to hear, the take is shifted by the round trip; a first take is not trimmed
        s0 = int(round(start * self.sr))
        self._has_playback = any(v.left + v.right > 0 and v.start + len(v.data) > s0 for v in self.voices)
        self._stream = self._open(make)
        self._out_latency = float(self._stream.latency[1])
        self.state = "record"

    def listen(self, device, channels: tuple[int, ...]) -> None:
        """Input level only, for the audio device window."""
        self.stop(), self.stop_back()
        self._ended.clear()
        idx = [c - 1 for c in channels]

        def make(sd):
            self._reset_take(len(channels))
            dev = find_device(device)
            self._check_inputs(sd, dev, channels)
            return sd.InputStream(samplerate=self.sr, device=dev, channels=max(channels), dtype="float32",
                                  callback=lambda d, n, t, s: self._take_in(d[:, idx].copy(), False))
        self._stream = self._open(make)
        self.state = "listen"

    def stop(self) -> np.ndarray | None:
        """Stop. After recording returns the take [frames, channels], lined up with the tracks."""
        stream, state = self._stream, self.state
        self._stream, self.state = None, "idle"
        if stream is None:
            return None
        latency = stream.latency if state == "record" else None
        try:
            if state == "record":
                stream.stop()
            else:
                stream.abort()
        except Exception:                  # the device is gone; what was recorded is still here
            pass
        stream.close(ignore_errors=True)
        if state != "record":
            return None
        take = np.concatenate(self._chunks) if self._chunks else np.zeros((0, len(self.meter)), np.float32)
        self._chunks = []
        if self._has_playback:
            measured, adjust = self._latency_setting
            ms = (measured if measured is not None else sum(latency) * 1000.0) + adjust
            take = take[max(0, int(round(ms * self.sr / 1000.0))):]
        return take
