# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Tempo / meter / downbeat estimation for a freely played take.

The result is a *suggestion*: guitar riffs (distorted, palm-muted, odd meters)
are hard to analyse, so the CLI/GUI always lets the user correct it.
Pure numpy/scipy, no librosa.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.signal import resample_poly

from .i18n import tr

DS_RATE = 16000
N_FFT = 512
HOP = 256


@dataclass
class Analysis:
    bpm: float
    time_sig: str
    downbeat: float               # seconds: a bar-1 downbeat
    confidence: str               # "ok" | "low"
    alt_bpm: list[float] = field(default_factory=list)
    meter_scores: dict[int, float] = field(default_factory=dict)


def _onset_envelope(x: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray, float]:
    if sr != DS_RATE:
        from math import gcd
        g = gcd(sr, DS_RATE)
        x = resample_poly(x, DS_RATE // g, sr // g)
    x = x.astype(np.float32) - np.mean(x)
    win = np.hanning(N_FFT).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(x, N_FFT)[::HOP]
    spec = []
    for i in range(0, len(frames), 2048):
        mag = np.abs(np.fft.rfft(frames[i:i + 2048] * win, axis=1)) / N_FFT
        spec.append(np.log1p(200.0 * mag).astype(np.float32))
    s = np.vstack(spec)
    env = np.maximum(0, np.diff(s, axis=0, prepend=s[:1])).sum(axis=1).astype(np.float64)
    fps = DS_RATE / HOP
    k = max(3, int(0.5 * fps))
    local = np.convolve(env, np.ones(k) / k, mode="same")
    env = np.maximum(0.0, env - local)
    if env.std() > 0:
        env /= env.std()
    # linear-amplitude onsets keep loudness accents that the log-spectral flux flattens
    amp = np.sqrt((frames.astype(np.float32) ** 2).mean(axis=1))
    lin = np.maximum(0.0, np.diff(amp, prepend=amp[:1]))
    if lin.std() > 0:
        lin = lin / lin.std()
    return env, lin, fps


def _autocorr(env: np.ndarray) -> np.ndarray:
    n = len(env)
    f = np.fft.rfft(env - env.mean(), 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[:n]
    return ac / (ac[0] + 1e-12)


def _comb_score(env: np.ndarray, period: float, phase: float) -> float:
    pos = np.arange(phase, len(env) - 1, period)
    return float(np.interp(pos, np.arange(len(env)), env).sum() / max(1, len(pos)))


def _refine(env: np.ndarray, fps: float, bpm0: float) -> tuple[float, float, float]:
    """Search around bpm0 for the best (bpm, phase_in_frames, score)."""
    best = (bpm0, 0.0, -1.0)
    for bpm in np.linspace(bpm0 * 0.96, bpm0 * 1.04, 49):
        period = 60.0 * fps / bpm
        for phase in np.arange(0, period, 0.5):
            s = _comb_score(env, period, phase)
            if s > best[2]:
                best = (float(bpm), float(phase), s)
    return best


def _snap_onset(x: np.ndarray, sr: int, t: float, window: float = 0.05) -> float:
    """Snap time t to the sharpest energy rise within +-window seconds."""
    a = max(0, int((t - window) * sr))
    b = min(len(x), int((t + window) * sr))
    if b - a < 64:
        return t
    seg = np.abs(x[a:b])
    k = max(1, int(0.001 * sr))
    e = np.convolve(seg, np.ones(k) / k, mode="same")
    d = np.diff(e)
    return (a + int(np.argmax(d))) / sr


def analyze(x: np.ndarray, sr: int, beats_per_bar: int | None = None,
            known_bpm: float | None = None) -> Analysis:
    """known_bpm: the tempo is already decided; only the meter and the first beat are looked for."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 2:
        x = x.mean(axis=1)
    if len(x) < 3 * sr:
        raise ValueError(tr("The take is too short to analyse (it needs at least 3 seconds)."))
    env, lin, fps = _onset_envelope(x, sr)
    ac = _autocorr(env)

    def ac_at(lag):
        lag = np.atleast_1d(np.asarray(lag, dtype=float))
        v = np.interp(lag, np.arange(len(ac)), ac)
        v[lag > len(ac) - 1] = 0.0
        return v

    grid = np.arange(55.0, 220.0, 0.5)
    L = 60.0 * fps / grid
    prior = np.exp(-0.5 * (np.log2(grid / 105.0) / 0.9) ** 2)
    # a good beat period repeats at multiples AND has a subdivision (eighths) at half the period
    score = (ac_at(L) + 0.5 * ac_at(2 * L) + 0.25 * ac_at(4 * L) + 0.5 * ac_at(L / 2)) * prior
    order = np.argsort(score)[::-1]
    cands: list[float] = []
    for i in order:
        b_ = float(grid[i])
        if all(abs(b_ - c) / c > 0.06 for c in cands):
            cands.append(b_)
        if len(cands) == 3:
            break

    if known_bpm:
        period = 60.0 * fps / known_bpm
        bpm = known_bpm
        phase = max(np.arange(0, period, 0.5), key=lambda ph: _comb_score(env, period, ph))
    else:
        bpm, phase, _ = _refine(env, fps, cands[0])
    period = 60.0 * fps / bpm

    # accent strength on each beat
    beat_pos = np.arange(phase, len(env) - 2, period)
    acc = np.array([lin[max(0, int(round(p)) - 1): int(round(p)) + 2].max() for p in beat_pos])
    meter_scores: dict[int, float] = {}
    best_class: dict[int, int] = {}
    if len(acc) >= 8:
        mu, sd = acc.mean(), acc.std() + 1e-9
        for n in (2, 3, 4, 5, 6, 7):
            if len(acc) < 2 * n:
                continue
            means = np.array([acc[j::n].mean() for j in range(n)])
            j = int(np.argmax(means))
            cnt = len(acc) / n
            meter_scores[n] = float((means[j] - mu) / (sd / np.sqrt(cnt)))
            best_class[n] = j
    s3, s4 = meter_scores.get(3, 0.0), meter_scores.get(4, 0.0)
    if beats_per_bar is not None:
        n, confidence = beats_per_bar, "ok"
        if n not in best_class and len(acc) >= 2 * n:
            means = np.array([acc[j::n].mean() for j in range(n)])
            best_class[n] = int(np.argmax(means))
    else:
        n = 3 if s3 > s4 * 1.15 else 4
        confidence = "ok" if max(s3, s4) > 2.5 and abs(s3 - s4) > 0.25 * max(s3, s4) else "low"
    j = best_class.get(n, 0)
    first = (phase + j * period) / fps
    # frame index -> time: frame i spans [i*HOP, i*HOP+N_FFT) -> centre
    first += (N_FFT / 2) / DS_RATE
    first = _snap_onset(x, sr, first)
    # keep downbeat inside the first bar
    bar = n * 60.0 / bpm
    while first - bar >= 0:
        first -= bar
    return Analysis(
        bpm=round(bpm, 1),
        time_sig=f"{n}/4",
        downbeat=round(first, 4),
        confidence=confidence,
        alt_bpm=[round(c, 1) for c in cands[1:]],
        meter_scores={k: round(v, 2) for k, v in meter_scores.items()},
    )
