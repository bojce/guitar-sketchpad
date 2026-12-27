# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Command line interface:  python -m sketchpad <command> [-p PROJECT_DIR]"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np

from . import __version__, analysis, config, drums, mixer
from .i18n import tr
from .project import ROLES, Project, Section, role_name


# ---- helpers -----------------------------------------------------------
# How the user types commands: 'sp' inside the start.sh terminal, else the module form.
CMD = "sp" if os.environ.get("SKETCHPAD_CONFIG_DIR") else "python -m sketchpad"


def parse_time(s: str) -> float:
    """'31.5', '1:31.5' -> seconds."""
    if ":" in s:
        m, sec = s.split(":", 1)
        return int(m) * 60 + float(sec)
    return float(s)


def fmt_time(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:05.2f}"


def playback_gain(a, cfg) -> float:
    """Linear gain for what the player hears (not for the recorded signal)."""
    db = a.volume if getattr(a, "volume", None) is not None else cfg.get("volume_db", 0.0)
    return mixer.db_to_lin(db)


def notes_text(p: Project) -> str:
    """Plain-text summary of project comment, sections and bookmarks."""
    lines = [f"{p.name}", "=" * max(3, len(p.name)), ""]
    lines.append(tr("Length: {time}   Sample rate: {rate} Hz", time=fmt_time(p.duration()), rate=p.sample_rate))
    lines.append("")
    if p.status or p.tags:
        status = {"idea": tr("Idea"), "progress": tr("In progress"), "done": tr("Finished")}.get(p.status, p.status)
        lines.append(f"{tr('Status')}: {status or '-'}   {tr('Tags')}: {', '.join(p.tags) or '-'}")
        lines.append("")
    lines.append(tr("Notes"))
    lines.append(p.notes if p.notes else tr("(none)"))
    lines.append("")
    lines.append(tr("Sections"))
    secs = p.sorted_sections()
    if not secs:
        lines.append(tr("(none)"))
    for i, s in enumerate(secs, 1):
        lines.append(f"{i}. {s.name}  " + tr("from {time}", time=fmt_time(s.start)) + f"  {s.bpm:g} BPM  {s.time_sig}")
        if s.notes:
            lines.append(f"   {s.notes}")
    lines.append("")
    lines.append(tr("Bookmarks"))
    if not p.markers:
        lines.append(tr("(none)"))
    for m in sorted(p.markers, key=lambda m: m.time):
        lines.append(f"{fmt_time(m.time)}  {m.text}")
    lines.append("")
    lines.append(tr("Tracks"))
    for t in p.tracks:
        lines.append(f"- {t.name} ({role_name(t.role).lower()})" + (f" [{tr('muted')}]" if t.mute else "")
                     + (f" [{tr('reference track, not in the mix')}]" if t.reference else ""))
    return "\n".join(lines) + "\n"


def parse_pan(s: str) -> float:
    """'L70', 'R70', 'C', '0', '-0.7', '-70' -> -1..1 (left negative)."""
    v = s.strip().upper()
    if v in ("C", "0", "CENTER", "CENTRE"):
        return 0.0
    if v[0] in "LR":
        x = float(v[1:] or 100) / 100.0
        return -x if v[0] == "L" else x
    x = float(v)
    return x / 100.0 if abs(x) > 1 else x


def fmt_pan(pan: float) -> str:
    pct = round(abs(pan) * 100)
    return "C" if pct == 0 else f"{'L' if pan < 0 else 'R'}{pct}"


def get_section(p: Project, key: str) -> Section:
    secs = p.sorted_sections()
    if key.isdigit() and 1 <= int(key) <= len(secs):
        return secs[int(key) - 1]
    for s in secs:
        if s.name.lower() == key.lower():
            return s
    raise KeyError(f"No section '{key}'. Sections: {[s.name for s in secs]}")


def section_end(p: Project, s: Section) -> float:
    secs = p.sorted_sections()
    i = secs.index(s)
    return secs[i + 1].start if i + 1 < len(secs) else p.length()


def first_audio_track(p: Project):
    for t in p.tracks:
        if t.kind == "audio":
            return t
    raise ValueError("No recorded audio yet.")


def print_info(p: Project) -> None:
    print(f"Project: {p.name}   ({p.sample_rate} Hz, 24-bit)   length {fmt_time(p.duration())}")
    if p.tags or p.status:
        print(f"Tags: {', '.join(p.tags) or '-'}   Status: {p.status or '-'}")
    if p.master_db:
        print(f"Whole mix: {p.master_db:+.1f} dB")
    if p.notes:
        print(f"Notes: {p.notes}")
    print("\nTracks:")
    for i, t in enumerate(p.tracks, 1):
        flags = (" MUTED" if t.mute else "") + (" REFERENCE" if t.reference else "")
        ch = "stereo" if p.load_audio(t).shape[1] == 2 else "mono"
        print(f"  {i}. {t.name:<14} {t.role:<7} {ch:<6} gain {t.gain_db:+5.1f} dB  pan {fmt_pan(t.pan):<4}  "
              f"offset {t.offset:.2f}s{flags}")
    print("\nSections:")
    if not p.sections:
        print("  (none)")
    for i, s in enumerate(p.sorted_sections(), 1):
        print(f"  {i}. {s.name:<10} from {fmt_time(s.start)}  {s.bpm:g} BPM  {s.time_sig}  "
              f"downbeat {s.downbeat:.3f}s")
        if s.notes:
            print(f"       note: {s.notes}")
    if p.markers:
        print("\nMarkers:")
        for m in sorted(p.markers, key=lambda m: m.time):
            print(f"  {fmt_time(m.time)}  {m.text}")


# ---- commands ----------------------------------------------------------
def cmd_devices(a, p):
    from . import audio_io
    print(audio_io.list_devices())
    print(f"\nSet the one you want:  {CMD} config --device <name or number> --channel <n>")


def cmd_config(a, p):
    cfg = config.load()
    changed = False
    for key, val in (("device", a.device), ("channel", a.channel), ("input", a.input),
                     ("latency_ms", a.latency), ("latency_adjust_ms", a.adjust),
                     ("volume_db", a.volume)):
        if val is not None:
            cfg[key] = None if (key == "latency_ms" and val < 0) else val
            changed = True
    if changed:
        config.save(cfg)
    for k, v in cfg.items():
        print(f"{k}: {v}")
    print(f"\n({config.config_path()})")


def cmd_calibrate(a, p):
    from . import audio_io
    cfg = config.load()
    ms = audio_io.measure_loopback_latency(48000, cfg["device"], int(cfg["channel"]), 1)
    print(f"Measured round-trip latency: {ms:.1f} ms")
    cfg["latency_ms"] = round(ms, 1)
    config.save(cfg)
    print("Saved. (Use 'config --latency -1' to go back to the driver-reported value.)")


def cmd_new(a, p):
    path = Path(a.path)
    Project.create(path, a.name)
    print(f"Created project in {path}")


def cmd_info(a, p):
    print_info(p)


def cmd_import(a, p):
    from . import wavio
    data, sr = wavio.read_wav(a.file)
    if sr != p.sample_rate:
        print(f"Note: file is {sr} Hz, project is {p.sample_rate} Hz - resampling.")
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(sr, p.sample_rate)
        data = resample_poly(data, p.sample_rate // g, sr // g, axis=0).astype(np.float32)
    name = a.name or Path(a.file).stem
    t = p.add_audio(data, name, role=a.role, offset=a.start)
    t.reference = a.reference
    mixer.auto_level(p, only=t)
    p.save()
    ch = "stereo" if data.shape[1] == 2 else "mono"
    print(f"Imported as {ch} track '{t.name}' (gain {t.gain_db:+.1f} dB, pan {fmt_pan(t.pan)}).")


def cmd_record(a, p):
    from . import audio_io
    cfg = config.load()
    first = not p.takes()
    playback = mixer.mixdown(p) if p.tracks else np.zeros((0, 2), dtype=np.float32)
    playback = (playback * playback_gain(a, cfg)).astype(np.float32)
    if a.start and not p.tracks:
        print("Nothing to play yet; ignoring --start.")
    ch = a.channel or int(cfg["channel"])
    stereo = (a.input or cfg.get("input", "mono")) == "stereo"
    chans = (ch, ch + 1) if stereo else (ch,)
    print(f"Input: {'stereo, channels ' + str(ch) + '+' + str(ch + 1) if stereo else 'mono, channel ' + str(ch)}")
    take, info = audio_io.record_take(
        playback, p.sample_rate, device=a.device or cfg["device"],
        channels=chans, start_s=a.start,
        latency_ms=cfg["latency_ms"], adjust_ms=cfg["latency_adjust_ms"])
    if take.shape[0] < p.sample_rate // 2:
        print("Take too short, discarded.")
        return
    peaks = [20 * np.log10(float(np.abs(take[:, k]).max()) + 1e-9) for k in range(take.shape[1])]
    peak_db = max(peaks)
    if stereo:
        print(f"Input level: peak L {peaks[0]:.1f} dBFS, R {peaks[1]:.1f} dBFS")
        l, r = take[:, 0], take[:, 1]
        if float(np.abs(l - r).max()) <= 1e-3 * max(1e-9, float(np.abs(take).max())):
            print("  Note: left and right are identical, so this sound is mono. "
                  "'--input mono' gives the same result in half the space.")
    else:
        print(f"Input level: peak {peak_db:.1f} dBFS")
    if peak_db < -30:
        print("  WARNING: very quiet. Wrong input channel (try --channel 2) or input gain too low.")
    elif peak_db > -0.5:
        print("  WARNING: clipping. Lower the output level of your preset / input gain.")
    name = a.name or ("Guitar 1" if first and a.role == "guitar" else a.role.capitalize())
    t = p.add_audio(take, name, role=a.role, offset=a.start)
    mixer.auto_level(p, only=t)
    print(f"Recorded {take.shape[0] / p.sample_rate:.1f}s -> track '{t.name}' "
          f"(gain {t.gain_db:+.1f} dB, pan {fmt_pan(t.pan)}).")
    print(f"Latency: driver {info['reported_latency_ms']} ms, applied {info['used_latency_ms']} ms; "
          f"overflows {info['input_overflow']}, underflows {info['output_underflow']}")
    p.save()                      # keep the take even if the analysis below fails
    if first and not p.sections:
        try:
            _apply_analysis(p, t, None, announce=True)
        except ValueError as e:
            print(f"No tempo estimate: {e}  Add a section by hand with 'section add'.")
        p.save()


def _forced_beats(ts: str | None, section: Section | None) -> int | None:
    ts = ts or (section.time_sig if section is not None else None)
    if not ts:
        return None
    n, d = (int(v) for v in ts.split("/"))
    return n if d == 4 else None


def _apply_analysis(p: Project, track, section: Section | None, announce: bool = False,
                    ts: str | None = None) -> None:
    data = p.load_audio(track)
    sr = p.sample_rate
    lo = 0.0
    if section is not None:
        lo = max(0.0, section.start - track.offset)
        hi = section_end(p, section) - track.offset
        data = data[int(lo * sr): int(hi * sr)]
    res = analysis.analyze(data, sr, _forced_beats(ts, section))
    if ts and _forced_beats(ts, None) is None:
        res.time_sig = ts
    base = track.offset + lo
    print(f"Estimate: {res.bpm:g} BPM, {res.time_sig}, first downbeat at {res.downbeat + base:.3f}s "
          f"(confidence: {res.confidence})")
    if res.alt_bpm:
        print(f"  other tempo candidates: {', '.join(f'{b:g}' for b in res.alt_bpm)}  "
              f"(half/double time is the usual mix-up)")
    print(f"  meter scores (higher = more likely): {res.meter_scores}")
    if res.confidence == "low":
        print("  Low confidence - check by ear and correct with 'section set'.")
    if section is None:
        p.sections = [Section(name="Section 1", start=0.0, bpm=res.bpm, time_sig=res.time_sig,
                              downbeat=res.downbeat + base)]
        if announce:
            print(f"Created 'Section 1' from the estimate. Next: {CMD} drums")
    else:
        section.bpm, section.time_sig, section.downbeat = res.bpm, res.time_sig, round(res.downbeat + base, 4)


def cmd_analyze(a, p):
    track = p.track(a.track) if a.track else first_audio_track(p)
    sec = get_section(p, a.section) if a.section else None
    if a.apply:
        _apply_analysis(p, track, sec, ts=a.ts)
        p.save()
        print("Applied.")
    else:
        # dry run
        data = p.load_audio(track)
        if sec is not None:
            lo = max(0.0, sec.start - track.offset)
            data = data[int(lo * p.sample_rate): int((section_end(p, sec) - track.offset) * p.sample_rate)]
        res = analysis.analyze(data, p.sample_rate, _forced_beats(a.ts, sec))
        print(f"{res.bpm:g} BPM, {res.time_sig}, downbeat {res.downbeat:.3f}s, confidence {res.confidence}")
        print(f"alternatives: {res.alt_bpm}   meter scores: {res.meter_scores}")
        print("(not applied; add --apply to store it)")


def cmd_section(a, p):
    if a.action == "list":
        print_info(p)
        return
    if a.action == "add":
        start = parse_time(a.start)
        s = Section(name=a.name, start=start, bpm=a.bpm, time_sig=a.ts,
                    downbeat=parse_time(a.downbeat) if a.downbeat else start, notes=a.notes or "")
        p.sections.append(s)
    else:
        s = get_section(p, a.name)
        if a.action == "rm":
            p.sections.remove(s)
        else:  # set
            if a.new_name:
                s.name = a.new_name
            if a.start is not None:
                s.start = parse_time(a.start)
            if a.bpm is not None:
                s.bpm = a.bpm
            if a.ts:
                s.time_sig = a.ts
            if a.downbeat is not None:
                s.downbeat = parse_time(a.downbeat)
            if a.shift_beats:
                s.downbeat = round(s.downbeat + a.shift_beats * 60.0 / s.bpm, 4)
            if a.notes is not None:
                s.notes = a.notes
    p.save()
    print_info(p)


def cmd_note(a, p):
    p.notes = a.text
    p.save()
    print("Project note saved.")


def cmd_mark(a, p):
    from .project import Marker
    p.markers.append(Marker(time=parse_time(a.time), text=a.text or "Bookmark"))
    p.save()
    print("Marker added.")


def cmd_drums(a, p):
    audio = p.takes()
    if a.bars is not None:
        p.drum_bars = max(0, a.bars)
    if a.room is not None:
        p.drum_room = max(0.0, min(100.0, a.room)) / 100
    if a.everywhere:
        p.drum_parts = None
    for part, on in [(x, True) for x in a.only or []] + [(x, False) for x in a.without or []]:
        x, _, y = part.partition("-")
        if on and not any(t.kind == "drums" for t in p.tracks) and p.drum_parts is None:
            p.drum_parts, p.drum_bars = [], 0
        drums.set_part(p, parse_time(x), parse_time(y), on)
    if not audio and not p.drum_bars:
        raise ValueError("Record something first, or give the length: drums --bars 16.")
    data = drums.render_drums(p)
    existing = [t for t in p.tracks if t.kind == "drums"]
    if existing:
        p.replace_audio(existing[0], data)
        t = existing[0]
    else:
        t = p.add_audio(data, "Drums", role="drums", kind="drums")
    mixer.auto_level(p, only=t)
    p.save()
    print(f"Drums generated for {len(p.sections)} section(s), {len(data) / p.sample_rate:.1f}s "
          f"(gain {t.gain_db:+.1f} dB). Re-run after changing a section's tempo/meter.")


def cmd_level(a, p):
    from . import compare
    res = mixer.auto_level(p)
    lower = mixer.make_room(p)
    p.save()
    for k, v in res.items():
        print(f"  {k}: {v:+.1f} dB")
    if lower:
        print(f"The whole mix is {-lower:.1f} dB quieter, so that it does not clip (now {p.master_db:+.1f} dB).")
    for t in p.takes():
        times = compare.clip_events(p.load_audio(t), p.sample_rate, t.offset)
        if times:
            print(f"{t.name} clipped while it was recorded ({compare._times(times, 3)}). Turn the input down and record it again.")


def cmd_master(a, p):
    if a.db is not None:
        p.master_db = max(-60.0, min(12.0, a.db))
        p.save()
    print(f"Whole mix: {p.master_db:+.1f} dB")


def cmd_align(a, p):
    from . import align
    x, y, sr = p.track(a.stays), p.track(a.moves), p.sample_rate
    if x is y:
        raise ValueError("Choose two different tracks.")
    if y.kind == "drums":
        raise ValueError("The drums follow the tempo and cannot be moved. Let the recording move instead.")
    lo, hi = max(x.offset, y.offset), min(p.track_end(x), p.track_end(y))
    if a.section:
        s, e = _range(a, p)
        lo, hi = max(lo, s), min(hi, e)

    def part(t):
        i, j = (max(0, int(round((v - t.offset) * sr))) for v in (lo, hi))
        return p.load_audio(t)[i:j]
    try:
        r = align.find_shift(part(x), part(y), sr)
    except ValueError:
        raise ValueError("They do not play together long enough to compare.") from None
    ms = r.seconds * 1000
    print(f"{y.name} is {abs(ms):.1f} ms {'late' if ms < 0 else 'early'} against {x.name}"
          + ("." if r.sure else ". Not sure: check it by ear."))
    if a.apply:
        y.offset = round(y.offset + r.seconds, 6)
        p.save()
        print("Moved.")
    else:
        print("(not moved; add --apply to move it)")


def cmd_edit(a, p):
    """The recordings are never changed, only what plays where."""
    from . import edit
    t = p.track(a.track)
    if t.kind == "drums":
        raise ValueError("The drums follow the sections; use: drums --only / --without")
    x, y = parse_time(a.start), parse_time(a.end)
    if y <= x:
        raise ValueError("The part has to end after it starts.")
    if a.action != "delete" and a.to is None:
        raise ValueError(f"Where to? edit \"{t.name}\" {a.action} FROM END --to TIME")
    if a.action == "delete":
        edit.delete(p, t, x, y)
    elif a.action == "move":
        edit.move(p, t, x, y, parse_time(a.to))
    else:
        edit.paste(p, t, edit.copy(p, t, x, y), parse_time(a.to), y - x)
    p.save()
    print("Done.")


def cmd_remove(a, p):
    t = p.track(a.track)
    p.tracks.remove(t)
    if t.kind == "drums":
        (p.path / t.file).unlink(missing_ok=True)
        p.drum_parts, p.drum_bars = None, 0
    p.save()
    p.sort_files()
    print(f"{t.name} removed." + ("" if t.kind == "drums" else " The recording is kept in the folder removed/."))


def cmd_tag(a, p):
    if a.tags is not None:
        p.tags = [x.strip() for x in a.tags.split(",") if x.strip()]
    if a.status is not None:
        p.status = "" if a.status == "none" else a.status
    p.save()
    print(f"Tags: {', '.join(p.tags) or '-'}   Status: {p.status or '-'}")


def cmd_set(a, p):
    t = p.track(a.track)
    if a.gain is not None:
        t.gain_db = a.gain
    if a.pan is not None:
        t.pan = max(-1.0, min(1.0, parse_pan(a.pan)))
    if a.mute:
        t.mute = True
    if a.unmute:
        t.mute = False
    if a.offset is not None:
        t.offset = parse_time(a.offset)
    if a.name:
        t.name = p.unique_name(a.name)
    if a.role:
        t.role = a.role
    if a.reference is not None:
        t.reference = a.reference == "on"
    p.save()
    print(f"{t.name}: gain {t.gain_db:+.1f} dB, pan {fmt_pan(t.pan)}, offset {t.offset:.2f}s, "
          f"{'muted' if t.mute else 'on'}")


def cmd_play(a, p):
    from . import audio_io
    cfg = config.load()
    mix = (mixer.mixdown(p) * playback_gain(a, cfg)).astype(np.float32)
    if np.abs(mix).max() > 1.0:
        print("Note: playback level is clipping; lower --volume.")
    audio_io.play_mix(mix, p.sample_rate, a.device or cfg["device"], parse_time(a.start))


def cmd_export(a, p):
    out = Path(a.outdir) if a.outdir else p.path / "export"
    files = mixer.export(p, out, stems=not a.mix_only, formats=a.format or ["wav"], stem_format=a.stems)
    from . import daw
    if a.reaper:
        files.append(daw.reaper(p, out))
    if a.ardour:
        files.append(daw.ardour(p, out))
    if p.sections:
        from . import midi
        files.append(midi.write_drum_midi(p, out / "drums.mid"))
    nf = out / "notes.txt"
    nf.write_text(notes_text(p), encoding="utf-8")
    files.append(nf)
    for f in files:
        print(f"  {f}")


def cmd_compare(a, p):
    from datetime import datetime
    from . import compare
    ta, tb = p.track(a.track_a), p.track(a.track_b)
    start = end = None
    if a.section:
        s = get_section(p, a.section)
        start, end = s.start, section_end(p, s)
    now = datetime.now()
    c = compare.compare(p, ta, tb, start, end)
    text = compare.full_report(c, now.strftime("%Y-%m-%d %H:%M")
                               + (f", section {a.section}" if a.section else ""))
    print(text, end="")
    if a.save:
        out = p.path / "analysis"
        out.mkdir(parents=True, exist_ok=True)
        base = f"{now:%Y-%m-%d %H-%M-%S} {mixer._safe(ta.name)} vs {mixer._safe(tb.name)}"
        if a.section:
            base += f" ({mixer._safe(a.section)})"
        (out / f"{base}.txt").write_text(text, encoding="utf-8")
        print(f"\nSaved: {out / (base + '.txt')}")
        if compare.plot(c, out / f"{base}.png"):
            print(f"       {out / (base + '.png')}")
        else:
            print("(No chart: matplotlib is not installed. ./start.sh installs it.)")


def cmd_check(a, p):
    from datetime import datetime
    from . import tone
    start = end = None
    if a.section:
        s = get_section(p, a.section)
        start, end = s.start, section_end(p, s)
    now = datetime.now()
    c = tone.check(p, a.track, start, end)
    text = tone.report(c, now.strftime("%Y-%m-%d %H:%M") + (f", section {a.section}" if a.section else ""))
    print(text, end="")
    if a.save:
        out = p.path / "analysis"
        out.mkdir(parents=True, exist_ok=True)
        base = f"{now:%Y-%m-%d %H-%M-%S} check {mixer._safe(a.track) if a.track else 'mix'}"
        if a.section:
            base += f" ({mixer._safe(a.section)})"
        (out / f"{base}.txt").write_text(text, encoding="utf-8")
        print(f"\nSaved: {out / (base + '.txt')}")
        if tone.plot(c, out / f"{base}.png"):
            print(f"       {out / (base + '.png')}")
        else:
            print("(No chart: matplotlib is not installed. ./start.sh installs it.)")


def _range(a, p) -> tuple:
    if not a.section:
        return None, None
    s = get_section(p, a.section)
    return s.start, section_end(p, s)


def cmd_key(a, p):
    from datetime import datetime
    from . import harmony
    h = harmony.find(p, [p.track(a.track)] if a.track else None, *_range(a, p))
    print(harmony.report(p, h, datetime.now().strftime("%Y-%m-%d %H:%M")), end="")


def cmd_tab(a, p):
    from . import tab
    t = p.track(a.track)
    tuning = None
    if a.tuning:
        names = tab.BASS if t.role == "bass" else tab.GUITAR
        tuning = next((n for n in names if a.tuning.lower() in n.lower()), None)
        if tuning is None:
            raise ValueError("Tunings: " + ", ".join(names))
    text = tab.make(p, t, *_range(a, p), tuning).text
    print(text, end="")
    if a.save:
        Path(a.save).write_text(text, encoding="utf-8")


def cmd_zip(a, p):
    from . import bundle
    print(bundle.save_zip(p, Path(a.file) if a.file else p.path.parent / f"{p.path.resolve().name}.zip"))


def cmd_unzip(a, p):
    from . import bundle
    print(bundle.open_zip(Path(a.file), Path(a.folder)))


def cmd_mcp(a, p):
    from . import mcp
    mcp.serve()


# ---- parser ------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog=CMD, description="Guitar SketchPad: record a guitar idea, get drums that follow it")
    ap.add_argument("-p", "--project", default=".", help="project folder (default: current folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help, needs_project=True):
        sp = sub.add_parser(name, help=help)
        sp.set_defaults(fn=fn, needs_project=needs_project)
        return sp

    add("devices", cmd_devices, "list audio devices", False)
    sp = add("config", cmd_config, "show/set audio device, input channel and latency", False)
    sp.add_argument("--device"), sp.add_argument("--channel", type=int)
    sp.add_argument("--input", choices=["mono", "stereo"],
                    help="mono = one input channel, stereo = --channel and the next one")
    sp.add_argument("--latency", type=float, help="round-trip ms (negative = use driver value)")
    sp.add_argument("--adjust", type=float, help="manual fine-tune in ms")
    sp.add_argument("--volume", type=float, help="playback level in dB (e.g. -6 quieter, +3 louder)")
    add("calibrate", cmd_calibrate, "measure latency with a loopback cable", False)
    sp = add("new", cmd_new, "create a project folder", False)
    sp.add_argument("path"), sp.add_argument("--name")
    add("info", cmd_info, "show tracks, sections and notes")

    sp = add("record", cmd_record, "record a take (plays the current mix while recording)")
    sp.add_argument("--role", default="guitar", choices=list(ROLES))
    sp.add_argument("--name"), sp.add_argument("--device"), sp.add_argument("--channel", type=int)
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--stereo", dest="input", action="store_const", const="stereo",
                   help="record this take in stereo (--channel and the next one)")
    g.add_argument("--mono", dest="input", action="store_const", const="mono",
                   help="record this take in mono (one channel)")
    sp.add_argument("--start", type=parse_time, default=0.0, help="start playback/recording at this time")
    sp.add_argument("--volume", type=float, help="playback level in dB for this take (default: from config)")
    sp = add("import", cmd_import, "import an audio file as a track")
    sp.add_argument("file"), sp.add_argument("--name")
    sp.add_argument("--reference", action="store_true", help="a song to compare with: heard, never exported")
    sp.add_argument("--role", default="guitar", choices=list(ROLES))
    sp.add_argument("--start", type=parse_time, default=0.0)

    sp = add("analyze", cmd_analyze, "estimate tempo, meter and downbeat from a take")
    sp.add_argument("track", nargs="?")
    sp.add_argument("--section", help="analyse only this section's time range and update it")
    sp.add_argument("--apply", action="store_true")
    sp.add_argument("--ts", help="you tell it the time signature (e.g. 3/4); recommended")

    sp = add("section", cmd_section, "list / add / set / rm sections (verse, chorus...)")
    sp.add_argument("action", choices=["list", "add", "set", "rm"])
    sp.add_argument("name", nargs="?", help="section name or number")
    sp.add_argument("--new-name"), sp.add_argument("--start")
    sp.add_argument("--bpm", type=float), sp.add_argument("--ts"), sp.add_argument("--downbeat")
    sp.add_argument("--notes")
    sp.add_argument("--shift-beats", type=int, default=0,
                    help="(set) move the bar-1 downbeat by N beats, e.g. 1 or -1, if the kick lands on the wrong beat")

    sp = add("note", cmd_note, "set the project-level note"),
    sp = sub.choices["note"]
    sp.add_argument("text")
    sp = add("mark", cmd_mark, "add a text marker at a time")
    sp.add_argument("time"), sp.add_argument("text", nargs="?", default="")

    sp = add("drums", cmd_drums, "generate / regenerate drums from the sections")
    sp.add_argument("--bars", type=int, help="length in bars, to have drums before recording (0 = as the recording)")
    sp.add_argument("--room", type=float, help="0 = dry .. 100 = the most room")
    sp.add_argument("--only", action="append", metavar="FROM-END", help="add drums in this part (whole bars), e.g. 0:10-0:20")
    sp.add_argument("--without", action="append", metavar="FROM-END", help="no drums in this part")
    sp.add_argument("--everywhere", action="store_true", help="forget the parts, drums everywhere")
    add("level", cmd_level, "make all tracks equally loud, without clipping")
    sp = add("master", cmd_master, "show or set the level of the whole mix")
    sp.add_argument("db", type=float, nargs="?")
    sp = add("align", cmd_align, "find how late or early one recording is against another")
    sp.add_argument("stays"), sp.add_argument("moves"), sp.add_argument("--section", help="listen only to this section")
    sp.add_argument("--apply", action="store_true", help="move it")
    sp = add("edit", cmd_edit, "delete, move or copy a part of a track; the recording itself stays as it is")
    sp.add_argument("track"), sp.add_argument("action", choices=["delete", "move", "copy"])
    sp.add_argument("start"), sp.add_argument("end"), sp.add_argument("--to", help="where the part goes")
    sp = add("remove", cmd_remove, "remove a track (the recording is kept in removed/)")
    sp.add_argument("track")
    sp = add("tag", cmd_tag, "tags and status of the jam")
    sp.add_argument("tags", nargs="?", help='for example "riff, slow"')
    sp.add_argument("--status", choices=["idea", "progress", "done", "none"])
    sp = add("set", cmd_set, "change a track's gain/pan/mute/offset/role")
    sp.add_argument("track")
    sp.add_argument("--gain", type=float)
    sp.add_argument("--pan", help="L70, R70, C (or -1..1); new tracks start at C")
    sp.add_argument("--mute", action="store_true"), sp.add_argument("--unmute", action="store_true")
    sp.add_argument("--offset"), sp.add_argument("--role", choices=list(ROLES)), sp.add_argument("--name", help="new name")
    sp.add_argument("--reference", choices=["on", "off"], help="a song to compare with: heard, never exported")
    sp = add("play", cmd_play, "play the mix")
    sp.add_argument("--start", default="0"), sp.add_argument("--device")
    sp.add_argument("--volume", type=float, help="playback level in dB (default: from config)")
    sp = add("compare", cmd_compare, "compare two tracks: level, stereo position, frequency clashes")
    sp.add_argument("track_a"), sp.add_argument("track_b")
    sp.add_argument("--section", help="compare only within this section")
    sp.add_argument("--save", action="store_true", help="also save the report and a spectrum chart (PNG) in analysis/")
    sp = add("check", cmd_check, "check the low and high end of the mix (or one track): mud, boom, harshness")
    sp.add_argument("track", nargs="?", help="one track instead of the whole mix")
    sp.add_argument("--section", help="check only this section")
    sp.add_argument("--save", action="store_true", help="also save the report and a chart (PNG) in analysis/")
    sp = add("export", cmd_export, "export mix.wav, per-track stems, drums.mid and notes.txt")
    sp.add_argument("outdir", nargs="?"), sp.add_argument("--mix-only", action="store_true")
    sp.add_argument("--format", action="append", choices=["wav", "flac", "mp3"],
                    help="format of the mix; repeat it for more than one (default: wav)")
    sp.add_argument("--stems", choices=["wav", "flac"], default="wav", help="format of the separate tracks")
    sp.add_argument("--reaper", action="store_true", help="also a REAPER project")
    sp.add_argument("--ardour", action="store_true", help="also an Ardour project")
    sp = add("key", cmd_key, "key and chords of the jam, or of one track")
    sp.add_argument("track", nargs="?"), sp.add_argument("--section", help="only this section")
    sp = add("tab", cmd_tab, "plain text tablature of one track")
    sp.add_argument("track"), sp.add_argument("--section", help="only this section")
    sp.add_argument("--tuning", help="for example: drop d (default: guessed from the lowest note)")
    sp.add_argument("--save", metavar="FILE", help="also write it to a file")
    sp = add("zip", cmd_zip, "pack the whole jam into one ZIP file, with the mix, every track, the drum MIDI and the notes")
    sp.add_argument("file", nargs="?")
    sp = add("unzip", cmd_unzip, "unpack a jam from a ZIP file", False)
    sp.add_argument("file"), sp.add_argument("folder", nargs="?", default=".")
    if (Path(__file__).parent / "gui").is_dir():
        add("mcp", cmd_mcp, "MCP server for an AI app; it talks to the open window", False)
    ap.add_argument("--version", action="version", version=f"Guitar SketchPad {__version__}, (C) 2026 Bojan Bogdanović, GPL v3, no warranty")
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    a = ap.parse_args(argv)
    # section/set share option names with other parsers; normalise
    try:
        proj = Project.load(a.project) if a.needs_project else None
        # `section add` needs --start/--bpm/--ts defaults
        if a.cmd == "section" and a.action == "add":
            if not a.name or a.start is None or a.bpm is None:
                raise ValueError("section add NAME --start T --bpm B [--ts 4/4] [--downbeat T] [--notes ..]")
            a.ts = a.ts or "4/4"
        a.fn(a, proj)
    except (ValueError, KeyError, FileNotFoundError, FileExistsError, RuntimeError) as e:
        print(f"Error: {e.args[0] if isinstance(e, KeyError) else e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
