# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Compare two tracks as they sound in the mix (gain and pan applied):
level, position in the stereo field, and frequency bands where they clash.

Plain numpy/scipy. Loudness uses pyloudnorm (ITU-R BS.1770) when installed,
otherwise the active-signal RMS. The thresholds are rules of thumb; the report
explains, it does not change anything.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import stft, welch

from . import mixer
from .i18n import tr
from .project import Project, Track

BANDS = [  # (name, low Hz, high Hz)
    ("20-60 Hz", 20, 60), ("60-120 Hz", 60, 120), ("120-250 Hz", 120, 250),
    ("250-500 Hz", 250, 500), ("500 Hz-1 kHz", 500, 1000), ("1-2 kHz", 1000, 2000),
    ("2-4 kHz", 2000, 4000), ("4-8 kHz", 4000, 8000), ("8-12 kHz", 8000, 12000),
    ("12-20 kHz", 12000, 20000),
]
SILENT_DB = -60.0      # frame/band quieter than this counts as silent
RELEVANT_DB = 20.0     # a band matters to a track when within this of its loudest band
CLOSE_DB = 6.0         # both tracks this close in level in the same band and side = masking
SOME_SHARE = 0.25      # band clashes in this share of the time both play: "some overlap"
STRONG_SHARE = 0.5     # ... and from this share on: "clear clash"


@dataclass
class TrackStats:
    name: str
    loudness: float            # LUFS (or dBFS RMS without pyloudnorm)
    peak_db: float
    clipping: bool             # the recording itself reached full scale (0 dBFS)
    balance_db: float          # left minus right, dB
    width: float               # 0 = mono, ~1 = very wide (side/mid energy ratio)
    channels: int
    gain_db: float = 0.0
    clip_times: list = field(default_factory=list)   # project times where the recording hit 0 dBFS
    over_after_gain: int = 0   # peaks pushed over 0 dBFS by the track gain (recording itself fine)


@dataclass
class Comparison:
    a: TrackStats
    b: TrackStats
    start: float
    end: float
    loudness_unit: str
    correlation: float         # between the two tracks' mono sums
    bands: list[dict] = field(default_factory=list)
    spectrum: dict = field(default_factory=dict)   # freqs, a_db, b_db (average, for the chart)


def _loudness(x: np.ndarray, sr: int) -> tuple[float, str]:
    try:
        import pyloudnorm  # type: ignore
        v = pyloudnorm.Meter(sr).integrated_loudness(x.astype(np.float64))
        if math.isfinite(v):
            return float(v), "LUFS"
    except (ImportError, ValueError):       # not installed, or audio shorter than 400 ms
        pass
    r = mixer._rms_db(x, sr)
    return (r if r is not None else -100.0), "dBFS RMS"


def _db(x: float) -> float:
    return 10 * math.log10(x) if x > 1e-12 else -120.0


def _stats(track: Track, x: np.ndarray, sr: int, channels: int,
           raw_peak: float | None = None) -> tuple[TrackStats, str]:
    loud, unit = _loudness(x, sr)
    peak = float(np.abs(x).max())
    l2, r2 = float((x[:, 0] ** 2).mean()), float((x[:, 1] ** 2).mean())
    mid = (x[:, 0] + x[:, 1]) / 2
    side = (x[:, 0] - x[:, 1]) / 2
    m2, s2 = float((mid ** 2).mean()), float((side ** 2).mean())
    return TrackStats(track.name, round(loud, 1), round(20 * math.log10(peak + 1e-12), 1),
                      (raw_peak if raw_peak is not None else peak) >= 0.999, round(_db(l2) - _db(r2), 1),
                      round(s2 / m2, 2) if m2 > 1e-12 else 0.0, channels), unit


def clip_events(raw: np.ndarray, sr: int, offset: float = 0.0, level: float = 0.999,
                gap: float = 0.05) -> list[float]:
    """Times (s, project timeline) where the recording reaches full scale; hits closer
    than `gap` count as one event. abs() so positive and negative peaks both count."""
    idx = np.flatnonzero((np.abs(raw) >= level).any(axis=1))
    if idx.size == 0:
        return []
    starts = idx[np.concatenate(([True], np.diff(idx) > gap * sr))]
    return [round(offset + i / sr, 2) for i in starts]


def _events(x: np.ndarray, sr: int, level: float = 1.0) -> int:
    return len(clip_events(x, sr, level=level))


def _smooth(f: np.ndarray, p: np.ndarray, frac: int = 6, n: int = 300):
    """1/frac-octave smoothed spectrum on a log grid 20 Hz - 20 kHz, in dB."""
    grid = np.geomspace(20, 20000, n)
    k = 2 ** (1 / (2 * frac))
    c = np.concatenate(([0.0], np.cumsum(p)))
    lo = np.searchsorted(f, grid / k)
    hi = np.maximum(np.searchsorted(f, grid * k), lo + 1)
    hi = np.minimum(hi, len(p))
    lo = np.minimum(lo, hi - 1)
    return grid, 10 * np.log10((c[hi] - c[lo]) / (hi - lo) + 1e-14)


def _band_levels(x: np.ndarray, sr: int) -> np.ndarray:
    """dB per [channel, band, frame] (~85 ms frames)."""
    f, _, z = stft(x.T, fs=sr, nperseg=4096, noverlap=2048, boundary=None, padded=False)
    p = np.abs(z) ** 2
    out = np.empty((x.shape[1], len(BANDS), p.shape[-1]), dtype=np.float32)
    for i, (_, lo, hi) in enumerate(BANDS):
        m = (f >= lo) & (f < hi)
        out[:, i] = 10 * np.log10(p[:, m].sum(axis=1)* 2 + 1e-12)
    return out


def compare(project: Project, a: Track, b: Track, start: float | None = None,
            end: float | None = None) -> Comparison:
    sr = project.sample_rate
    t0 = max(a.offset, b.offset, start or 0.0)
    t1 = min(project.track_end(a), project.track_end(b), end if end is not None else math.inf)
    if t1 - t0 < 1.0:
        raise ValueError(tr("{a} and {b} overlap for less than a second here.", a=a.name, b=b.name))
    length = int(math.ceil(project.end() * sr))
    i0, i1 = int(t0 * sr), int(t1 * sr)
    xa = mixer.render_track(project, a, length)[i0:i1]
    xb = mixer.render_track(project, b, length)[i0:i1]

    ra, rb = project.load_audio(a), project.load_audio(b)
    sa, unit = _stats(a, xa, sr, ra.shape[1], float(np.abs(ra).max()))
    sb, _ = _stats(b, xb, sr, rb.shape[1], float(np.abs(rb).max()))
    for st, t, raw, x in ((sa, a, ra, xa), (sb, b, rb, xb)):
        st.gain_db = t.gain_db
        st.clip_times = clip_events(raw, sr, t.offset)
        st.over_after_gain = 0 if st.clip_times else _events(x, sr)
    ma, mb = xa.mean(axis=1), xb.mean(axis=1)
    den = math.sqrt(float((ma ** 2).sum()) * float((mb ** 2).sum()))
    corr = float((ma * mb).sum()) / den if den > 0 else 0.0

    la, lb = _band_levels(xa, sr), _band_levels(xb, sr)
    rel_a = la >= la.max(axis=1, keepdims=True) - RELEVANT_DB
    rel_b = lb >= lb.max(axis=1, keepdims=True) - RELEVANT_DB
    act_a, act_b = (la > SILENT_DB) & rel_a, (lb > SILENT_DB) & rel_b
    clash = act_a & act_b & (np.abs(la - lb) < CLOSE_DB)       # [channel, band, frame]
    clash = clash.mean(axis=0)              # per side; a clash on only one side counts half
    tot_a = 10 * np.log10((10 ** (la / 10)).sum(axis=1) + 1e-12)   # per channel+frame overall
    tot_b = 10 * np.log10((10 ** (lb / 10)).sum(axis=1) + 1e-12)
    both = ((tot_a > SILENT_DB) & (tot_b > SILENT_DB)).any(axis=0)
    n_both = int(both.sum())

    bands = []
    for i, (name, lo, hi) in enumerate(BANDS):
        share = float(clash[i][both].mean()) if n_both else 0.0
        pa = 10 * np.log10((10 ** (la[:, i] / 10)).mean() + 1e-12)
        pb = 10 * np.log10((10 ** (lb[:, i] / 10)).mean() + 1e-12)
        grade = "strong" if share >= STRONG_SHARE else ("some" if share >= SOME_SHARE else "")
        bands.append({"band": name, "a_db": round(float(pa), 1), "b_db": round(float(pb), 1),
                      "clash_share": round(share, 2), "grade": grade, "clash": bool(grade)})
    nper = 8192 if sr >= 44100 else 4096
    f, pa = welch(xa.T, fs=sr, nperseg=min(nper, len(xa)))       # per channel, then
    _, pb = welch(xb.T, fs=sr, nperseg=min(nper, len(xb)))       # average power (no comb)
    fs, sa_db = _smooth(f, pa.mean(axis=0))
    _, sb_db = _smooth(f, pb.mean(axis=0))
    spec = {"freqs": fs, "a_db": sa_db, "b_db": sb_db}
    return Comparison(sa, sb, round(t0, 2), round(t1, 2), unit, round(corr, 2), bands, spec)


def _pos(s: TrackStats) -> str:
    bal = s.balance_db
    if abs(bal) < 1.0:
        where = tr("centre")
    elif bal > 0:
        where = tr("left ({db:.1f} dB louder on that side)", db=bal)
    else:
        where = tr("right ({db:.1f} dB louder on that side)", db=-bal)
    kind = tr("mono source") if s.channels == 1 else tr("stereo, width {width:.2f}", width=s.width)
    return f"{where}; {kind}"


def report(c: Comparison) -> str:
    a, b = c.a, c.b
    w = max(len(a.name), len(b.name), 10)
    lines = [tr("Comparison: {a}  vs  {b}   (overlap {start:.2f}s - {end:.2f}s, as heard in the mix: gain and pan included)",
                a=a.name, b=b.name, start=c.start, end=c.end), ""]
    lines.append(tr("Level"))
    for s in (a, b):
        clip = "  " + tr("the recording itself clipped (hit 0 dBFS)") if s.clipping else ""
        lines.append(f"  {s.name:<{w}}  {s.loudness:6.1f} {c.loudness_unit}   {tr('peak')} {s.peak_db:5.1f} dBFS{clip}")
    diff = a.loudness - b.loudness
    if abs(diff) < 1.0:
        lines.append("  " + tr("About equally loud."))
    else:
        lines.append("  " + tr("{name} is {db:.1f} dB louder.", name=a.name if diff > 0 else b.name, db=abs(diff)))
    lines += ["", tr("Position")]
    for s in (a, b):
        lines.append(f"  {s.name:<{w}}  {_pos(s)}")
    if abs(a.balance_db - b.balance_db) < 2.0:
        lines.append("  " + tr("Both sit in about the same place; panning them apart separates them."))
    lines.append("  " + tr("Similarity of the two parts (correlation): {value:+.2f}", value=c.correlation)
                 + ("  - " + tr("nearly identical, panning a copy gives no real width") if c.correlation > 0.95 else ""))
    lines += ["", tr("Frequency bands (average level in dB, share of the time they clash)")]
    lines.append(f"  {tr('band'):<13} {a.name[:12]:>12} {b.name[:12]:>12}   {tr('clash')}")
    for bd in c.bands:
        mark = {"strong": "  <- " + tr("clear clash"), "some": "  <- " + tr("some overlap")}.get(bd["grade"], "")
        lines.append(f"  {bd['band']:<13} {bd['a_db']:>12.1f} {bd['b_db']:>12.1f}   "
                     f"{bd['clash_share'] * 100:4.0f}%{mark}")
    lines.append("")
    lines.append(tr("(Counted per side: both tracks within {close:g} dB of each other in a band that matters to both. A clash on only "
                    "one side counts half, so panning apart lowers it. Some overlap from {some:.0f}% of the time, clear clash from "
                    "{strong:.0f}%.)", close=CLOSE_DB, some=SOME_SHARE * 100, strong=STRONG_SHARE * 100))
    return "\n".join(lines) + "\n"


# ---- short comments from fixed rules (no AI) ------------------------------
def _t(sec: float) -> str:
    return f"{int(sec // 60)}:{sec % 60:05.2f}"


def _times(ts: list[float], n: int = 5) -> str:
    shown = ", ".join(_t(x) for x in ts[:n])
    return shown + (tr(" and {n} more", n=len(ts) - n) if len(ts) > n else "")


def _side(s: TrackStats) -> str:
    if abs(s.balance_db) < 1.0:
        return tr("the centre")
    return tr("the left") if s.balance_db > 0 else tr("the right")


def _ranges(bands: list[dict], grade: str) -> list[str]:
    """Join neighbouring bands of one grade: 120-250 + 250-500 -> '120 Hz - 500 Hz'."""
    out, run = [], []
    for i, bd in enumerate(BANDS):
        hit = bands[i]["grade"] == grade
        if hit:
            run.append(bd)
        if run and (not hit or i == len(BANDS) - 1):
            lo, hi = run[0][1], run[-1][2]
            f = lambda v: f"{v / 1000:g} kHz" if v >= 1000 else f"{v} Hz"
            out.append(f"{f(lo)} - {f(hi)}")
            run = []
    return out


def comments(c: Comparison, gui=None) -> list[str]:
    """gui: function (track name, gain in dB) -> the level as the window shows it; when given,
    the tips are worded for the window instead of as typed commands."""
    a, b = c.a, c.b
    out = []
    diff = a.loudness - b.loudness
    if abs(diff) < 1.0:
        out.append(tr("{a} and {b} are about equally loud.", a=a.name, b=b.name))
    else:
        loud, quiet = (a, b) if diff > 0 else (b, a)
        pct = round((1 - 2 ** (-abs(diff) / 10)) * 100)
        line = tr("{quiet} is about {db:.0f} dB quieter than {loud} (sounds about {pct}% quieter).",
                  quiet=quiet.name, loud=loud.name, db=abs(diff), pct=pct)
        if abs(diff) >= 6:
            if gui:
                line += tr(" Tip: if they should be equal, set the level of {name} to about {new} (now {now}).",
                           name=quiet.name, new=gui(quiet.name, quiet.gain_db + abs(diff)),
                           now=gui(quiet.name, quiet.gain_db))
            else:
                line += (f" Tip: if they should be equal, sp set \"{quiet.name}\" "
                         f"--gain {quiet.gain_db + abs(diff):+.1f}")
        out.append(line)

    same = abs(a.balance_db - b.balance_db) < 2.0
    if same:
        how = (tr("{a} to L 50 and {b} to R 50", a=a.name, b=b.name) if gui else
               f"sp set \"{a.name}\" --pan L50 and sp set \"{b.name}\" --pan R50")
        out.append(tr("{b} sits in the same place as {a} ({side}). Tip: if they are a pair, pan them apart, "
                      "e.g. {how}.", a=a.name, b=b.name, side=_side(a), how=how))
    else:
        out.append(tr("{a} is on {side_a}, {b} on {side_b}: they are apart.",
                      a=a.name, b=b.name, side_a=_side(a), side_b=_side(b)))
    if c.correlation > 0.95:
        out.append(tr("The two parts are almost identical (a copy?). Panning a copy apart gives "
                      "no real width; a second played take does."))

    for s in (a, b):
        if s.clip_times:
            n = len(s.clip_times)
            if n == 1:
                text = tr("{name} has 1 peak that hit clipping (0 dBFS) at {times}.",
                          name=s.name, times=_times(s.clip_times))
            else:
                text = tr("{name} has {n} peaks that hit clipping (0 dBFS) at {times}.",
                          name=s.name, n=n, times=_times(s.clip_times))
            out.append(text + tr(" Tip: lower the output of the preset or the input gain and record again; "
                                 "clipping cannot be undone later."))
        elif s.over_after_gain:
            out.append(tr("{name}: the recording is fine, but its gain ({gain:+.1f} dB) pushes {n} peak(s) over "
                          "0 dBFS. The export lowers the mix, so this is only a note.",
                          name=s.name, gain=s.gain_db, n=s.over_after_gain))
    if not a.clip_times and not b.clip_times:
        out.append(tr("No clipping in either recording."))

    strong, some = _ranges(c.bands, "strong"), _ranges(c.bands, "some")
    room = tr("let one part leave room there (another voicing or octave, or EQ later in your DAW)")
    if strong:
        line = tr("They clash clearly in {bands}: both are strong and about equally loud there most of the "
                  "time, so they can mask each other.", bands=", ".join(strong))
        if same:
            line += tr(" Tip: pan them apart, or {room}.", room=room)
        else:
            line += tr(" They are already panned apart, which helps. Tip: pan them further out, or {room}.", room=room)
        out.append(line)
    if some:
        if same:
            out.append(tr("Some overlap in {bands}. Panning them apart is usually enough.", bands=", ".join(some)))
        else:
            out.append(tr("Some overlap in {bands}, normal for two parts in the same range; with them panned "
                          "apart there is nothing to fix unless one sounds hidden.", bands=", ".join(some)))
    if not strong and not some:
        out.append(tr("No frequency clash worth mentioning."))
    return out


def full_report(c: Comparison, when: str = "", gui=None) -> str:
    head = f"{c.a.name} vs {c.b.name}" + (f"   ({when})" if when else "")
    lines = [head, "=" * len(head), "", tr("Summary")]
    lines += [f"- {x}" for x in comments(c, gui)]
    lines += ["", tr("Details"), "-------"]
    return "\n".join(lines) + "\n" + report(c)


def plot(c: Comparison, path) -> bool:
    """Spectrum chart (PNG). Returns False when matplotlib is not installed."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    f, da, db = c.spectrum["freqs"], c.spectrum["a_db"], c.spectrum["b_db"]
    m = (f >= 20) & (f <= 20000)
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(10, 6.5), height_ratios=[3, 1.2])
    shade = {"strong": ("#d62728", 0.12), "some": ("#ff9f1c", 0.10)}
    for bd, (_, lo, hi) in zip(c.bands, BANDS):
        if bd["grade"]:
            col, al = shade[bd["grade"]]
            ax.axvspan(lo, hi, color=col, alpha=al, lw=0)
    ax.plot(f[m], da[m], color="#1f77b4", lw=1.4, label=c.a.name)
    ax.plot(f[m], db[m], color="#ff7f0e", lw=1.4, label=c.b.name)
    top = float(max(da[m].max(), db[m].max()))
    ax.set_ylim(top - 70, top + 5)
    ax.set_xscale("log"), ax.set_xlim(20, 20000)
    ticks = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]
    ax.set_xticks(ticks, [f"{t // 1000}k" if t >= 1000 else str(t) for t in ticks])
    ax.set_xlabel("Hz")
    ax.set_ylabel(tr("Level (dB)"))
    ax.set_title(tr("{a} vs {b}: spectrum as heard in the mix (red: clear clash, orange: some overlap)", a=c.a.name, b=c.b.name),
                 parse_math=False)
    ax.grid(True, which="both", ls="--", alpha=0.4), ax.legend(loc="lower left")
    names = [n for n, _, _ in BANDS]
    share = [bd["clash_share"] * 100 for bd in c.bands]
    colors = [{"strong": "#d62728", "some": "#ff9f1c"}.get(bd["grade"], "#999999") for bd in c.bands]
    bx.bar(range(len(names)), share, color=colors)
    bx.set_xticks(range(len(names)), names, fontsize=7)
    bx.set_ylim(0, 100), bx.set_ylabel(tr("clash, % of time"))
    bx.axhline(SOME_SHARE * 100, color="#ff9f1c", ls=":", lw=1)
    bx.axhline(STRONG_SHARE * 100, color="#d62728", ls=":", lw=1)
    bx.grid(True, axis="y", ls="--", alpha=0.4)
    fig.tight_layout()
    fig.savefig(str(path), dpi=110)
    plt.close(fig)
    return True
