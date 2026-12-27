# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""The jam as a project for a big studio program: REAPER (.rpp) and Ardour (.ardour).

Every track arrives as it was recorded, with its cuts as separate parts, its own fader and pan,
the tempo and meter of every section, and the bookmarks. Nothing is mixed together, so the work
goes on where the sketch stopped. Each project is a folder with its own copy of the recordings.

Both programs place audio by sample (Ardour) or second (REAPER), so nothing moves when the tempo
is changed there later. Reference tracks stay out, as in every export.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree as ET

from . import drums, edit, midi, mixer, wavio
from .i18n import tr
from .project import Project, Track

SUPER = 282_240_000                      # Ardour counts time in these per second
TICKS = 1920                             # and music in these per quarter note
FADER_MAX_DB = 6.0
ARDOUR_VERSION = 7000                    # understood by Ardour 7, 8 and 9
COLORS = {"guitar": 0xF39237, "acoustic": 0xE0C068, "bass": 0xA98BF0, "vocal": 0xEE7FA0, "keys": 0x8FD06A,
          "drums": 0x45BFAE, "other": 0x64A8EE}


@dataclass
class Part:
    """A piece of a recording on the timeline, in samples."""
    pos: int
    file: str
    src: int
    len: int
    fade_in: int
    fade_out: int


def tracks(project: Project) -> list[Track]:
    return [t for t in project.tracks if not t.reference]


def parts(project: Project, track: Track) -> list[Part]:
    """The parts as they sound here: a cut gets the same short fade as in edit.compose."""
    out, fade = [], int(edit.FADE_S * project.sample_rate)
    clips = edit.placed(project, track)
    for i, c in enumerate(clips):
        whole = len(project.raw_audio(c.file))
        joined = i > 0 and _joined(clips[i - 1], c), i + 1 < len(clips) and _joined(c, clips[i + 1])
        n = min(fade, c.len // 2)
        p = Part(c.pos, c.file, c.src, c.len, n if c.src > 0 and not joined[0] else 0,
                 n if c.src + c.len < whole and not joined[1] else 0)
        if p.pos < 0:                                    # before the start: neither program shows it
            p.src, p.len, p.pos = p.src - p.pos, p.len + p.pos, 0
        if p.len > 0:
            out.append(p)
    return out


def _joined(a, b) -> bool:
    return a.file == b.file and a.src + a.len == b.src and a.end == b.pos


def tempo(project: Project) -> list[dict]:
    """Tempo and meter from bar line to bar line, starting at 0 (see midi.tempo_map)."""
    try:
        segs = midi.tempo_map(project, drums._total(project, None))
    except ValueError:                                   # no sections yet
        segs = []
    if not segs:
        return [{"t": 0.0, "qpm": 120.0, "num": 4, "den": 4, "label": ""}]
    return [{**segs[0], "t": 0.0}] + segs[1:]


def _name(project: Project) -> str:
    return "".join("_" if c in '\\/:*?"<>|' or ord(c) < 32 else c for c in project.name).strip(" .") or "Jam"


def _new_folder(outdir: Path, name: str) -> Path:
    folder, i = outdir / name, 2
    while folder.exists():
        folder, i = outdir / f"{name} {i}", i + 1
    folder.mkdir(parents=True)
    return folder


def _length(project: Project) -> int:
    return max((p.pos + p.len for t in tracks(project) for p in parts(project, t)), default=0)


# ---- REAPER -----------------------------------------------------------------------------
def _quote(s: str) -> str:
    s = " ".join(s.split())
    for q in '"', "'", "`":
        if q not in s:
            return f"{q}{s}{q}"
    return "`" + s.replace("`", "'") + "`"


def _guid() -> str:
    return "{" + str(uuid4()).upper() + "}"


def fader(track: Track) -> float:
    """The gain of the louder side. With the pan law below REAPER and Ardour then sound like the
    sketch, and the pan shows the same number."""
    return mixer.db_to_lin(track.gain_db) * max(mixer.pan_gains(track.pan))


def master(project: Project) -> float:
    """Decibels for the master fader."""
    return min(project.master_db, FADER_MAX_DB)


def split(project: Project, track: Track, total: float) -> tuple[float, float]:
    """The same gain as (fader, parts). What auto-level added goes on the parts, so 100 % here is a fader
    near 0 dB there: Ardour's fader ends at +6 dB, and quiet recordings need more than that. What does not
    fit on the master fader goes on the parts too."""
    total *= mixer.db_to_lin(project.master_db - master(project))
    on_parts = mixer.db_to_lin(track.auto_db or 0.0)
    knob = min(total / on_parts, mixer.db_to_lin(FADER_MAX_DB))
    return (knob, total / knob) if knob > 0 else (0.0, on_parts)


def reaper(project: Project, outdir) -> Path:
    """Writes "<jam> (REAPER)/<jam>.rpp" and Media/ into outdir. Returns the .rpp."""
    name, sr = _name(project), project.sample_rate
    if not _length(project):
        raise ValueError(tr("There is nothing to export yet."))
    folder = _new_folder(Path(outdir), f"{name} (REAPER)")
    media = folder / "Media"
    media.mkdir()
    for f in sorted({p.file for t in tracks(project) for p in parts(project, t)}):
        shutil.copyfile(project.path / f, media / Path(f).name)
    segs = tempo(project)
    first = segs[0]
    out = ['<REAPER_PROJECT 0.1 "7.0" 0', "  RIPPLE 0", "  PANLAW 1", "  PANMODE 3", "  TIMEMODE 1 5 -1 30 0 0 -1",
           '  RECORD_PATH "Media" ""', f"  SAMPLERATE {sr} 1 0", "  TIMELOCKMODE 0", "  TEMPOENVLOCKMODE 0",
           f"  TEMPO {first['qpm']:.10g} {first['num']} {first['den']}", "  PLAYRATE 1 0 0.25 4",
           "  MASTER_NCH 2 2", f"  MASTER_VOLUME {mixer.db_to_lin(master(project)):.10g} 0 -1 -1 1", "  MASTER_FX 1"]
    if len(segs) > 1:
        out += ["  <TEMPOENVEX", f"    EGUID {_guid()}", "    ACT 1 -1", "    VIS 1 0 1", "    LANEHEIGHT 0 0", "    ARM 0",
                "    DEFSHAPE 1 -1 -1"]
        out += [f"    PT {s['t']:.12f} {s['qpm']:.10f} 1 {s['den'] * 65536 + s['num']}" for s in segs]
        out += ["  >"]
    n = 0
    for m in sorted(project.markers, key=lambda m: m.time):
        n += 1
        out.append(f"  MARKER {n} {max(0.0, m.time):.6f} {_quote(m.text)} 0")
    end = _length(project) / sr
    secs = project.sorted_sections()
    for i, s in enumerate(secs):                         # sections become regions
        stop = secs[i + 1].start if i + 1 < len(secs) else end
        if stop > s.start:
            out += [f"  MARKER {i + 1} {max(0.0, s.start):.6f} {_quote(s.name)} 1", f"  MARKER {i + 1} {stop:.6f} \"\" 1"]
    if project.notes.strip():
        out += ["  <NOTES 0 2"] + [f"    |{line}" for line in project.notes.splitlines()] + ["  >"]
    item = 0
    for t in tracks(project):
        knob, on_parts = split(project, t, fader(t))
        out += [f"  <TRACK {(g := _guid())}", f"    NAME {_quote(t.name)}", "    BEAT -1", "    AUTOMODE 0",
                f"    VOLPAN {knob:.10g} {t.pan:.6g} -1 -1 1", f"    MUTESOLO {int(t.mute)} 0 0", "    IPHASE 0",
                "    ISBUS 0 0", "    SEL 0", "    NCHAN 2", "    FX 1", f"    TRACKID {g}", "    PERF 0", "    MAINSEND 1 0"]
        for p in parts(project, t):
            item += 1
            out += ["    <ITEM", f"      POSITION {p.pos / sr:.12f}", "      SNAPOFFS 0", f"      LENGTH {p.len / sr:.12f}",
                    "      LOOP 0", "      ALLTAKES 0", f"      FADEIN 0 {p.fade_in / sr:.6f} 0 0 0 0 0",
                    f"      FADEOUT 0 {p.fade_out / sr:.6f} 0 0 0 0 0", "      MUTE 0 0", "      SEL 0",
                    f"      IGUID {_guid()}", f"      IID {item}", f"      NAME {_quote(t.name)}", f"      VOLPAN {on_parts:.10g} 0 1 -1",
                    f"      SOFFS {p.src / sr:.12f}", "      PLAYRATE 1 1 0 -1 0 0.0025", "      CHANMODE 0",
                    f"      GUID {_guid()}", "      <SOURCE WAVE", f"        FILE {_quote('Media/' + Path(p.file).name)}",
                    "      >", "    >"]
        out.append("  >")
    out.append(">")
    f = folder / f"{name}.rpp"
    f.write_text("\n".join(out) + "\n", encoding="utf-8")
    return f


# ---- Ardour -----------------------------------------------------------------------------
class _Ids:
    def __init__(self):
        self.n = 100

    def __call__(self) -> str:
        self.n += 1
        return str(self.n)


def _add(parent, tag: str, text: str | None = None, **attrs):
    e = ET.SubElement(parent, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()})
    e.text = text
    return e


def ardour(project: Project, outdir) -> Path:
    """Writes the session folder "<jam> (Ardour)" with <jam>.ardour into outdir. Returns the .ardour file."""
    name, sr, new = _name(project), project.sample_rate, _Ids()
    total = _length(project)
    if not total:
        raise ValueError(tr("There is nothing to export yet."))
    if SUPER % sr:
        raise ValueError(tr("Ardour cannot use {rate} Hz.", rate=sr))
    k = SUPER // sr
    folder = _new_folder(Path(outdir), f"{name} (Ardour)")
    audio = folder / "interchange" / folder.name / "audiofiles"
    for d in (audio, folder / "peaks", folder / "export", folder / "dead", folder / "analysis", folder / "plugins",
              folder / "externals"):
        d.mkdir(parents=True)

    root = ET.Element("Session", {"version": str(ARDOUR_VERSION), "name": name, "sample-rate": str(sr), "session-range-is-free": "0",
                                  "end-is-free": "0", "name-counter": "1", "event-counter": "0", "vca-counter": "1"})
    _add(root, "ProgramVersion", created_with="Guitar SketchPad", modified_with="Guitar SketchPad")
    cfg = _add(root, "Config")
    for o, v in (("native-file-data-format", "FormatInt24"), ("native-file-header-format", "WAVE"), ("auto-play", "0")):
        _add(cfg, "Option", name=o, value=v)
    meta = _add(root, "Metadata")
    _add(meta, "title", project.name)
    if project.notes.strip():
        _add(meta, "comment", project.notes)
    sources, regions, places = (_add(root, x) for x in ("Sources", "Regions", "Locations"))
    _add(root, "Bundles"), _add(root, "VCAManager")
    routes, lists = _add(root, "Routes"), _add(root, "Playlists")
    _add(root, "UnusedPlaylists"), _add(root, "RouteGroups")

    ids: dict[str, list[str]] = {}                       # recording -> its sources: Ardour keeps every channel in a file
    for f in sorted({p.file for t in tracks(project) for p in parts(project, t)}):
        x, stem = project.raw_audio(f), Path(f).stem
        ids[f] = []
        for c in range(x.shape[1]):
            wav = f"{stem}{'%' + 'LR'[c] if x.shape[1] == 2 else ''}.wav"
            wavio.write_wav(audio / wav, x[:, c:c + 1], sr, 24)
            ids[f].append(new())
            _add(sources, "Source", name=wav, type="audio", flags="", id=ids[f][-1], natural_position="a0", channel=0, origin="", gain=1)

    _add(places, "Location", id=new(), name="session", start="a0", end=f"a{total * k}", flags="IsSessionRange", locked=0)
    for m in sorted(project.markers, key=lambda m: m.time):
        at = f"a{max(0, round(m.time * sr)) * k}"
        _add(places, "Location", id=new(), name=" ".join(m.text.split()) or "-", start=at, end=at, flags="IsMark", locked=0)
    secs = project.sorted_sections()
    for i, s in enumerate(secs):
        a, b = round(max(0.0, s.start) * sr), round(secs[i + 1].start * sr) if i + 1 < len(secs) else total
        if b > a:
            _add(places, "Location", id=new(), name=s.name, start=f"a{a * k}", end=f"a{b * k}", flags="IsRangeMarker", locked=0)

    def strip(title: str, inputs: int, order: int, kind: str, color: int, gain: float, pan: float | None, mute: bool, playlist: str = ""):
        extra = {"audio-playlist": playlist, "alignment-choice": "Automatic", "mode": "Normal"} if playlist else {}
        r = _add(routes, "Route", version=ARDOUR_VERSION, id=new(), name=title, default_type="audio", strict_io=1, active=1,
                 denormal_protection=0, meter_point="MeterPostFader", disk_io_point="DiskIOPreFader", meter_type="MeterPeak", **extra)
        _add(r, "PresentationInfo", order=order, flags=kind, color=(color << 8) | 0xFF)
        io = _add(r, "IO", name=title, id=new(), direction="Input", default_type="audio")
        for c in range(inputs):
            port = _add(io, "Port", name=f"{title}/audio_in {c + 1}", type="audio", direction="Input")
            if kind == "MasterOut":
                for t2 in names:
                    _add(port, "Connection", other=f"{t2}/audio_out {c + 1}")
        io = _add(r, "IO", name=title, id=new(), direction="Output", default_type="audio")
        for c in range(2):
            port = _add(io, "Port", name=f"{title}/audio_out {c + 1}", type="audio", direction="Output")
            if kind != "MasterOut":
                _add(port, "Connection", other=f"Master/audio_in {c + 1}")
        _add(r, "MuteMaster", mute_point="PostFader,Listen,Main,SurroundSend", muted=int(mute))
        _add(r, "Controllable", name="mute", id=new(), flags="Toggle,RealTime", value=int(mute))
        if pan is not None:
            p = _add(r, "Pannable")
            for n2, v in (("pan-azimuth", (pan + 1) / 2), ("pan-width", 1), ("pan-elevation", 0), ("pan-frontback", 0), ("pan-lfe", 0)):
                _add(p, "Controllable", name=n2, id=new(), flags="", value=f"{v:.12g}")
        if playlist:
            _add(r, "Processor", id=new(), name=f"player:{title}", active=1, type="diskreader")
            _add(r, "Processor", id=new(), name=f"recorder:{title}", active=1, type="diskwriter", record_safe=0)
        amp = _add(r, "Processor", id=new(), name="Amp", active=1, type="amp")
        _add(amp, "Controllable", name="gaincontrol", id=new(), flags="GainLike", value=f"{gain:.12g}")
        _add(r, "Processor", id=new(), name=f"meter-{title}", active=1, type="meter")
        out = _add(r, "Processor", id=new(), name=title, active=1, own_input=1, own_output=0, output=title, type="main-outs", role="Main")
        if pan is not None:
            _add(out, "PannerShell", bypassed=0, user_panner="http://ardour.org/plugin/panner_balance" if inputs == 2 else "",
                 linked_to_route=1)
        return r

    names, used = [], {"master"}
    for t in tracks(project):                            # port names: unique and without the characters that separate them
        base = title = " ".join(t.name.replace("/", "-").replace(":", "-").split()) or "Track"
        i = 2
        while title.lower() in used:
            title, i = f"{base} {i}", i + 1
        used.add(title.lower())
        names.append(title)
    strip("Master", 2, 0, "MasterOut", 0x55AAAA, mixer.db_to_lin(master(project)), None, False)
    for order, (t, title) in enumerate(zip(tracks(project), names), 1):
        ps = parts(project, t)
        wide = max((len(ids[p.file]) for p in ps), default=1)
        gain = fader(t)
        if wide == 1:                                    # Ardour's own law for mono: -3 dB in the middle
            x, bend = (1 + abs(t.pan)) / 2, 2 - 4 * mixer.db_to_lin(-3)
            gain /= x * (bend * x + 1 - bend)
        gain, on_parts = split(project, t, gain)
        pl = new()
        r = strip(title, wide, order, "AudioTrack", COLORS.get(t.role, COLORS["other"]), gain, t.pan, t.mute, pl)
        box = _add(lists, "Playlist", id=pl, name=title, type="audio", orig_track_id=r.get("id"), shared_with_ids="", frozen=0,
                   combine_ops=0)
        for i, p in enumerate(ps):
            src = ids[p.file]
            whole = len(project.raw_audio(p.file))
            for parent, a, n, at, is_whole in ((regions, 0, whole, 0, 1), (box, p.src, p.len, p.pos, 0)):
                if is_whole and any(e.get("source-0") == src[0] for e in regions):
                    continue
                e = _add(parent, "Region", name=Path(p.file).stem + ("" if is_whole else f".{i + 1}"), muted=0, opaque=1, locked=0,
                         automatic=0, whole_file=is_whole, position_locked=0, start=f"a{a * k}", length=f"a{n * k}@a{at * k}",
                         sync_position=f"a{a * k}", ancestral_start="a0", ancestral_length="a0@a0", stretch=1, shift=1,
                         layering_index=0, envelope_active=0, default_fade_in=0, default_fade_out=0, fade_in_active=1,
                         fade_out_active=1, scale_amplitude=1 if is_whole else f"{on_parts:.10g}", id=new(), type="audio", first_edit="nothing", channels=len(src),
                         **{f"source-{c}": s for c, s in enumerate(src)}, **{f"master-source-{c}": s for c, s in enumerate(src)})
                if not is_whole:
                    for tag, kind, n2, up in (("FadeIn", "fadein", p.fade_in, True), ("FadeOut", "fadeout", p.fade_out, False)):
                        if n2:
                            ends = ("0", "1") if up else ("1", "0")
                            _add(_add(e, tag), "AutomationList", automation_id=kind, id=new(), interpolation_style="Linear",
                                 time_domain="AudioTime", state="Off").append(_events(ends, n2 * k))

    tm = _add(root, "TempoMap", superclocks_per_second=SUPER)
    tempos, meters = _add(tm, "Tempos"), _add(tm, "Meters")
    _add(tm, "MusicTimes")
    bar, ticks = 1, 0
    segs = tempo(project)
    for i, s in enumerate(segs):
        at = {"sclock": round(s["t"] * SUPER), "quarters": f"{ticks // TICKS}:{ticks % TICKS}", "bbt": f"{bar}|1|0"}
        _add(tempos, "Tempo", npm=f"{s['qpm']:.12g}", enpm=f"{s['qpm']:.12g}", note_type=4, type="Constant", locked_to_meter=0, continuing=0,
             active=1, omega=0, **at)
        _add(meters, "Meter", note_value=s["den"], divisions_per_bar=s["num"], **at)
        if i + 1 < len(segs):
            one = s["num"] * 4 * TICKS // s["den"]
            bars = max(1, round((segs[i + 1]["t"] - s["t"]) * s["qpm"] / 60 * TICKS / one))
            bar, ticks = bar + bars, ticks + bars * one

    root.set("id-counter", str(new.n + 1))
    ET.indent(root)
    f = folder / f"{name}.ardour"
    ET.ElementTree(root).write(f, encoding="UTF-8", xml_declaration=True)
    return f


def _events(values, length: int):
    e = ET.Element("events")
    e.text = f"a0 {values[0]}\na{length} {values[1]}\n"
    return e
