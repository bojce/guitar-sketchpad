# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Mixing, panning, auto-level and export."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import wavio
from .project import Project, Track

TARGET_RMS_DB = {"guitar": -22.0, "bass": -22.0, "drums": -25.0, "other": -23.0}      # before 2.0 beta 6.2
TARGET_LUFS = {"guitar": -20.0, "acoustic": -20.0, "bass": -21.0, "vocal": -19.0, "keys": -21.0, "drums": -23.5,
               "other": -21.0}
REFERENCE_LUFS = -17.0     # a finished song beside a mix of several tracks
PEAK = 0.89                # the highest peak of the finished mix, -1 dBFS


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def pan_gains(pan: float) -> tuple[float, float]:
    """Constant-power pan law, unity gain per side at centre."""
    a = (max(-1.0, min(1.0, pan)) + 1.0) * math.pi / 4.0
    return math.cos(a) * math.sqrt(2.0), math.sin(a) * math.sqrt(2.0)


def render_track(project: Project, track: Track, length: int) -> np.ndarray:
    """Stereo float32 [length, 2] of one track (gain/pan/offset applied, mute ignored)."""
    out = np.zeros((length, 2), dtype=np.float32)
    data = project.load_audio(track)
    start = int(round(track.offset * project.sample_rate))
    a, b = max(0, start), min(length, start + len(data))
    if b <= a:
        return out
    seg = data[a - start: b - start]
    gl, gr = pan_gains(track.pan)
    g = db_to_lin(track.gain_db)
    if seg.shape[1] == 1:
        out[a:b, 0] = seg[:, 0] * gl * g
        out[a:b, 1] = seg[:, 0] * gr * g
    else:
        out[a:b, 0] = seg[:, 0] * gl * g
        out[a:b, 1] = seg[:, 1] * gr * g
    return out


def mixdown(project: Project, include_muted: bool = False) -> np.ndarray:
    length = int(math.ceil(project.duration(include_drums=True) * project.sample_rate))
    mix = np.zeros((length, 2), dtype=np.float32)
    for t in project.tracks:
        if t.reference or t.mute and not include_muted:
            continue
        mix += render_track(project, t, length)
    return mix * db_to_lin(project.master_db)


def _rms_db(x: np.ndarray, sr: int) -> float | None:
    """Loudness over the 'active' part of the signal (ignores silence)."""
    if x.ndim == 2:
        x = x.mean(axis=1)
    k = int(0.05 * sr)
    n = len(x) // k
    if n == 0:
        return None
    p = (x[: n * k].reshape(n, k) ** 2).mean(axis=1) + 1e-12
    db = 10 * np.log10(p)
    active = db > (db.max() - 30.0)
    if not active.any():
        return None
    return float(10 * np.log10(p[active].mean()))


def loudness(x: np.ndarray, sr: int) -> float | None:
    """How loud it sounds to the ear (LUFS) where the track plays; pauses do not count. None for
    silence. A mono track is heard from both sides, so it is measured that way."""
    if not len(x) or np.abs(x).max() < 1e-4:
        return None
    try:
        import pyloudnorm
        both = np.repeat(x.reshape(len(x), -1), 2, axis=1) if x.ndim == 1 or x.shape[1] == 1 else x
        v = pyloudnorm.Meter(sr).integrated_loudness(both.astype(np.float64))
        if math.isfinite(v):
            return float(v)
    except (ImportError, ValueError):       # not installed, or audio shorter than 400 ms
        pass
    r = _rms_db(x, sr)
    return None if r is None else r + 2.0


def auto_gain(project: Project, track: Track) -> float | None:
    """Gain (dB) with which the track sounds as loud as the others; None for silence."""
    v = loudness(project.load_audio(track), project.sample_rate)
    if v is None:
        return None
    target = REFERENCE_LUFS if track.reference else TARGET_LUFS.get(track.role, TARGET_LUFS["other"])
    return round(max(-24.0, min(24.0, target - v)), 1)


def reference_db(project: Project, track: Track) -> float:
    """The gain the window shows as 100 % / 0 dB. Worked out once for jams from older versions."""
    if track.auto_db is None:
        r = _rms_db(project.load_audio(track), project.sample_rate)          # the rule of those versions
        target = TARGET_RMS_DB.get(track.role, TARGET_RMS_DB["other"])
        track.auto_db = track.gain_db if r is None else round(max(-24.0, min(24.0, target - r)), 1)
    return track.auto_db


def auto_level(project: Project, only: Track | None = None) -> dict[str, float]:
    """Set the gain of each track so that they sound about equally loud (drums a little below)."""
    res = {}
    for t in project.tracks:
        if only is not None and t is not only:
            continue
        g = auto_gain(project, t)
        if g is None:
            continue
        t.gain_db = t.auto_db = g
        res[t.name] = t.gain_db
    return res


def make_room(project: Project) -> float:
    """Turn the whole mix down until it no longer clips. Returns the change in dB (0 or below)."""
    peak = float(np.abs(mixdown(project)).max(initial=0.0))
    if peak <= PEAK:
        return 0.0
    old = project.master_db
    project.master_db = round(math.floor((old + 20 * math.log10(PEAK / peak)) * 10) / 10, 1)
    return project.master_db - old


def export(project: Project, outdir, stems: bool = True, bits: int = 24, formats=("wav",),
           stem_format: str = "wav") -> list[Path]:
    """Write the mix in every one of the formats (wav, flac, mp3) and one aligned stereo stem per track.
    Stems are never MP3: it adds a little silence at the start. Returns written files."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    written = []
    length = int(math.ceil(project.duration(include_drums=True) * project.sample_rate))
    if length == 0:
        raise ValueError("Nothing to export.")
    mix = np.zeros((length, 2), dtype=np.float32)
    used = {"mix"}                               # mix.wav is taken; stems must not overwrite each other
    for t in project.tracks:
        if t.reference:
            continue
        r = render_track(project, t, length)
        if stems:
            peak = np.abs(r).max()
            if peak > 1.0:
                r = r / peak
            base = stem = _safe(t.name)
            i = 2
            while stem.lower() in used:
                stem, i = f"{base} {i}", i + 1
            used.add(stem.lower())
            f = outdir / f"{stem}.{stem_format}"
            wavio.write_audio(f, r, project.sample_rate, bits)
            written.append(f)
        if not t.mute:
            mix += r
    mix *= db_to_lin(project.master_db)
    peak = np.abs(mix).max()
    if peak > PEAK:
        mix *= PEAK / peak
    for fmt in formats:
        f = outdir / f"mix.{fmt}"
        wavio.write_audio(f, mix, project.sample_rate, bits)
        written.append(f)
    return written


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_ " else "_" for c in name).strip() or "track"
