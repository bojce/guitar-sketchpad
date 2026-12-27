# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Drum part as a Standard MIDI File (type 1) with the tempo and meter of every section.

Track 1 holds the tempo map, time signatures and section markers; track 2 the
drum notes on MIDI channel 10 (General MIDI: kick 36, snare 38, closed hi-hat 42),
so any GM drum instrument plays it. Time 0 of the file is time 0 of the project,
which is also where every exported stem starts, so the notes line up with the
audio. Where the grid has a gap that is not a whole bar (before the first
downbeat, or where a section starts mid-bar), a short filler bar in x/16 is
written with its tempo adjusted, so that every section starts on a bar line.
"""
from __future__ import annotations

import math
import struct
from pathlib import Path

from . import drums
from .project import Project

PPQ = 960
NOTE_TICKS = PPQ // 4                 # notes last a sixteenth (drums ignore note length)
MIN_GAP = 0.02                        # gaps shorter than this (s) get no filler bar


def _vlq(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def _chunk(kind: bytes, data: bytes) -> bytes:
    return kind + struct.pack(">I", len(data)) + data


def _track(events: list[tuple[int, int, bytes]]) -> bytes:
    """events: (tick, order, raw bytes without delta). Sorted, delta-encoded, end-of-track added."""
    events = sorted(events, key=lambda e: (e[0], e[1]))
    data, last = bytearray(), 0
    for tick, _, raw in events:
        data += _vlq(tick - last) + raw
        last = tick
    data += _vlq(0) + b"\xff\x2f\x00"
    return _chunk(b"MTrk", bytes(data))


def _meta(kind: int, payload: bytes) -> bytes:
    return bytes([0xFF, kind]) + _vlq(len(payload)) + payload


def tempo_map(project: Project, total: float) -> list[dict]:
    """Bar-aligned segments: dicts with t (s), tick, qpm, num, den, label.
    Each segment starts on a bar line and keeps one tempo and meter."""
    segs: list[dict] = []
    t = 0.0

    def add(t0, qpm, num, den, label=""):
        segs.append({"t": t0, "qpm": qpm, "num": num, "den": den, "label": label})

    def filler(t0, t1, qpm):
        n = max(1, round((t1 - t0) / (60.0 / qpm / 4)))   # whole sixteenths at the section tempo
        label = ""
        if segs and abs(segs[-1]["t"] - t0) < 1e-6:       # section had no complete bar: filler replaces it
            label = segs.pop()["label"]
        add(t0, n / 4 * 60.0 / (t1 - t0), n, 16, label)

    for s, end, first_bar, bar in drums.section_bars(project, total):
        if first_bar >= end - 1e-6:
            continue                                       # section shorter than its first bar line
        prev = segs[-1] if segs else None
        gap = first_bar - t
        if prev is None:
            if gap > MIN_GAP:
                filler(0.0, first_bar, s.bpm)              # pickup before the first downbeat
        elif abs(gap - _bar_len(prev)) > 1e-3:
            filler(t, first_bar, prev["qpm"])              # cut last bar + wait for the next bar line
        n, d = s.sig()
        add(first_bar, s.bpm, n, d, s.name)
        lines = math.floor((end - first_bar) / bar - 1e-6) + 1
        t = first_bar + (lines - 1) * bar                  # last bar line inside the section
    if not segs:
        raise ValueError("No sections defined. Run 'analyze --apply' or 'section add' first.")

    tick = round(segs[0]["t"] * segs[0]["qpm"] / 60.0 * PPQ)   # tiny pickup (< MIN_GAP) without filler
    for i, seg in enumerate(segs):
        seg["tick"] = tick
        if i + 1 < len(segs):
            tick += round((segs[i + 1]["t"] - seg["t"]) * seg["qpm"] / 60.0 * PPQ)
    return segs


def _bar_len(seg: dict) -> float:
    return seg["num"] * (4.0 / seg["den"]) * 60.0 / seg["qpm"]


def seconds_to_tick(segs: list[dict], t: float) -> int:
    seg = segs[0]
    for s in segs:
        if s["t"] <= t + 1e-9:
            seg = s
        else:
            break
    return seg["tick"] + round((t - seg["t"]) * seg["qpm"] / 60.0 * PPQ)


def tick_to_seconds(segs: list[dict], tick: int) -> float:
    seg = segs[0]
    for s in segs:
        if s["tick"] <= tick:
            seg = s
        else:
            break
    return seg["t"] + (tick - seg["tick"]) * 60.0 / seg["qpm"] / PPQ


def write_drum_midi(project: Project, path, total: float | None = None) -> Path:
    total = drums._total(project, total)
    segs = tempo_map(project, total)
    conductor = [(0, 0, _meta(0x03, project.name.encode("utf-8")))]
    for seg in segs:
        us = max(1, min(0xFFFFFF, round(60_000_000 / seg["qpm"])))
        conductor.append((seg["tick"], 1, _meta(0x51, us.to_bytes(3, "big"))))
        dd = int(math.log2(seg["den"]))
        conductor.append((seg["tick"], 2, _meta(0x58, bytes([seg["num"], dd, 24, 8]))))
        if seg["label"]:
            conductor.append((seg["tick"], 3, _meta(0x06, seg["label"].encode("utf-8"))))

    notes = [(0, 0, _meta(0x03, b"Drums"))]
    for t, inst, vel in drums.drum_hits(project, total):
        tick = seconds_to_tick(segs, t)
        key = drums.GM_NOTES[inst]
        v = max(1, min(127, round(vel * 110)))
        notes.append((tick, 2, bytes([0x99, key, v])))
        notes.append((tick + NOTE_TICKS, 1, bytes([0x89, key, 0])))   # note-offs before new note-ons

    header = _chunk(b"MThd", struct.pack(">HHH", 1, 2, PPQ))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + _track(conductor) + _track(notes))
    return path
