# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""What the program knows about a jam, in words and numbers: for the "Explain" question that
the player pastes into an AI chat, and for the MCP connection. Never any audio."""
from __future__ import annotations

import json

import numpy as np

from . import mixer
from .i18n import tr
from .project import Project, role_name

_loud: dict = {}


def track_loudness(project: Project, track) -> float | None:
    """LUFS of a recording before the level slider; measured once per version of its audio."""
    data = project.load_audio(track)
    key = (id(project), track.file)
    mark = (id(data), len(data))
    if _loud.get(key, (None,))[0] != mark:
        if len(_loud) > 200:
            _loud.clear()
        _loud[key] = (mark, mixer.loudness(data, project.sample_rate) if len(data) else None)
    return _loud[key][1]


def pan_text(pan: float) -> str:
    v = round(abs(pan) * 100)
    return "0" if not v else f"{'L' if pan < 0 else 'R'} {v}"


def mix_numbers(project: Project) -> dict:
    """Loudness and peak of the whole mix as it would be exported, before anything is turned down."""
    x = mixer.mixdown(project)
    v = mixer.loudness(x, project.sample_rate) if len(x) else None
    peak = float(np.abs(x).max(initial=0.0))
    return {"loudness_lufs": None if v is None else round(v, 1),
            "peak_dbfs": round(20 * np.log10(peak), 1) if peak > 1e-6 else None}


def jam(project: Project, measure: bool = True) -> dict:
    """The jam as plain data."""
    p = project
    tracks = []
    for i, t in enumerate(p.tracks, 1):
        d = {"number": i, "name": t.name, "instrument": t.role,
             "made_by": "program (drums)" if t.kind == "drums" else "recording",
             "level_db": round(t.gain_db - mixer.reference_db(p, t), 1), "pan": pan_text(t.pan), "muted": t.mute,
             "start_s": round(t.offset, 3), "end_s": round(p.track_end(t), 3),
             "channels": "stereo" if p.load_audio(t).shape[1] > 1 else "mono", "reference_track": t.reference}
        if measure:
            v = track_loudness(p, t)
            d["loudness_in_mix_lufs"] = None if v is None else round(v + t.gain_db, 1)
        tracks.append(d)
    out = {"name": p.name, "length_s": round(p.duration(include_drums=True), 2), "notes": p.notes,
           "status": p.status, "tags": list(p.tags), "mix_level_db": round(p.master_db, 1), "tracks": tracks,
           "sections": [{"name": s.name, "start_s": round(s.start, 3), "tempo_bpm": s.bpm, "meter": s.time_sig}
                        for s in p.sorted_sections()],
           "bookmarks": [{"time_s": round(m.time, 2), "text": m.text} for m in sorted(p.markers, key=lambda m: m.time)]}
    if measure and any(not t.reference for t in p.tracks):
        out["mix"] = mix_numbers(p)
    return out


def question(project: Project, about: str, report: str) -> str:
    """Ready to paste into any AI chat."""
    ask = {
        "compare": tr("Explain what this comparison of two tracks means: are they equally loud, do they stand in each other's way, "
                      "and in which frequencies."),
        "check": tr("Explain what this check of the low and high end means: which frequencies stand out, how that is heard, "
                    "and what is fine as it is."),
        "harmony": tr("Explain the key and the chords: which scale fits them, which chords could come next, and where the "
                      "program may have heard wrong."),
    }[about]
    j = jam(project)
    lines = [tr("I record guitar ideas with the program Guitar SketchPad. Below is what the program measured."), "", ask, "",
             tr("Write for somebody who plays but is not a sound engineer. Explain every number you use (dB, LUFS, Hz) in one "
                "sentence. Then give me at most three things to try, the most important first: level, position left or right, "
                "the tone on the amplifier, or how the part is played. If something cannot be known from these numbers, say so."),
             "", "--- " + tr("The jam") + " ---", f"{j['name']}, {j['length_s']:g} s"]
    for s in j["sections"]:
        lines.append(f"{s['name']}: {s['start_s']:g} s, {s['tempo_bpm']:g} BPM, {s['meter']}")
    for t in j["tracks"]:
        v = t["loudness_in_mix_lufs"]
        lines.append(f"- {t['name']} ({role_name(t['instrument']).lower()}): {tr('level')} {t['level_db']:+.1f} dB, {tr('position')} {t['pan']}"
                     + (f", {v:g} LUFS" if v is not None else "") + (f", {tr('muted')}" if t["muted"] else "")
                     + (f", {tr('reference track, not in the mix')}" if t["reference_track"] else ""))
    m = j.get("mix", {})
    if m.get("loudness_lufs") is not None:
        lines.append(f"{tr('The whole mix')}: {m['loudness_lufs']:g} LUFS, {tr('peak')} {m['peak_dbfs']:g} dBFS")
    return "\n".join(lines) + "\n\n--- " + tr("The report") + " ---\n" + report.strip() + "\n"


def as_json(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, indent=1)
