# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""A plain text tablature of one track: six lines (four for a bass), frets, chord names above.

Single notes are followed one by one. Several strings at once are recognised as a chord and
written with a common way to play it, which need not be the one that was used, so a tab of
chords is a sketch and the text says so.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import nnls

from . import harmony
from .harmony import SR, N, notes_in
from .i18n import tr
from .project import Project

NOTES = harmony.SHARP
GUITAR = {"Standard (E A D G B E)": (40, 45, 50, 55, 59, 64), "Half step down (Eb)": (39, 44, 49, 54, 58, 63),
          "Drop D": (38, 45, 50, 55, 59, 64), "Whole step down (D)": (38, 43, 48, 53, 57, 62),
          "Drop C#": (37, 44, 49, 54, 58, 63), "Drop C": (36, 43, 48, 53, 57, 62),
          "Seven strings (B)": (35, 40, 45, 50, 55, 59, 64)}
BASS = {"Bass (E A D G)": (28, 33, 38, 43), "Bass, half step down (Eb)": (27, 32, 37, 42),
        "Bass, drop D": (26, 33, 38, 43), "Bass, five strings (B)": (23, 28, 33, 38, 43)}
# fret on every string from the lowest; None = not played. Names as fingered in standard tuning
OPEN = {"E": (0, 2, 2, 1, 0, 0), "Em": (0, 2, 2, 0, 0, 0), "E7": (0, 2, 0, 1, 0, 0), "Em7": (0, 2, 0, 0, 0, 0),
        "A": (None, 0, 2, 2, 2, 0), "Am": (None, 0, 2, 2, 1, 0), "A7": (None, 0, 2, 0, 2, 0), "Am7": (None, 0, 2, 0, 1, 0),
        "D": (None, None, 0, 2, 3, 2), "Dm": (None, None, 0, 2, 3, 1), "D7": (None, None, 0, 2, 1, 2),
        "Dm7": (None, None, 0, 2, 1, 1), "C": (None, 3, 2, 0, 1, 0), "C7": (None, 3, 2, 3, 1, 0),
        "G": (3, 2, 0, 0, 0, 3), "G7": (3, 2, 0, 0, 0, 1), "B7": (None, 2, 1, 2, 0, 2)}
E_SHAPE = {"": (0, 2, 2, 1, 0, 0), "m": (0, 2, 2, 0, 0, 0), "7": (0, 2, 0, 1, 0, 0), "m7": (0, 2, 0, 0, 0, 0)}
A_SHAPE = {"": (None, 0, 2, 2, 2, 0), "m": (None, 0, 2, 2, 1, 0), "7": (None, 0, 2, 0, 2, 0), "m7": (None, 0, 2, 0, 1, 0)}


@dataclass
class Event:
    time: float
    end: float
    notes: list[int]                   # MIDI numbers; one = a single note
    chord: tuple[int, str] | None = None
    sure: bool = True
    frets: list[int | None] = field(default_factory=list)
    slot: int = 0


@dataclass
class Tab:
    events: list[Event]
    tuning: tuple[int, ...]
    tuning_name: str
    text: str = ""


# ---- hearing the notes ---------------------------------------------------------------
def onsets(x: np.ndarray) -> list[float]:
    """Moments where a string is struck, seconds."""
    hop, size = 120, 512                            # 10 ms
    fr = np.lib.stride_tricks.sliding_window_view(np.pad(x, (size // 2, size)), size)[::hop]
    m = np.log1p(200 * np.abs(np.fft.rfft(fr * np.hanning(size)))[:, 3:])
    d = np.maximum(m[2:] - m[:-2], 0).mean(axis=1)
    d = np.concatenate([[0, 0], d])
    if d.max() <= 0:
        return []
    level = np.sqrt(np.convolve(x ** 2, np.ones(480) / 480, "same"))[::hop]
    k = 15
    pad = np.pad(d, k, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, 2 * k + 1)[: len(d)]
    base = np.median(win, axis=1)
    peak = np.lib.stride_tricks.sliding_window_view(np.pad(d, 4), 9)[: len(d)].max(axis=1)
    ref = np.percentile(d, 99)
    hit = (d >= peak) & (d > base + 0.18 * ref)
    out: list[float] = []
    for i in np.flatnonzero(hit):
        after = level[i: i + 8].max(initial=0)
        if after > 0.03 * level.max() and (not out or i * hop / SR - out[-1] > 0.055):
            out.append(i * hop / SR)
    return out


def yin(x: np.ndarray, lo: float, hi: float = 1400.0) -> tuple[float, float]:
    """(MIDI pitch, how far from periodic: 0 = perfectly)."""
    m = min(int(SR / lo) + 2, len(x) // 2)
    n = len(x) - m
    if m < 20 or n < 60:
        return 0.0, 1.0
    f = np.fft.rfft(x, 2 * len(x))
    head = np.fft.rfft(x[:n], 2 * len(x))
    corr = np.fft.irfft(f * np.conj(head))[:m]
    e = np.concatenate([[0], np.cumsum(x.astype(np.float64) ** 2)])
    d = np.maximum(e[n] + (e[n:n + m] - e[:m]) - 2 * corr, 0)
    c = np.ones(m)
    c[1:] = d[1:] * np.arange(1, m) / (np.cumsum(d[1:]) + 1e-12)
    a = max(2, int(SR / hi))
    below = np.flatnonzero(c[a:] < max(0.12, c[a:].min() + 0.05))
    if not len(below):
        return 0.0, 1.0
    i = a + below[0]
    while i + 1 < m and c[i + 1] < c[i]:
        i += 1
    if 0 < i < m - 1:
        p, q, r = c[i - 1], c[i], c[i + 1]
        i = i + 0.5 * (p - r) / (p - 2 * q + r + 1e-12)
    return 69 + 12 * math.log2(SR / i / 440.0), float(c[int(round(i))])


_books: dict = {}


def _book(shift: float, size: int) -> np.ndarray:
    key = (round(shift, 2), size)
    if key not in _books:
        if len(_books) > 8:
            _books.clear()
        _books[key] = harmony.dictionary(key[0], 23, 88, size)
    return _books[key]


def _spectrum(x: np.ndarray, size: int) -> np.ndarray:
    win = np.hanning(size)
    rows = [np.abs(np.fft.rfft(x[i:i + size] * win, N)) for i in range(0, max(1, len(x) - size + 1), size // 2)]
    return np.mean(rows, axis=0)[: _book(0.0, size).shape[0]] / (size / 4)


def listen(x: np.ndarray, times: list[float], end: float, lowest: int, bass: bool, shift: float = 0.0) -> list[Event]:
    top = np.abs(x).max() + 1e-9
    out = []
    for i, t in enumerate(times):
        t1 = min(times[i + 1] if i + 1 < len(times) else end, t + 1.2)
        seg = x[int((t + 0.02) * SR): int((t1 - 0.005) * SR)]
        if len(seg) < 500 or np.abs(seg).max() < 0.02 * top:
            continue
        pitch, rough = yin(seg[: int(0.25 * SR)], 440 * 2 ** ((lowest - 13 - 69) / 12))
        pitch -= shift
        size = 4096 if len(seg) >= 4096 else 2048 if len(seg) >= 2048 else 1200
        seg = seg if len(seg) >= size else np.pad(seg, (0, size - len(seg)))
        spec = _spectrum(seg, size)
        i0 = int((t - 0.01) * SR)                    # what still rings from the note before is not a new one
        if i0 >= size:
            old = x[i0 - size: i0]
            spec = np.maximum(spec - 0.8 * _spectrum(old, size), 0.05 * spec)
        act = notes_in(spec, _book(shift, size))
        ev = _decide(act, pitch, rough, lowest, bass)
        if ev:
            notes, chord, sure = ev
            out.append(Event(t, t1, notes, chord, sure))
    return out


def _decide(act, pitch, rough, lowest, bass):
    if act.max() <= 0:
        return None
    near = round(pitch)
    if bass:                                         # a bass plays one note at a time
        if rough < 0.35 and near >= lowest - 1:
            return [max(near, lowest)], None, rough < 0.15 and abs(pitch - near) < 0.35
        return [int(np.argmax(act)) + 23], None, False
    a = act / act.max()
    span = np.arange(len(a)) + 23

    def at(n):
        return float(a[n - 23]) if 0 <= n - 23 < len(a) else 0.0
    heard = near
    if near >= lowest and at(near) < 0.15 and at(near + 12) > 0.3 and at(near + 19) < 0.3:
        near += 12                                   # periodic an octave lower than it is played
    elif near < lowest or at(near) < 0.15:           # several strings together beat at a lower pitch
        near = next((int(n) for n in span[a > 0.5] if n >= lowest), near)
        rough = max(rough, 0.15)
    strong = [int(n) for n in span[a > 0.33] if lowest <= n]
    # overtones of the note itself do not count as other strings
    def own(n):
        return n - near in (0, 12, 19, 24, 28, 31, 34, 36, 38, 40)
    others = sum(a[n - 23] for n in span if not own(n) and lowest <= n <= near + 24 and a[n - 23] > 0.15
                 and abs(n - near) > 1)
    mine = sum(a[n - 23] for n in span if own(n))
    fifth = at(near + 7)
    clear = near >= lowest and (at(near) > 0.5 or at(near) > 0.7 * at(near + 12)) and (
        rough < 0.1 and fifth < 0.6 or fifth < 0.35)
    if clear and others < (0.8 if rough < 0.1 else 0.5) * mine:
        return [near], None, rough < 0.1 and abs(pitch - near) < 0.35
    s = harmony.chord_scores(np.where(span >= lowest - 1, act, 0.0), 23)
    best = int(np.argmax(s))
    root, q = harmony.NAMES[best]
    lows = [n for n in strong if n % 12 == root] or [int(n) for n in span[a > 0.1] if n >= lowest and n % 12 == root]
    if len(lows) > 1 and lows[1] == lows[0] + 12 and at(lows[0]) < 0.3 * at(lows[1]):
        lows = lows[1:]                              # the string itself is an octave higher
    if not lows:
        return ([near], None, False) if near >= lowest else None
    r = lows[0]
    if heard < lowest <= heard + 12 and (heard - root) % 12 == 0:
        r = heard + 12
    notes = [r, r + 7] + [n for n in (r + 12,) if a[n - 23] > 0.15] if q == "5" else strong
    return sorted(set(notes)), (root, q), s[best] > 0.9


# ---- from notes to strings --------------------------------------------------------------
def guess_tuning(events: list[Event], bass: bool) -> str:
    """The usual tuning whose lowest string reaches the lowest note that was heard more than once."""
    lows = sorted(e.notes[0] for e in events if e.notes and (e.chord is None or e.chord[1] == "5" and e.notes[0] >= 36))
    low = lows[min(len(lows) - 1, max(1, len(lows) // 20))] if lows else 99
    if bass:
        order = ["Bass (E A D G)", "Bass, half step down (Eb)", "Bass, drop D", "Bass, five strings (B)"]
        return next((n for n in order if BASS[n][0] <= low), order[-1])
    order = ["Standard (E A D G B E)", "Half step down (Eb)", "Drop D", "Drop C#", "Drop C", "Seven strings (B)"]
    return next((n for n in order if GUITAR[n][0] <= low), order[-1])


def _shape(e: Event, tuning: tuple[int, ...]) -> list[int | None] | None:
    root, q = e.chord
    n = len(tuning)
    if q == "5":
        r = e.notes[0]
        best = None
        for s in range(n - 1):
            f = r - tuning[s]
            if not 0 <= f <= 15:
                continue
            frets: list[int | None] = [None] * n
            frets[s] = f
            for k, note in ((1, r + 7), (2, r + 12)):
                if note in e.notes and s + k < n and 0 <= note - tuning[s + k] <= 19:
                    frets[s + k] = note - tuning[s + k]
            reach = [v for v in frets if v]
            cost = f + 8 * (max(reach, default=0) - min(reach, default=0) > 3) + 6 * (sum(v is not None for v in frets) < 2)
            if best is None or cost < best[0]:
                best = (cost, frets)
        return best and best[1]
    six = tuning[-6:]
    down = 64 - six[5]                                # the whole guitar tuned lower: the same grips
    name = NOTES[(root + down) % 12] + q
    drop = six[0] - (40 - down)
    grip = OPEN.get(name)
    if grip is None:
        e_fret, a_fret = (root - (40 - down)) % 12, (root - (45 - down)) % 12
        base, shape = (e_fret, E_SHAPE) if e_fret <= a_fret else (a_fret, A_SHAPE)
        grip = tuple(None if f is None else f + base for f in shape[q])
    grip = list(grip)
    if drop and grip[0] is not None:                  # a dropped low string is fretted higher, or left out
        grip[0] = grip[0] - drop if grip[0] - drop <= 4 + min(f for f in grip[1:] if f is not None) else None
    return [None] * (n - 6) + grip


def place(events: list[Event], tuning: tuple[int, ...]) -> None:
    """A string and a fret for every note, with as little moving of the hand as possible."""
    layers = []
    for e in events:
        if e.chord:
            f = _shape(e, tuning)
            layers.append([f] if f else [[None] * len(tuning)])
            continue
        note, opts = e.notes[0], []
        for s, o in enumerate(tuning):
            if 0 <= note - o <= 19:
                f = [None] * len(tuning)
                f[s] = note - o
                opts.append(f)
        layers.append(opts or [[None] * len(tuning)])

    def hand(f):
        v = [x for x in f if x]
        return sum(v) / len(v) if v else None

    def string(f):
        v = [i for i, x in enumerate(f) if x is not None]
        return v[0] if v else 0
    cost, back = [0.25 * (hand(f) or 0) for f in layers[0]] if layers else [], []
    for a, b in zip(layers, layers[1:]):
        new, row = [], []
        for f in b:
            h = hand(f)
            c = [cost[i] + (abs(h - hand(g)) if h is not None and hand(g) is not None else 0)
                 + 0.3 * abs(string(f) - string(g)) for i, g in enumerate(a)]
            i = int(np.argmin(c))
            new.append(c[i] + 0.25 * (h or 0)), row.append(i)
        cost, back = new, back + [row]
    if layers:
        i = int(np.argmin(cost))
        for k in range(len(layers) - 1, -1, -1):
            events[k].frets = layers[k][i]
            if k:
                i = back[k - 1][i]


# ---- the whole track -----------------------------------------------------------------------
def grid(project: Project, a: float, b: float) -> list[dict]:
    """Bars with their sixteenths: [{start, step, n, name}]. Without a tempo: two-second lines."""
    from . import drums
    if not project.sections:
        return [{"start": float(t), "step": 0.125, "n": 16, "name": "", "group": 4} for t in np.arange(a, b, 2.0)]
    out = []
    for s, stop, t, bar in drums.section_bars(project, b):
        n, d = s.sig()
        cells = n * 16 // d
        step = bar / cells
        group = 6 if d == 8 and n % 3 == 0 else 4
        name = s.name
        if t - s.start > step / 2:                                  # notes before the first bar line
            k = min(cells, math.ceil((t - s.start) / step - 0.25))
            out.append({"start": t - k * step, "step": step, "n": k, "name": name, "group": group})
            name = ""
        while t < stop - step / 2:
            out.append({"start": t, "step": step, "n": max(1, min(cells, round((stop - t) / step))), "name": name,
                        "group": group})
            t, name = t + bar, ""
    return [g for g in out if g["start"] + g["n"] * g["step"] > a + 1e-6 and g["start"] < b]


def _chords(project: Project, track, a: float, b: float) -> list:
    try:
        return harmony.find(project, [track], a, b).chords
    except ValueError:
        return []


def _agree(events: list[Event], chords: list) -> None:
    """One strum says less about a chord than the whole bar does: the bar decides which chord it is."""
    for e in events:
        if not e.chord:
            continue
        mid = (e.time + min(e.end, e.time + 0.3)) / 2
        c = next((c for c in chords if c.start <= mid < c.end), None)
        if c is None or not c.sure or c.quality == "5" and e.chord[1] == "5":
            continue
        if e.chord[1] == "5" and len(e.notes) <= 3 and c.root == e.chord[0] and e.sure:
            continue                                  # a clear power chord inside a longer chord
        e.chord, e.sure = (c.root, c.quality), True


def make(project: Project, track, start: float | None = None, end: float | None = None, tuning: str | None = None) -> Tab:
    a = max(start or 0.0, track.offset)
    b = min(end if end is not None else math.inf, project.track_end(track))
    if b - a < 1.0:
        raise ValueError(tr("Less than a second to check here."))
    x = harmony.sound_of(project, [track])[: int(b * SR)]
    x[: int(a * SR)] = 0
    if np.abs(x).max() < 1e-4:
        raise ValueError(tr("Nothing is heard here."))
    bass = track.role == "bass"
    names = BASS if bass else GUITAR
    mag = harmony.spectra(x)
    shift = harmony.tuning(mag)
    times = [t for t in onsets(x) if t >= a - 0.05]
    lowest = names[tuning][0] if tuning else (23 if bass else 35)
    events = listen(x, times, b, lowest, bass, shift)
    if not events:
        raise ValueError(tr("No notes were found here."))
    heard = [] if bass else _chords(project, track, a, b)
    _agree(events, heard)
    if tuning is None:
        tuning = guess_tuning(events, bass)
        events = listen(x, times, b, names[tuning][0], bass, shift)
        _agree(events, heard)
    bars = grid(project, a, b)
    events = _quantize(events, bars)
    place(events, names[tuning])
    t = Tab(events, names[tuning], tuning)
    t.text = _write(project, track, t, bars)
    return t


def _quantize(events: list[Event], bars: list[dict]) -> list[Event]:
    out: dict = {}
    for e in events:
        i = max((k for k, g in enumerate(bars) if g["start"] <= e.time + g["step"] / 2), default=0)
        g = bars[i]
        c = min(g["n"] - 1, max(0, round((e.time - g["start"]) / g["step"])))
        old = out.get((i, c))
        if old is None or len(e.notes) > len(old.notes) or e.end - e.time > 2 * (old.end - old.time):
            e.slot = (i, c)
            out[(i, c)] = e
    return [out[k] for k in sorted(out)]


def _write(project: Project, track, t: Tab, bars: list[dict], width: int = 100) -> str:
    n = len(t.tuning)
    flats = False
    names = [NOTES[p % 12] for p in t.tuning]
    names[-1] = names[-1].lower() if n >= 6 else names[-1]
    w = max(len(x) for x in names)
    by = {e.slot: e for e in t.events}
    used = {i for i, _ in by}
    first, last = (min(used), max(used)) if used else (0, -1)
    head = f"{project.name}: {track.name}"
    lines = [head, "=" * len(head)]
    lines.append(tr("Tuning: {name}", name=t.tuning_name) + "   " + " ".join(NOTES[p % 12] for p in t.tuning))
    if any(e.chord for e in t.events):
        lines.append(tr("The chords are a sketch: the program hears which chord it is, not how it was held."))
    lines.append(tr("Every bar is divided into sixteenths. A name with ? is a guess."))
    blocks, cur, size = [], [], 0
    prev_chord = None
    for i in range(first, last + 1):
        g = bars[i]
        rows, top = ["" for _ in range(n)], ""
        for c in range(g["n"]):
            e = by.get((i, c))
            cell = [("" if f is None else str(f)) for f in e.frets] if e else [""] * n
            k = max(2, max(len(x) for x in cell) + 1)
            name = ""
            if e and e.chord and e.chord != prev_chord or e and e.chord and c == 0:
                name = harmony.Chord(0, 0, *e.chord).name(flats) + ("" if e.sure else "?")
            if e:
                prev_chord = e.chord
            top = top.ljust(len(rows[0])) + name + (" " if name else "")
            for s in range(n):
                rows[s] += cell[s].ljust(k, "-")
        k = len(rows[0])
        if len(top.rstrip()) > k:
            rows = [r.ljust(len(top.rstrip()) + 1, "-") for r in rows]
            k = len(rows[0])
        if cur and (size + k + 1 > width or g["name"]):
            blocks.append(cur)
            cur, size = [], 0
        cur.append((g, top.rstrip(), rows))
        size += k + 2
    if cur:
        blocks.append(cur)
    for block in blocks:
        g = block[0][0]
        stamp = f"{int(max(0, g['start']) // 60)}:{max(0, g['start']) % 60:04.1f}"
        lines += ["", f"[{g['name']}] {stamp}" if g["name"] else stamp]
        tops = " " * (w + 1) + "".join(" " + top.ljust(len(rows[0])) + " " for _, top, rows in block)
        if tops.strip():
            lines.append(tops.rstrip())
        for s in range(n - 1, -1, -1):
            lines.append(names[s].ljust(w) + "|" + "|".join("-" + rows[s] for _, _, rows in block) + "|")
    return "\n".join(lines) + "\n"
