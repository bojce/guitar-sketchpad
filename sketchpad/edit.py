# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Cutting without touching the recordings.

A track that was never edited has clips = None and simply plays its file. After an edit it
is a list of clips: a piece (src, len) of a file, placed at pos. All numbers are samples;
pos counts from the track's offset. Clips of one track never overlap: what is put on top
replaces what was there. The WAV files are only ever read.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

FADE_S = 0.004             # at a cut, so that it does not click


@dataclass(frozen=True)
class Clip:
    pos: int
    file: str
    src: int
    len: int

    @property
    def end(self) -> int:
        return self.pos + self.len


def placed(project, track) -> list[Clip]:
    """The clips with pos on the project timeline."""
    o = int(round(track.offset * project.sample_rate))
    if track.clips is None:
        return [Clip(o, track.file, 0, len(project.raw_audio(track.file)))]
    return [Clip(**{**c, "pos": c["pos"] + o}) for c in track.clips]


def store(project, track, clips: list[Clip]) -> None:
    clips = sorted((c for c in clips if c.len > 0), key=lambda c: c.pos)
    first = clips[0].pos if clips else 0
    track.offset = first / project.sample_rate
    if len(clips) == 1 and clips[0].file == track.file and clips[0].src == 0 \
            and clips[0].len == len(project.raw_audio(track.file)):
        track.clips = None                          # back to the whole recording
    else:
        track.clips = [{"pos": c.pos - first, "file": c.file, "src": c.src, "len": c.len} for c in clips]


def _without(clips: list[Clip], a: int, b: int) -> list[Clip]:
    out = []
    for c in clips:
        if c.end <= a or c.pos >= b:
            out.append(c)
            continue
        if c.pos < a:
            out.append(replace(c, len=a - c.pos))
        if c.end > b:
            out.append(Clip(b, c.file, c.src + b - c.pos, c.end - b))
    return out


def split(project, track, t: float) -> bool:
    """Cut at time t. False when there is nothing to cut there."""
    x, out, done = int(round(t * project.sample_rate)), [], False
    for c in placed(project, track):
        if c.pos < x < c.end:
            out += [replace(c, len=x - c.pos), Clip(x, c.file, c.src + x - c.pos, c.end - x)]
            done = True
        else:
            out.append(c)
    if done:
        store(project, track, out)
    return done


def delete(project, track, a: float, b: float) -> None:
    """Silence between a and b; what follows stays in its place."""
    sr = project.sample_rate
    store(project, track, _without(placed(project, track), int(round(a * sr)), int(round(b * sr))))


def copy(project, track, a: float, b: float) -> list[Clip]:
    """The pieces between a and b, with pos counted from a."""
    x, y, out = int(round(a * project.sample_rate)), int(round(b * project.sample_rate)), []
    for c in placed(project, track):
        p, q = max(c.pos, x), min(c.end, y)
        if q > p:
            out.append(Clip(p - x, c.file, c.src + p - c.pos, q - p))
    return out


def paste(project, track, pieces: list[Clip], t: float, length: float) -> None:
    """Put copied pieces at t; they replace whatever is under them."""
    x = int(round(t * project.sample_rate))
    keep = _without(placed(project, track), x, x + int(round(length * project.sample_rate)))
    store(project, track, keep + [replace(c, pos=c.pos + x) for c in pieces])


def move(project, track, a: float, b: float, to: float) -> None:
    pieces = copy(project, track, a, b)
    delete(project, track, a, b)
    paste(project, track, pieces, to, b - a)


def part_at(project, track, t: float) -> tuple[float, float] | None:
    """The part under t, from cut to cut."""
    x, sr = int(round(t * project.sample_rate)), project.sample_rate
    return next(((c.pos / sr, c.end / sr) for c in placed(project, track) if c.pos <= x < c.end), None)


def compose(project, clips: list[dict]) -> np.ndarray:
    """The edited track as audio [frames, channels], starting at the track's offset."""
    if not clips:
        return np.zeros((0, 1), np.float32)
    raw = {c["file"]: project.raw_audio(c["file"]) for c in clips}
    out = np.zeros((max(c["pos"] + c["len"] for c in clips), max(r.shape[1] for r in raw.values())), np.float32)
    fade = int(FADE_S * project.sample_rate)
    for i, c in enumerate(clips):
        r = raw[c["file"]]
        seg = r[c["src"]: c["src"] + c["len"]].copy()
        n = min(fade, len(seg) // 2)
        ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
        before = clips[i - 1] if i else None
        after = clips[i + 1] if i + 1 < len(clips) else None
        if c["src"] > 0 and not (before and _joined(before, c)):
            seg[:n] *= ramp
        if c["src"] + c["len"] < len(r) and not (after and _joined(c, after)):
            seg[len(seg) - n:] *= ramp[::-1]
        out[c["pos"]: c["pos"] + len(seg)] = seg           # mono spreads over both channels
    return out


def _joined(a: dict, b: dict) -> bool:
    """A cut with nothing moved: play straight through."""
    return a["file"] == b["file"] and a["src"] + a["len"] == b["src"] and a["pos"] + a["len"] == b["pos"]
