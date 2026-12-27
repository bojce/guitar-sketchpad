# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Synthetic 'guitar riff' generator with known tempo/meter (for testing)."""
import numpy as np

def pluck(sr, f, dur=0.35, rng=None):
    n = int(dur * sr); t = np.arange(n) / sr
    x = sum(np.sin(2*np.pi*f*k*t) / k for k in (1, 2, 3)) * np.exp(-t * 9)
    x += (rng.standard_normal(n) * np.exp(-t * 80) * 0.5)
    return x

def riff(sr, bpm, n_beats_per_bar, bars, offset=0.37, seed=0, eighths=True):
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    out = np.zeros(int((offset + bars * n_beats_per_bar * beat + 1) * sr))
    notes = [110, 110, 146.8, 123.5, 98]
    k = 0
    for bar in range(bars):
        for b in range(n_beats_per_bar):
            for sub in ((0, 0.5) if eighths else (0,)):
                t = offset + (bar * n_beats_per_bar + b + sub) * beat + rng.normal(0, 0.004)
                vel = 1.0 if (b == 0 and sub == 0) else (0.7 if sub == 0 else 0.4)
                s = pluck(sr, notes[k % len(notes)], rng=rng) * vel
                k += 1
                i = int(t * sr)
                out[i:i+len(s)] += s[:len(out)-i]
    return (out / np.abs(out).max() * 0.5).astype(np.float32)
