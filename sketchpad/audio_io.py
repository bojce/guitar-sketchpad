# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Realtime audio: device listing, record-while-playing, playback, calibration.

All sounddevice use lives here so the rest of the package works (and can be
tested) without an audio device.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import numpy as np


_ready = False


def _own_library() -> None:
    """The Linux package brings its own PortAudio; sounddevice only looks in the system."""
    import ctypes.util
    lib = Path(__file__).resolve().parents[1] / "libs" / "libportaudio.so.2"
    if lib.exists():
        find = ctypes.util.find_library
        ctypes.util.find_library = lambda name: str(lib) if name == "portaudio" else find(name)


def host_api(sd) -> int | None:
    """Windows shows every card four times, once per sound system. Only WASAPI is used there: it has
    the shortest delay and does not take the card away from other programs. None = all (elsewhere)."""
    if sys.platform != "win32":
        return None
    return next((i for i, a in enumerate(sd.query_hostapis()) if a["name"] == "Windows WASAPI"), None)


def set_up(sd) -> None:
    api = host_api(sd)
    if api is not None:
        a = sd.query_hostapis(api)
        sd.default.device = a["default_input_device"], a["default_output_device"]
        sd.default.extra_settings = sd.WasapiSettings(auto_convert=True)     # any sample rate


def _sd():
    global _ready
    try:
        if not _ready:
            _own_library()
        import sounddevice as sd  # type: ignore
        if not _ready:
            set_up(sd)
            _ready = True
        return sd
    except (ImportError, OSError) as e:
        raise RuntimeError(
            "sounddevice/PortAudio is not available. Install with:\n"
            "  sudo apt install libportaudio2 && pip install sounddevice\n"
            f"({e})"
        )


def list_devices() -> str:
    return str(_sd().query_devices())


def _resolve(device):
    """Accept None, an int, a numeric string or a name substring."""
    if device is None or device == "":
        return None
    if isinstance(device, int):
        return device
    if isinstance(device, str) and device.isdigit():
        return int(device)
    return device


def _out_channels(sd, device) -> int:
    info = sd.query_devices(device, "output") if device is not None else sd.query_devices(kind="output")
    return 2 if info["max_output_channels"] >= 2 else 1


def _wait_for_enter(stop: threading.Event) -> None:
    def w():
        try:
            input()
        except EOFError:
            pass
        stop.set()
    threading.Thread(target=w, daemon=True).start()


def record_take(playback: np.ndarray, sr: int, device=None, channels=(1,),
                start_s: float = 0.0, latency_ms: float | None = None,
                adjust_ms: float = 0.0) -> tuple[np.ndarray, dict]:
    """Play `playback` (stereo float32) from start_s while recording the input
    `channels` (1-based; one channel = mono take, two = stereo take).

    Returns (take [frames, len(channels)] aligned to the playback timeline, info). When there is
    playback, the take is shifted by the round-trip latency so that it lines up
    with what the player heard. With no playback (first take) nothing is trimmed.
    """
    sd = _sd()
    device = _resolve(device)
    if isinstance(channels, int):
        channels = (channels,)
    idx = [c - 1 for c in channels]
    n_in = max(channels)
    out_ch = _out_channels(sd, device)
    s0 = int(round(start_s * sr))
    play = np.ascontiguousarray(playback[s0:], dtype=np.float32)
    has_playback = bool(play.size and np.abs(play).max() > 1e-6)
    if out_ch == 1:
        play = play.mean(axis=1, keepdims=True).astype(np.float32)

    chunks: list[np.ndarray] = []
    pos = [0]
    problems = {"input_overflow": 0, "output_underflow": 0}

    def cb(indata, outdata, frames, time_info, status):
        if status:
            if status.input_overflow:
                problems["input_overflow"] += 1
            if status.output_underflow:
                problems["output_underflow"] += 1
        i = pos[0]
        chunk = play[i:i + frames]
        outdata[:] = 0
        outdata[:len(chunk)] = chunk
        pos[0] = i + frames
        chunks.append(indata[:, idx].copy())

    dev = None if device is None else (device, device)
    stream = sd.Stream(samplerate=sr, device=dev, channels=(n_in, out_ch),
                       dtype="float32", callback=cb)
    stop = threading.Event()
    with stream:
        in_lat, out_lat = stream.latency
        print("Recording... press Enter to stop.")
        _wait_for_enter(stop)
        while not stop.is_set():
            time.sleep(0.02)
    take = np.concatenate(chunks) if chunks else np.zeros((0, len(idx)), dtype=np.float32)

    reported_ms = (in_lat + out_lat) * 1000.0
    total_ms = (latency_ms if latency_ms is not None else reported_ms) + adjust_ms
    trim = max(0, int(round(total_ms * sr / 1000.0))) if has_playback else 0
    take = take[trim:]
    info = {"reported_latency_ms": round(reported_ms, 1), "used_latency_ms": round(total_ms, 1) if has_playback else 0.0,
            "trimmed_samples": trim, **problems}
    return take, info


def play_mix(mix: np.ndarray, sr: int, device=None, start_s: float = 0.0) -> None:
    sd = _sd()
    device = _resolve(device)
    out_ch = _out_channels(sd, device)
    data = np.ascontiguousarray(mix[int(start_s * sr):], dtype=np.float32)
    if out_ch == 1:
        data = data.mean(axis=1, keepdims=True).astype(np.float32)
    pos = [0]
    done = threading.Event()

    def cb(outdata, frames, time_info, status):
        i = pos[0]
        chunk = data[i:i + frames]
        outdata[:] = 0
        outdata[:len(chunk)] = chunk
        pos[0] = i + frames
        if pos[0] >= len(data):
            raise sd.CallbackStop

    stream = sd.OutputStream(samplerate=sr, device=device, channels=out_ch,
                             dtype="float32", callback=cb, finished_callback=done.set)
    stop = threading.Event()
    with stream:
        print("Playing... press Enter to stop.")
        _wait_for_enter(stop)
        while not done.is_set() and not stop.is_set():
            time.sleep(0.03)


def measure_loopback_latency(sr: int, device=None, in_channel: int = 1, out_channel: int = 1) -> float:
    """Round-trip latency in ms. Needs a cable from an output to the input channel."""
    sd = _sd()
    device = _resolve(device)
    out_ch = max(out_channel, _out_channels(sd, device))
    n = int(2.5 * sr)
    play = np.zeros((n, out_ch), dtype=np.float32)
    times = [int(0.3 * sr + k * 0.5 * sr) for k in range(4)]
    for t in times:
        play[t:t + 48, out_channel - 1] = 0.8
    rec = np.zeros(n, dtype=np.float32)
    pos = [0]

    def cb(indata, outdata, frames, time_info, status):
        i = pos[0]
        j = min(n, i + frames)
        outdata[:] = 0
        outdata[: j - i] = play[i:j]
        rec[i:j] = indata[: j - i, in_channel - 1]
        pos[0] = i + frames
        if i + frames >= n:
            raise sd.CallbackStop

    done = threading.Event()
    dev = None if device is None else (device, device)
    with sd.Stream(samplerate=sr, device=dev, channels=(in_channel, out_ch), dtype="float32",
                   callback=cb, finished_callback=done.set):
        done.wait(timeout=5)
    delays = []
    for t in times:
        seg = np.abs(rec[t:t + int(0.2 * sr)])
        if seg.max() < 0.02:
            continue
        delays.append(int(np.argmax(seg > seg.max() * 0.5)))
    if len(delays) < 2:
        raise RuntimeError("No test click heard on the input. Connect an output to the input "
                           "channel (loopback cable) and raise the input level.")
    return float(np.median(delays)) * 1000.0 / sr
