# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Tone check of the mix (or one track): low end and high end.

Is the low end muddy or boomy, is the top harsh, how low and how high does the
sound reach, and which track causes a problem. Fixed rules, no AI; the thresholds
are rules of thumb, the ear decides. A sketch without bass or drums is not flagged
for having little low end.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import welch

from . import mixer
from .compare import _smooth, _t
from .i18n import tr
from .project import Project

# Regions (Hz). Levels are compared per octave, so a pink-noise-like balance reads 0 dB.
REGIONS = {
    "sub": (20, 60), "bass": (60, 200), "lowmid": (200, 500),
    "mid": (500, 2000), "upper": (2000, 5000), "air": (5000, 20000),
}


def region_name(k: str) -> str:
    return {"sub": tr("sub bass"), "bass": tr("bass"), "lowmid": tr("low mids"), "mid": tr("mids"),
            "upper": tr("upper mids"), "air": tr("air / top")}[k]


MUD = (10.0, 14.0)         # low mids above the mids, per octave: a bit strong / muddy
HARSH = (-3.0, 2.0)        # upper mids relative to the mids: bright / harsh
BOOMY = (10.0, 14.0)       # bass above the mids
THIN = -8.0                # bass below the mids (only with a bass or drum track)
REACH_DB = 30.0            # lowest/highest 1/3 octave still within this of the loudest one


@dataclass
class ToneCheck:
    what: str                  # "the mix" or a track name
    start: float
    end: float
    levels: dict               # region -> dB per octave relative to the mids
    lowest_hz: float
    highest_hz: float
    has_low_parts: bool        # a bass or drum track plays
    has_drums: bool
    culprits: dict = field(default_factory=dict)   # region -> (track name, share 0..1)
    spectrum: dict = field(default_factory=dict)   # freqs, db, tracks: {name: db}


def _region_db(f: np.ndarray, p: np.ndarray, lo: float, hi: float) -> float:
    m = (f >= lo) & (f < hi)
    return 10 * math.log10(float(p[m].sum()) + 1e-20)


def _psd(x: np.ndarray, sr: int):
    nper = min(8192 if sr >= 44100 else 4096, len(x))
    f, p = welch(x.T, fs=sr, nperseg=nper)
    return f, p.mean(axis=0)


def check(project: Project, track_name: str | None = None, start: float | None = None,
          end: float | None = None) -> ToneCheck:
    sr = project.sample_rate
    length = int(math.ceil((project.end() if track_name else project.duration(include_drums=True)) * sr))
    if length == 0:
        raise ValueError(tr("Nothing recorded yet."))
    if track_name:
        tracks = [project.track(track_name)]
        what = tracks[0].name
    else:
        tracks = [t for t in project.tracks if not t.mute and not t.reference]
        what = tr("the mix")
        if not tracks:
            raise ValueError(tr("All tracks are muted."))
    i0 = int((start or 0.0) * sr)
    i1 = min(length, int(end * sr)) if end is not None else length
    if (i1 - i0) < sr:
        raise ValueError(tr("Less than a second to check here."))
    rendered = {t.name: mixer.render_track(project, t, length)[i0:i1] for t in tracks}
    mix = sum(rendered.values())

    f, p = _psd(mix, sr)
    octs = {k: math.log2(hi / lo) for k, (lo, hi) in REGIONS.items()}
    raw = {k: _region_db(f, p, lo, hi) - 10 * math.log10(octs[k]) for k, (lo, hi) in REGIONS.items()}
    levels = {k: round(v - raw["mid"], 1) for k, v in raw.items()}

    grid, sdb = _smooth(f, p, frac=3)
    # Reach is judged per 1/3 octave (power in each band, not per Hz), so a normal
    # downward slope towards the highs does not cut the top off: pink noise reads flat.
    band_db = sdb + 10 * np.log10(grid)
    above = np.flatnonzero(band_db >= float(band_db.max()) - REACH_DB)
    lowest, highest = float(grid[above[0]]), float(grid[above[-1]])

    culprits, tspec = {}, {}
    if len(rendered) > 1:
        per = {n: _psd(x, sr)[1] for n, x in rendered.items()}
        for k, (lo, hi) in REGIONS.items():
            m = (f >= lo) & (f < hi)
            e = {n: float(pp[m].sum()) for n, pp in per.items()}
            tot = sum(e.values())
            if tot > 0:
                n = max(e, key=e.get)
                culprits[k] = (n, e[n] / tot)
        tspec = {n: _smooth(f, pp, frac=3)[1] for n, pp in per.items()}

    roles = {t.role for t in tracks}
    return ToneCheck(what, round(i0 / sr, 2), round(i1 / sr, 2), levels, round(lowest),
                     round(highest), bool(roles & {"bass", "drums"}), "drums" in roles,
                     culprits, {"freqs": grid, "db": sdb, "tracks": tspec})


def _hz(v: float) -> str:
    return f"{v / 1000:.1f} kHz" if v >= 1000 else f"{v:.0f} Hz"


def _who(c: ToneCheck, region: str) -> str:
    if region in c.culprits:
        n, share = c.culprits[region]
        return tr(" Most of it comes from {name} ({pct:.0f}%).", name=n, pct=share * 100)
    return ""


def comments(c: ToneCheck) -> list[str]:
    L, out, problems = c.levels, [], 0
    out.append(tr("The sound reaches down to about {low} and up to about {high}.",
                  low=_hz(c.lowest_hz), high=_hz(c.highest_hz)))

    # low end
    if L["bass"] >= BOOMY[1]:
        problems += 1
        out.append(tr("The low end is boomy: the bass region is {db:.0f} dB above the mids.", db=L["bass"])
                   + _who(c, "bass") + tr(" Tip: lower that track a little, or less bass on the "
                                          "amp/preset for it."))
    elif L["bass"] >= BOOMY[0]:
        out.append(tr("The low end is on the heavy side ({db:.0f} dB above the mids). Fine if that is the idea.",
                      db=L["bass"]) + _who(c, "bass"))
    elif c.has_low_parts and L["bass"] <= THIN:
        problems += 1
        out.append(tr("The low end is thin ({db:.0f} dB against the mids) although a bass or drum track plays. "
                      "Tip: raise the bass track a little.", db=L["bass"]))
    elif not c.has_low_parts:
        out.append(tr("No bass or drums in this sketch; the low end comes from the guitars, down to about {low}. "
                      "That is fine for a sketch.", low=_hz(c.lowest_hz)))
    else:
        out.append(tr("The low end is balanced."))
    if not c.has_drums and L["sub"] > L["bass"] - 3 and L["sub"] > -20:
        problems += 1
        out.append(tr("There is strong content below 60 Hz without drums: rumble or hum? "
                      "Tip: check cables and handling noise."))

    # low mids
    if L["lowmid"] >= MUD[1]:
        problems += 1
        out.append(tr("Muddy: the low mids (200-500 Hz) are {db:.0f} dB above the mids.", db=L["lowmid"])
                   + _who(c, "lowmid") + tr(" Tip: less bass/low mids on that part, a brighter "
                                            "voicing, or EQ later in your DAW."))
    elif L["lowmid"] >= MUD[0]:
        out.append(tr("The low mids (200-500 Hz) are a bit strong ({db:.0f} dB above the mids); it can get "
                      "muddy when more parts come in.", db=L["lowmid"]) + _who(c, "lowmid"))
    else:
        out.append(tr("Low mids are clear, no mud."))

    # top
    if L["upper"] >= HARSH[1]:
        problems += 1
        out.append(tr("Harsh: the upper mids (2-5 kHz) are {db:+.0f} dB against the mids.", db=L["upper"])
                   + _who(c, "upper") + tr(" Tip: less presence/treble on the preset, or lower that track."))
    elif L["upper"] >= HARSH[0]:
        out.append(tr("Bright: the upper mids (2-5 kHz) are close to the mids ({db:+.0f} dB). Fine unless it "
                      "tires the ear.", db=L["upper"]) + _who(c, "upper"))
    else:
        out.append(tr("The top is not harsh."))
    if not c.has_drums and c.highest_hz < 4000:
        out.append(tr("The top ends early (about {high}); normal for amp and cab sounds, it may only sound a "
                      "little dull.", high=_hz(c.highest_hz)))
    if problems == 0:
        out.append(tr("Overall: nothing to fix in the low or high end."))
    return out


def report(c: ToneCheck, when: str = "") -> str:
    head = tr("Tone check: {what}", what=c.what) + (f"   ({when})" if when else "")
    lines = [head, "=" * len(head), "", tr("Summary")]
    lines += [f"- {x}" for x in comments(c)]
    lines += ["", tr("Details"), "-------",
              tr("Checked {start} - {end}, as heard in the mix (gain and pan included).", start=_t(c.start), end=_t(c.end)),
              "", tr("Level per octave, relative to the mids (500 Hz - 2 kHz); 0 means balanced like pink noise:")]
    width = max(12, *(len(region_name(k)) for k in REGIONS))
    for k, (lo, hi) in REGIONS.items():
        who = ""
        if k in c.culprits:
            who = "   " + tr("loudest: {name} ({pct:.0f}%)", name=c.culprits[k][0], pct=c.culprits[k][1] * 100)
        lines.append(f"  {region_name(k):<{width}} {_hz(lo):>7} - {_hz(hi):<8} {c.levels[k]:+6.1f} dB{who}")
    lines += ["", tr("Lowest content: about {low};  highest: about {high}  (per 1/3 octave, within {db:g} dB of the loudest one).",
                     low=_hz(c.lowest_hz), high=_hz(c.highest_hz), db=REACH_DB),
              tr("(Rules: mud from {mud:+g} dB low mids, boomy from {boomy:+g} dB bass, bright from {bright:+g} dB and harsh from "
                 "{harsh:+g} dB upper mids. Rules of thumb; trust your ears.)", mud=MUD[0], boomy=BOOMY[0], bright=HARSH[0],
                 harsh=HARSH[1])]
    return "\n".join(lines) + "\n"


def plot(c: ToneCheck, path) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    f, db = c.spectrum["freqs"], c.spectrum["db"]
    fig, ax = plt.subplots(figsize=(10, 5))
    L = c.levels
    zones = [("lowmid", L["lowmid"] >= MUD[0], "#8c564b"), ("upper", L["upper"] >= HARSH[0], "#d62728"),
             ("bass", L["bass"] >= BOOMY[0], "#9467bd")]
    for k, flagged, col in zones:
        if flagged:
            lo, hi = REGIONS[k]
            ax.axvspan(lo, hi, color=col, alpha=0.12, lw=0, label=tr("{region} (flagged)", region=region_name(k)))
    for n, tdb in c.spectrum["tracks"].items():
        ax.plot(f, tdb, lw=0.9, alpha=0.7, label=n)
    ax.plot(f, db, color="black", lw=1.8, label=c.what)
    top = float(db.max())
    ax.axvline(c.lowest_hz, color="#555", ls=":", lw=1)
    ax.axvline(c.highest_hz, color="#555", ls=":", lw=1)
    ax.text(c.lowest_hz, top + 2, f" {_hz(c.lowest_hz)}", fontsize=8, va="bottom")
    ax.text(c.highest_hz, top + 2, f" {_hz(c.highest_hz)}", fontsize=8, va="bottom")
    ax.set_xscale("log"), ax.set_xlim(20, 20000), ax.set_ylim(top - 70, top + 8)
    ticks = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]
    ax.set_xticks(ticks, [f"{t // 1000}k" if t >= 1000 else str(t) for t in ticks])
    ax.set_xlabel("Hz"), ax.set_ylabel(tr("Level (dB)"))
    ax.set_title(tr("Tone check: {what} (dotted: lowest / highest content)", what=c.what), parse_math=False)
    ax.grid(True, which="both", ls="--", alpha=0.4), ax.legend(loc="lower left", fontsize=8)
    fig.tight_layout()
    fig.savefig(str(path), dpi=110)
    plt.close(fig)
    return True
