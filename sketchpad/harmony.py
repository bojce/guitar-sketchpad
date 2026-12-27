# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Key and chords of a jam, worked out from the sound. Plain numpy/scipy, no AI.

For every beat the spectrum is explained as a sum of notes with their overtones (non-negative
least squares), so that the overtones of a low string are not taken for notes of their own.
The notes are compared with chord shapes; a chord that is held is preferred to one that jumps.
The result is a suggestion: every chord and the key carry how sure the program is.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import nnls
from scipy.signal import get_window, resample_poly

from . import mixer
from .i18n import tr
from .project import Project

SR = 12000                     # enough for the notes, light on the computer
N = 4096
HOP = 1200                     # a tenth of a second
LOW, HIGH = 28, 88             # E1 .. E6
TOP_HZ = 2600.0
QUIET_DB = -40.0               # this far below the loudest moment nobody is playing
SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
# ending of the name: how much each note above the root counts
QUALITIES = {"": {0: 1.0, 4: 0.75, 7: 0.85}, "m": {0: 1.0, 3: 0.75, 7: 0.85}, "5": {0: 1.0, 7: 0.9},
             "7": {0: 1.0, 4: 0.7, 7: 0.75, 10: 0.6}, "m7": {0: 1.0, 3: 0.7, 7: 0.75, 10: 0.6}}
EXTRA = {"": 0.0, "m": 0.0, "5": 0.0, "7": 0.035, "m7": 0.035}      # a richer name has to earn its place
MAJOR = np.array([5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 4.0])       # Temperley
MINOR = np.array([5.0, 2.0, 3.5, 4.5, 2.0, 4.0, 2.0, 4.5, 3.5, 2.0, 3.0, 3.0])


@dataclass
class Chord:
    start: float
    end: float
    root: int                      # 0 = C .. 11 = B
    quality: str                   # "", "m", "5", "7", "m7"
    sure: bool = True

    def name(self, flats: bool = False) -> str:
        return (FLAT if flats else SHARP)[self.root] + self.quality


@dataclass
class Harmony:
    chords: list[Chord] = field(default_factory=list)      # silence is a gap between them
    tonic: int | None = None
    minor: bool = False
    sure: bool = False
    other: tuple[int, bool] | None = None                  # the second best key
    only_fifths: bool = False                              # power chords: neither major nor minor
    cents: float = 0.0                                     # how far the instruments are from A = 440 Hz

    @property
    def flats(self) -> bool:
        if self.tonic is None:
            return False
        return (self.tonic + (3 if self.minor else 0)) % 12 in (5, 10, 3, 8, 1)

    def key_name(self, key: tuple[int, bool] | None = None) -> str:
        """In the language of the program: 'E minor'."""
        tonic, minor = key or (self.tonic, self.minor)
        note = (FLAT if (tonic + (3 if minor else 0)) % 12 in (5, 10, 3, 8, 1) else SHARP)[tonic]
        return tr("{note} minor", note=note) if minor else tr("{note} major", note=note)


# ---- from sound to notes ------------------------------------------------------
def to_mono(x: np.ndarray, sr: int) -> np.ndarray:
    x = x.mean(axis=1) if x.ndim == 2 else x
    g = math.gcd(sr, SR)
    return resample_poly(x, SR // g, sr // g).astype(np.float32) if sr != SR else x.astype(np.float32)


def spectra(x: np.ndarray, hop: int = HOP, size: int = N) -> np.ndarray:
    """|spectrum| [frame, bin]; frame i is centred on sample i * hop."""
    x = np.pad(x, (size // 2, size))
    win = get_window("hann", size).astype(np.float32)
    n = 1 + (len(x) - size) // hop
    out = np.empty((n, int(TOP_HZ / SR * N) + 1), dtype=np.float32)
    for i in range(n):
        out[i] = np.abs(np.fft.rfft(x[i * hop: i * hop + size] * win, N))[: out.shape[1]]
    return out / (size / 4)


def tuning(mag: np.ndarray) -> float:
    """How far the instruments are from A = 440 Hz, in semitones (-0.5 .. 0.5)."""
    m = mag[::2]
    a, b, c = m[:, :-2], m[:, 1:-1], m[:, 2:]
    k0 = int(150 * N / SR)
    hit = (b > a) & (b >= c) & (b > 0.1 * m.max(axis=1, keepdims=True)) & (b > 1e-4)
    hit[:, :k0] = False
    i, k = np.nonzero(hit)
    if len(k) < 20:
        return 0.0
    la, lb, lc = (np.log(v[i, k] + 1e-9) for v in (a, b, c))
    f = (k + 1 + 0.5 * (la - lc) / (la - 2 * lb + lc - 1e-9)) * SR / N
    dev = 12 * np.log2(f / 440.0)
    z = np.sum(b[i, k] * np.exp(2j * np.pi * dev))
    return float(np.angle(z) / (2 * np.pi)) if abs(z) > 0.25 * b[i, k].sum() else 0.0


def dictionary(shift: float = 0.0, low: int = LOW, high: int = HIGH, size: int = N) -> np.ndarray:
    """What each note looks like with its overtones [bin, note]."""
    bins = np.arange(int(TOP_HZ / SR * N) + 1)
    wide = N / size
    out = np.zeros((len(bins), high - low + 1))
    for j, n in enumerate(range(low, high + 1)):
        f0 = 440.0 * 2 ** ((n + shift - 69) / 12) * N / SR
        for k in range(1, 21):
            if f0 * k > bins[-1] + 2:
                break
            d = (bins - f0 * k) / wide
            lobe = np.where(np.abs(d) < 2, 0.5 + 0.5 * np.cos(np.pi * d / 2), 0.0)
            out[:, j] += 0.85 ** (k - 1) * lobe
    return out / np.linalg.norm(out, axis=0)


def notes_in(spec: np.ndarray, book: np.ndarray) -> np.ndarray:
    """How strong every note is in one spectrum."""
    s = np.sqrt(np.maximum(spec, 0.0))
    k = 121                                                 # even out the colour of the amplifier
    env = np.convolve(np.pad(s, k // 2, mode="edge"), np.ones(k) / k, "valid")
    s = s / (env + 0.12 * s.max() + 1e-9)
    s = np.maximum(s - 0.45, 0.0)
    return nnls(book, s, maxiter=2000)[0]


# ---- from notes to chords -------------------------------------------------------
_ROOTS = np.arange(12)


def _templates():
    names, rows = [], []
    for q, notes in QUALITIES.items():
        for r in range(12):
            v = np.zeros(12)
            for i, w in notes.items():
                v[(r + i) % 12] = w
            names.append((r, q)), rows.append(v / np.linalg.norm(v))
    return names, np.array(rows)


NAMES, TEMPLATES = _templates()


def chord_scores(act: np.ndarray, low: int = LOW) -> np.ndarray:
    """How well every chord explains the notes; the lowest strong note speaks for the root."""
    pcs = (np.arange(len(act)) + low) % 12
    chroma = np.zeros(12)
    np.add.at(chroma, pcs, act)
    if chroma.sum() <= 0:
        return np.zeros(len(NAMES))
    strong = np.flatnonzero(act > 0.3 * act.max())
    bass = np.zeros(12)
    if len(strong):
        lowest = strong[0]
        for i in range(lowest, min(len(act), lowest + 5)):
            bass[pcs[i]] += act[i]
        bass /= bass.sum() + 1e-9
    c = chroma / (np.linalg.norm(chroma) + 1e-9)
    s = TEMPLATES @ c
    # a third that is only an overtone of a distorted fifth does not make a major chord
    thirds = {}
    for r in range(12):
        own = [i for i in range(len(act)) if pcs[i] == r]
        low_root = next((i for i in own if act[i] > 0 and act[i] >= 0.5 * act[own].max()), None)
        near = act[: low_root + 24] if low_root is not None else act
        thirds[r] = [near[pcs[: len(near)] == (r + k) % 12].sum() / (chroma[r] + chroma[(r + 7) % 12] + 1e-9)
                     for k in (3, 4)]
    for i, (r, q) in enumerate(NAMES):
        s[i] += 0.16 * bass[r] - EXTRA[q]
        third = thirds[r][0 if q.startswith("m") else 1]
        if q == "5":
            most = max(thirds[r])
            s[i] += 0.10 if most < 0.12 else -0.10 if most > 0.2 else 0.0
        elif third < 0.12:
            s[i] -= 0.10
    return s


def _path(scores: np.ndarray, change: np.ndarray) -> list[int]:
    """The best row of chords, when every change costs something."""
    best, back = scores[0].copy(), []
    for i in range(1, len(scores)):
        j = int(np.argmax(best))
        stay = best >= best[j] - change[i]
        back.append(np.where(stay, np.arange(len(best)), j))
        best = np.where(stay, best, best[j] - change[i]) + scores[i]
    out = [int(np.argmax(best))]
    for b in reversed(back):
        out.append(int(b[out[-1]]))
    return out[::-1]


def beats(project: Project, a: float, b: float) -> list[tuple[float, int]]:
    """Beats of the grid between a and b as (time, number in the bar); without a tempo, half seconds."""
    secs = project.sorted_sections()
    if not secs:
        return [(t, 0) for t in np.arange(a, b, 0.5)]
    out = []
    for i, s in enumerate(secs):
        lo = -math.inf if i == 0 else s.start
        hi = secs[i + 1].start if i + 1 < len(secs) else math.inf
        n, d = s.sig()
        beat = 4.0 / d * 60.0 / s.bpm
        group = 3 if d == 8 and n % 3 == 0 else 2 if d == 8 else 1       # eighths are counted in groups
        k = math.floor((max(a, lo) - s.downbeat) / beat) // group * group
        while (t := s.downbeat + k * beat) < min(b, hi) - 1e-6:
            if t >= max(a, lo) - 0.5 * beat * group:
                out.append((max(t, 0.0), k % n // group))
            k += group
    return sorted(set(out))


def sound_of(project: Project, tracks) -> np.ndarray:
    length = int(math.ceil(project.end() * project.sample_rate))
    return to_mono(sum(mixer.render_track(project, t, length) for t in tracks), project.sample_rate)


def pitched(project: Project) -> list:
    """The tracks that can tell something about the harmony."""
    own = [t for t in project.tracks if t.kind == "audio" and not t.reference and not t.mute
           and t.role not in ("drums", "vocal")]
    return own or [t for t in project.tracks if t.kind == "audio" and not t.reference and t.role != "drums"]


def find(project: Project, tracks=None, start: float | None = None, end: float | None = None) -> Harmony:
    tracks = tracks or pitched(project)
    if not tracks:
        raise ValueError(tr("There is no recording with notes to listen to."))
    a, b = start or 0.0, min(end if end is not None else math.inf, max(project.track_end(t) for t in tracks))
    if b - a < 1.0:
        raise ValueError(tr("Less than a second to check here."))
    x = sound_of(project, tracks)
    return find_in(x[: int(b * SR)], beats(project, a, b), b)


def find_in(x: np.ndarray, grid: list[tuple[float, int]], end: float) -> Harmony:
    mag = spectra(x)
    level = 10 * np.log10((mag ** 2).sum(axis=1) + 1e-12)
    loud = level > max(level.max() + QUIET_DB, -75.0)
    if not loud.any():
        raise ValueError(tr("Nothing is heard here."))
    shift = tuning(mag[loud])
    book = dictionary(shift)
    times = [t for t, _ in grid] + [end]
    acts, scores, power = [], [], []
    for t0, t1 in zip(times, times[1:]):
        i0, i1 = int(math.ceil((t0 + 0.04) * SR / HOP)), int((t1 - 0.02) * SR / HOP) + 1
        rows = np.arange(min(i0, len(mag) - 1), max(min(i0, len(mag) - 1) + 1, min(i1, len(mag))))
        rows = rows[loud[rows]]
        if len(rows) * 2 < max(1, i1 - i0):
            acts.append(np.zeros(HIGH - LOW + 1)), scores.append(np.zeros(len(NAMES))), power.append(0.0)
            continue
        act = notes_in(mag[rows].mean(axis=0), book)
        acts.append(act), scores.append(chord_scores(act)), power.append(float(act.sum()))
    acts, scores = np.array(acts), np.array(scores)
    silent = np.array(power) <= 0
    cost = np.array([{0: 0.10}.get(n, 0.22 if n % 2 else 0.16) for _, n in grid])
    path = _path(scores, cost)

    out: list[Chord] = []
    i = 0
    while i < len(path):
        j = i
        while j + 1 < len(path) and path[j + 1] == path[i] and silent[j + 1] == silent[i]:
            j += 1
        if not silent[i]:
            act = acts[i:j + 1].sum(axis=0)
            s = chord_scores(act)
            best = path[i]
            root, q = NAMES[best]
            rivals = [v for k, v in enumerate(s) if NAMES[k][0] != root or
                      {NAMES[k][1][:1], q[:1]} == {"", "m"} or {NAMES[k][1], q} == {"", "m7"}]
            sure = s[best] > 0.86 and s[best] - max(rivals) > 0.05
            out.append(Chord(float(times[i]), float(times[j + 1]), root, q, bool(sure)))
        i = j + 1
    h = Harmony(out, cents=round(shift * 100, 0))
    if out:
        _key(h, acts)
    return h


def _key(h: Harmony, acts: np.ndarray) -> None:
    pcs = (np.arange(acts.shape[1]) + LOW) % 12
    notes = np.zeros(12)
    np.add.at(notes, pcs, acts.sum(axis=0))
    notes /= notes.sum() + 1e-9
    played = np.zeros(12)                                  # the same, as the chords say it
    roots = np.zeros(12)
    for c in h.chords:
        roots[c.root] += c.end - c.start
        for i, w in QUALITIES[c.quality].items():
            played[(c.root + i) % 12] += w * (c.end - c.start)
    played, roots = played / played.sum(), roots / roots.sum()
    mix = 0.5 * notes + 0.5 * played
    first, last = h.chords[0], h.chords[-1]
    res = []
    for r in range(12):
        for minor, prof in ((False, MAJOR), (True, MINOR)):
            v = float(np.corrcoef(np.roll(prof, r), mix)[0, 1])
            v += 0.35 * roots[r] + 0.06 * (first.root == r) + 0.05 * (last.root == r)
            home = [c.quality for c in h.chords if c.root == r]
            v += 0.05 * any(q.startswith("m") == minor and q != "5" for q in home)
            res.append((v, r, minor))
    res.sort(reverse=True)
    h.tonic, h.minor = res[0][1:]
    h.other = res[1][1:]
    h.only_fifths = all(c.quality == "5" for c in h.chords)
    h.sure = res[0][0] - res[1][0] > 0.08 and len(h.chords) > 1


# ---- words ------------------------------------------------------------------------
def bars_of(project: Project, h: Harmony, end: float) -> list[tuple[float, str]]:
    """(time, 'E5 G5') for every bar with chords in it, for the short overview."""
    from . import drums
    out = []
    for s, stop, t, bar in drums.section_bars(project, end):
        lines = []
        if t - s.start > 0.05:
            lines.append((s.start, t))
        while t < stop - 1e-6:
            lines.append((t, min(t + bar, stop)))
            t += bar
        for x, y in lines:
            here = [c for c in h.chords if min(c.end, y) - max(c.start, x) > 0.1]
            out.append((x, " ".join(c.name(h.flats) + ("" if c.sure else "?") for c in here) or "-"))
    return out


def comments(h: Harmony) -> list[str]:
    out = []
    if h.tonic is None:
        return [tr("No chords were found here.")]
    if h.sure:
        out.append(tr("The key is most likely {key}.", key=h.key_name()))
    else:
        out.append(tr("The key could be {key}, but {other} fits almost as well.", key=h.key_name(),
                      other=h.key_name(h.other)))
    time = {}
    for c in h.chords:
        time[c.name(h.flats)] = time.get(c.name(h.flats), 0.0) + c.end - c.start
    out.append(tr("Chords, most used first: {chords}.", chords=", ".join(sorted(time, key=time.get, reverse=True)[:8])))
    if h.only_fifths:
        out.append(tr("These are power chords (root and fifth), so the chords themselves are neither major nor minor."))
    doubt = sum(c.end - c.start for c in h.chords if not c.sure) / sum(time.values())
    if doubt > 0.05:
        out.append(tr("Not sure about the chords marked with ?: about {pct}% of the time.", pct=round(doubt * 100)))
    if abs(h.cents) >= 12:
        out.append(tr("The instruments are about {cents} cents {way} of standard pitch (A at 440 Hz).", cents=round(abs(h.cents)),
                      way=tr("above") if h.cents > 0 else tr("below")))
    return out


def report(project: Project, h: Harmony, when: str = "") -> str:
    head = tr("Key and chords") + f": {project.name}" + (f"   ({when})" if when else "")
    lines = [head, "=" * len(head), "", tr("Summary")] + [f"- {x}" for x in comments(h)] + ["", tr("Details"), "-------"]
    return "\n".join(lines) + "\n" + details(project, h)


def details(project: Project, h: Harmony) -> str:
    lines = []
    if project.sections and h.chords:
        lines.append(tr("Bar by bar:"))
        row, end = [], h.chords[-1].end
        for i, (t, text) in enumerate(b for b in bars_of(project, h, end) if b[0] >= h.chords[0].start - 4):
            if i % 4 == 0:
                row.append(f"  {int(t // 60)}:{t % 60:04.1f}  | ")
            row[-1] += f"{text:<12}| "
        lines += row + [""]
    lines.append(tr("Every chord:"))
    for c in h.chords:
        lines.append(f"  {int(c.start // 60)}:{c.start % 60:05.2f} - {int(c.end // 60)}:{c.end % 60:05.2f}   "
                     f"{c.name(h.flats)}{'' if c.sure else '?'}")
    lines += ["", tr("Chord names are written the international way: B is one semitone below C, Bb is two below.")]
    return "\n".join(lines) + "\n"
