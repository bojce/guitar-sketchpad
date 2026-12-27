# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Synthesised basic drum kit and a simple pattern generator per section."""
from __future__ import annotations

import math

import numpy as np
from scipy.signal import butter, oaconvolve, sosfilt

from .project import Project, Section

# Patterns in eighth-note steps per bar: (kicks, snares{step: velocity}, hats)
# Keyed by time signature. bpm everywhere is quarter notes per minute.
PATTERNS = {
    "4/4": ([0, 4], {2: 1.0, 6: 1.0}, 8),
    "3/4": ([0], {2: 0.55, 4: 1.0}, 6),
    "2/4": ([0], {2: 1.0}, 4),
    "5/4": ([0, 6], {4: 1.0, 8: 1.0}, 10),
    "6/8": ([0], {3: 1.0}, 6),
    "7/8": ([0, 4], {2: 0.8, 5: 1.0}, 7),
    "12/8": ([0, 6], {3: 1.0, 9: 1.0}, 12),
}


def _kick(sr: int) -> np.ndarray:
    n = int(0.35 * sr)
    t = np.arange(n) / sr
    f = 45 + 90 * np.exp(-t * 28)
    phase = 2 * np.pi * np.cumsum(f) / sr
    body = np.sin(phase) * np.exp(-t * 11)
    click = np.random.default_rng(1).standard_normal(n) * np.exp(-t * 450) * 0.25
    return (body + click).astype(np.float32) * 0.95


def _snare(sr: int) -> np.ndarray:
    n = int(0.25 * sr)
    t = np.arange(n) / sr
    rng = np.random.default_rng(2)
    noise = rng.standard_normal(n)
    noise = np.diff(noise, prepend=0.0)          # tilt towards highs
    tone = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 28)
    return ((noise * 0.45 * np.exp(-t * 20) + tone * 0.5) * 0.9).astype(np.float32)


def _hat(sr: int) -> np.ndarray:
    n = int(0.06 * sr)
    t = np.arange(n) / sr
    noise = np.random.default_rng(3).standard_normal(n)
    noise = np.diff(np.diff(noise, prepend=0.0), prepend=0.0)  # strong highs
    return (noise * np.exp(-t * 90) * 0.18).astype(np.float32)


def _add(buf: np.ndarray, snd: np.ndarray, pos: int, vel: float) -> None:
    if pos >= len(buf) or pos + len(snd) <= 0:
        return
    a = max(0, pos)
    b = min(len(buf), pos + len(snd))
    buf[a:b] += snd[a - pos: b - pos] * vel


def _pattern(sig: str):
    if sig in PATTERNS:
        return PATTERNS[sig]
    n, d = (int(v) for v in sig.split("/"))
    steps = n * 2 if d == 4 else n
    return [0], {steps // 2: 1.0}, steps


# General MIDI drum notes (channel 10). Any GM drum instrument understands them.
GM_NOTES = {"kick": 36, "snare": 38, "hat": 42}


def close_enough(s: Section) -> float:
    """Two hits closer than this (s) are one hit played twice, not a rhythm: a quarter of a
    beat, at most 0.12 s."""
    return min(0.12, 15.0 / s.bpm)


def section_bars(project: Project, total: float):
    """Yield (section, end, first_bar_time, bar_seconds) for each section.
    Bars are anchored on the section's downbeat; the first bar is the first bar line at or
    after the section start, or one just before it (a downbeat found a hair early).
    Where a section follows with a bar line of its own, the section before it ends a moment
    earlier, so a bar or a hit almost on the same spot is not doubled."""
    rows = []
    for s in project.sorted_sections():
        kicks, snares, steps = _pattern(s.time_sig)
        bar = steps * 60.0 / s.bpm / 2.0
        tol = close_enough(s) if s.start > 0.12 else 0.0
        m = math.ceil((s.start - s.downbeat - tol) / bar - 1e-6)
        rows.append((s, s.downbeat + m * bar, bar))
    for i, (s, first, bar) in enumerate(rows):
        end = total
        if i + 1 < len(rows):
            nxt, nfirst, _ = rows[i + 1]
            end = min(nxt.start, nfirst)
            if nfirst < total:
                end = min(end, nfirst - close_enough(s))
        yield s, end, first, bar


def nearest_beat(section: Section, t: float) -> tuple[float, bool]:
    """The beat of this section's grid nearest to t, and whether it is the first of a bar."""
    n, d = section.sig()
    beat = 4.0 / d * 60.0 / section.bpm
    k = round((t - section.downbeat) / beat)
    return section.downbeat + k * beat, k % n == 0


def full_length(project: Project) -> float:
    """How long the drums are: they finish the bar in which the last recording ends and play one
    more, so the ending is not cut off; bars asked for before recording count when they are longer.
    Drums made only for some parts end with the last part."""
    parts = project.drum_parts
    if parts and all(b is not None for _, b in parts):
        return max(b for _, b in parts)
    end = project.duration()
    if end > 0 and project.sections:
        s = project.sorted_sections()[-1]
        bar = s.bar_seconds()
        end = max(end, s.downbeat + (math.ceil((end - s.downbeat) / bar - 0.05) + 1) * bar)
    return max(end, project.planned())


def whole_bars(project: Project, a: float, b: float, total: float) -> tuple[float, float]:
    """The range moved to the nearest bar lines, at least one bar long."""
    lines = {total}
    for s, end, t, bar in section_bars(project, total):
        lines.add(s.start)
        while t < end - 1e-6:
            lines.add(t)
            t += bar
    lines = sorted(lines)
    i = min(range(len(lines)), key=lambda k: abs(lines[k] - a))
    j = min(range(len(lines)), key=lambda k: abs(lines[k] - b))
    if i == len(lines) - 1 and i:
        i -= 1
    return lines[i], lines[max(j, min(i + 1, len(lines) - 1))]


def playing(project: Project, total: float) -> list[tuple[float, float]]:
    """Where the drums play, on whole bars of the present tempo."""
    if project.drum_parts is None:
        return [(-math.inf, math.inf)]
    out = []
    for a, b in project.drum_parts:
        x, y = whole_bars(project, a, total if b is None else b, total)
        out.append((x if a > 0 else -math.inf, math.inf if b is None else y))
    return out


def set_part(project: Project, a: float, b: float, on: bool) -> None:
    """Drums on or off between a and b; everywhere else they stay as they are."""
    a, b = whole_bars(project, a, b, max(b, full_length(project)))
    if b >= full_length(project) - 1e-3 and project.drum_parts is None:
        b = math.inf
    old = [[0.0, math.inf]] if project.drum_parts is None else \
        [[x, math.inf if y is None else y] for x, y in project.drum_parts]
    if a <= max(0.0, project.sorted_sections()[0].downbeat) + 1e-3:
        a = 0.0
    parts = [[x, min(y, a)] for x, y in old] + [[max(x, b), y] for x, y in old]
    if on:
        parts.append([a, b])
    joined: list[list[float]] = []
    for x, y in sorted(p for p in parts if p[1] - p[0] > 0.01):
        if joined and x <= joined[-1][1] + 0.01:
            joined[-1][1] = max(joined[-1][1], y)
        else:
            joined.append([x, y])
    project.drum_parts = None if joined == [[0.0, math.inf]] else \
        [[round(x, 4), None if y == math.inf else round(y, 4)] for x, y in joined]


def drum_hits(project: Project, total: float) -> list[tuple[float, str, float]]:
    """The drum part as a list of (time_s, 'kick'|'snare'|'hat', velocity 0..1)."""
    hits = []
    parts = playing(project, total)
    for s, end, t0, bar in section_bars(project, total):
        kicks, snares, steps = _pattern(s.time_sig)
        step_sec = 60.0 / s.bpm / 2.0                   # one eighth note
        while t0 < end - 1e-6:
            for step in range(steps):
                t = t0 + step * step_sec
                if t >= end - 1e-6 or not any(a - 1e-6 <= t < b - 1e-6 for a, b in parts):
                    continue
                accent = 1.0 if step == 0 else 0.75
                hits.append((t, "hat", accent * (0.9 if step % 2 == 0 else 0.55)))
                if step in kicks:
                    hits.append((t, "kick", 1.0))
                if step in snares:
                    hits.append((t, "snare", snares[step]))
            t0 += bar
    return hits


def _total(project: Project, total_seconds: float | None) -> float:
    if not project.sections:
        raise ValueError("No sections defined. Run 'analyze --apply' or 'section add' first.")
    total = total_seconds if total_seconds is not None else full_length(project)
    if total <= 0:
        raise ValueError("Nothing recorded yet.")
    return total


def render_drums(project: Project, total_seconds: float | None = None) -> np.ndarray:
    """Return the drum take covering the whole timeline: mono when dry, stereo with room."""
    sr = project.sample_rate
    total = _total(project, total_seconds)
    room = max(0.0, min(1.0, project.drum_room))
    key = (sr, total, tuple((s.start, s.bpm, s.time_sig, s.downbeat) for s in project.sorted_sections()),
           tuple(playing(project, total)))
    if key not in _last:                         # keep the last one: the room slider only mixes it again
        _last.clear()
        _last[key] = [_render_dry(project, total), None]
    dry, wet = _last[key]
    if room == 0.0:
        return dry.copy()
    if wet is None:
        wet = _last[key][1] = _room(dry, sr)
    out = dry[:, None] * (1.0 - 0.45 * room) + wet * (0.9 * room)
    out *= math.sqrt(float((dry ** 2).mean()) / (float((out ** 2).mean()) + 1e-12))   # same loudness
    peak = np.abs(out).max()
    return (out * (0.95 / peak) if peak > 0.95 else out).astype(np.float32)


_last: dict = {}


def _room(dry: np.ndarray, sr: int) -> np.ndarray:
    """The same drums heard only through a medium room, stereo, about as loud as the dry ones."""
    rng = np.random.default_rng(7)
    n = int(0.9 * sr)
    t = np.arange(n) / sr
    ir = rng.standard_normal((n, 2)) * np.exp(-t * 7.5)[:, None] * np.minimum(1.0, t / 0.012)[:, None]
    ir = sosfilt(butter(2, [160, 6500], "bandpass", fs=sr, output="sos"), ir, axis=0)
    for ms, g in ((7, .9), (11, .75), (17, .6), (23, .5), (31, .4)):     # first reflections off the walls
        for ch in (0, 1):
            ir[int((ms + ch * 1.7) * sr / 1000), ch] += g * 3.0
    wet = np.stack([oaconvolve(dry, ir[:, c].astype(np.float32))[:len(dry)] for c in (0, 1)], axis=1)
    level = math.sqrt(float((wet ** 2).mean()) + 1e-12)
    return (wet * (math.sqrt(float((dry ** 2).mean())) / level)).astype(np.float32)


def _render_dry(project: Project, total: float) -> np.ndarray:
    sr = project.sample_rate
    buf = np.zeros(int(math.ceil((total + 0.5) * sr)), dtype=np.float32)
    sounds = {"kick": _kick(sr), "snare": _snare(sr), "hat": _hat(sr)}
    for t, inst, vel in drum_hits(project, total):
        _add(buf, sounds[inst], int(round(t * sr)), vel)
    peak = np.abs(buf).max()
    if peak > 0.95:
        buf *= 0.95 / peak
    return buf[: int(math.ceil(total * sr))]
