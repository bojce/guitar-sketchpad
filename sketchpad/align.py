# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""How far one recording is from another in time.

The strokes are compared (where the sound gets louder), so two different guitar parts, or a
guitar and the drums, can be lined up. When both are the same sound (a copy, two microphones)
the waves themselves are compared and the answer is exact to the sample.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import butter, correlate, sosfilt

MAX_SHIFT = 0.25           # seconds; a larger distance is somebody playing something else
STEP = 0.001


@dataclass(frozen=True)
class Shift:
    seconds: float         # add this to the start of the second recording; negative = earlier
    sure: bool
    same: bool             # both are the same sound


def _strokes(x: np.ndarray, sr: int) -> np.ndarray:
    """One value per millisecond: how fast the sound gets louder there."""
    k = int(round(sr * STEP))
    y = sosfilt(butter(2, 120, "highpass", fs=sr, output="sos"), x)
    n = len(y) // k
    power = (y[: n * k].reshape(n, k) ** 2).mean(axis=1)
    smooth = np.convolve(power, np.hanning(9) / np.hanning(9).sum(), "same")
    level = np.log10(smooth + 1e-4 * smooth.max() + 1e-12)
    rise = np.maximum(0.0, np.concatenate([np.zeros(6), level[6:] - level[:-6]]))
    rise = np.convolve(rise, np.hanning(13), "same")
    return rise - rise.mean()


def _correlation(a: np.ndarray, b: np.ndarray, reach: int) -> tuple[np.ndarray, np.ndarray]:
    """(shift of b in steps, likeness -1..1) for shifts up to reach."""
    c = correlate(a, b, "full", method="fft")
    lags = np.arange(len(c)) - (len(b) - 1)
    ok = np.abs(lags) <= reach
    return lags[ok], c[ok] / (np.sqrt(float((a ** 2).sum()) * float((b ** 2).sum())) + 1e-12)


def find_shift(a: np.ndarray, b: np.ndarray, sr: int, max_shift: float = MAX_SHIFT) -> Shift:
    """a and b are the same stretch of time from two tracks, [frames, channels]. Raises ValueError
    when there is not enough to compare."""
    a, b = (np.asarray(x, np.float64).mean(axis=1) for x in (a, b))
    n = min(len(a), len(b))
    if n < sr or min(np.abs(a).max(initial=0), np.abs(b).max(initial=0)) < 1e-4:
        raise ValueError("too short")
    a, b = a[:n], b[:n]
    lags, c = _correlation(_strokes(a, sr), _strokes(b, sr), int(max_shift / STEP))
    likely = c * (1.0 - 0.3 * (np.abs(lags) * STEP / max_shift) ** 2)      # the nearer one when in doubt
    i = int(np.argmax(likely))
    t = float(lags[i])
    if 0 < i < len(c) - 1:                                                # between two steps
        l, m, r = c[i - 1], c[i], c[i + 1]
        if l - 2 * m + r < 0:
            t += 0.5 * (l - r) / (l - 2 * m + r)
    away = np.abs(lags - lags[i]) > 40
    sure = c[i] > 0.25 and c[i] > 1.15 * c[away].max(initial=0.0)
    wl, wc = _correlation(a, b, int(max_shift * sr))
    j = int(np.argmax(np.abs(wc)))
    if abs(wc[j]) > 0.7:
        return Shift(float(wl[j]) / sr, True, True)
    return Shift(float(t * STEP), bool(sure), False)
