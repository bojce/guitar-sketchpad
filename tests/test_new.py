# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Stereo tracks, pan at centre, drum MIDI export, two-track comparison."""
import sys, tempfile, struct
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from sketchpad import wavio, drums, midi, compare
from sketchpad.project import Project, Section
from sketchpad.cli import main, parse_pan, fmt_pan
from make_test_audio import riff

SR = 48000
ok = True
def check(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name, extra)
    ok &= bool(cond)

def read_midi(path):
    """Minimal SMF reader -> (ppq, tracks: list of (abs_tick, bytes))."""
    b = Path(path).read_bytes()
    assert b[:4] == b"MThd"
    fmt, ntrk, ppq = struct.unpack(">HHH", b[8:14])
    pos, tracks = 14, []
    for _ in range(ntrk):
        assert b[pos:pos+4] == b"MTrk"
        ln = struct.unpack(">I", b[pos+4:pos+8])[0]
        d, i, tick, ev = b[pos+8:pos+8+ln], 0, 0, []
        while i < len(d):
            v = 0
            while True:
                c = d[i]; i += 1; v = (v << 7) | (c & 0x7F)
                if c < 0x80: break
            tick += v
            if d[i] == 0xFF:
                ln2 = d[i+2]; ev.append((tick, d[i:i+3+ln2])); i += 3 + ln2
            else:
                ev.append((tick, d[i:i+3])); i += 3
        tracks.append(ev); pos += 8 + ln
    return fmt, ppq, tracks

tmp = Path(tempfile.mkdtemp())

# pan parsing / display
check("parse_pan", parse_pan("L70") == -0.7 and parse_pan("R100") == 1.0 and parse_pan("C") == 0
      and parse_pan("-0.5") == -0.5 and parse_pan("60") == 0.6)
check("fmt_pan", fmt_pan(-0.7) == "L70" and fmt_pan(0) == "C" and fmt_pan(0.6) == "R60")

# project: verse 80/4 + chorus 120/3, downbeat not at 0, chorus starting mid-bar
proj = tmp / "idea"
main(["new", str(proj)])
verse = riff(SR, 80, 4, 8, seed=1)
chorus = riff(SR, 120, 3, 12, offset=0.1, seed=2)
mono = np.concatenate([verse[: int((0.37 + 8*4*0.75) * SR)], chorus])
st = np.stack([mono, np.roll(mono, 480) * 0.8], axis=1)           # fake stereo (delay on R)
wavio.write_wav(tmp/"st.wav", st, SR)
wavio.write_wav(tmp/"mono.wav", mono, SR)
check("import stereo", main(["-p", str(proj), "import", str(tmp/"st.wav"), "--name", "Guitar 1"]) == 0)
check("import mono", main(["-p", str(proj), "import", str(tmp/"mono.wav"), "--name", "Guitar 2"]) == 0)
p = Project.load(proj)
check("stereo kept", p.load_audio(p.track("Guitar 1")).shape[1] == 2)
check("new tracks start at centre", all(t.pan == 0.0 for t in p.tracks))
main(["-p", str(proj), "section", "add", "Verse", "--start", "0", "--bpm", "80", "--ts", "4/4", "--downbeat", "0.37"])
main(["-p", str(proj), "section", "add", "Chorus", "--start", "24.0", "--bpm", "120", "--ts", "3/4", "--downbeat", "24.47"])
check("drums", main(["-p", str(proj), "drums"]) == 0)
p = Project.load(proj)
check("drums at centre", p.track("Drums").pan == 0.0)
check("set pan L70", main(["-p", str(proj), "set", "Guitar 1", "--pan", "L70"]) == 0
      and abs(Project.load(proj).track("Guitar 1").pan + 0.7) < 1e-9)
check("export", main(["-p", str(proj), "export"]) == 0)
mf = proj / "export" / "drums.mid"
check("drums.mid written", mf.exists())

# MIDI: tempo map + notes land at the same seconds as the rendered drums
p = Project.load(proj)
fmt, ppq, (cond, notes) = read_midi(mf)
check("SMF type 1, 2 tracks", fmt == 1 and ppq == midi.PPQ)
tempos = [(t, int.from_bytes(e[3:6], "big")) for t, e in cond if e[1] == 0x51]
sigs = [(t, e[3], 2 ** e[4]) for t, e in cond if e[1] == 0x58]
marks = [(t, e[3:].decode()) for t, e in cond if e[1] == 0x06]
def t2s(tick):
    sec, last_t, us = 0.0, 0, tempos[0][1]
    for tt, u in tempos:
        if tt > tick: break
        sec += (tt - last_t) * us / 1e6 / ppq; last_t, us = tt, u
    return sec + (tick - last_t) * us / 1e6 / ppq
ons = [(t2s(t), e[1]) for t, e in notes if len(e) == 3 and e[0] == 0x99]
total = drums.full_length(p)
hits = drums.drum_hits(p, total)
check("same number of notes as drum hits", len(ons) == len(hits), f"{len(ons)} vs {len(hits)}")
err = max(abs(a[0] - b[0]) for a, b in zip(sorted(ons), sorted(hits)))
check("notes at the drum hit times (< 1 ms)", err < 0.001, f"max err {err*1000:.3f} ms")
check("GM notes only 36/38/42", {k for _, k in ons} <= {36, 38, 42})
check("markers = section names", [m for _, m in marks] == ["Verse", "Chorus"], marks)
def sig_at(sec):
    tick = [t for t, m in marks if m == sec][0]
    return [(n, d) for t, n, d in sigs if t == tick][0], t2s(tick)
(v, vt), (c, ct) = sig_at("Verse"), sig_at("Chorus")
check("verse 4/4 at its downbeat", v == (4, 4) and abs(vt - 0.37) < 0.001, f"{v} {vt:.4f}")
check("chorus 3/4 at its downbeat", c == (3, 4) and abs(ct - 24.47) < 0.001, f"{c} {ct:.4f}")
check("every section starts on a bar line", all(
    sum(1 for t, n, d in sigs if t <= tick) >= 1 for tick, _ in marks))
bpm_at_chorus = [60e6 / u for t, u in tempos if t == [t for t, m in marks if m == "Chorus"][0]]
check("chorus tempo 120", abs(bpm_at_chorus[0] - 120) < 0.01)

# compare: same part on the same side clashes; hard L/R does not; copies correlate
cmp_p = tmp / "cmp"; main(["new", str(cmp_p)])
g = riff(SR, 100, 4, 8, seed=5)
wavio.write_wav(tmp/"g.wav", g, SR)
main(["-p", str(cmp_p), "import", str(tmp/"g.wav"), "--name", "A"])
main(["-p", str(cmp_p), "import", str(tmp/"g.wav"), "--name", "B"])
q = Project.load(cmp_p)
q.track("B").gain_db = q.track("A").gain_db - 4.0
r = compare.compare(q, q.track("A"), q.track("B"))
check("level difference ~4 dB", abs((r.a.loudness - r.b.loudness) - 4.0) < 0.3, f"{r.a.loudness} {r.b.loudness}")
check("same part centred -> clear clash", any(b["grade"] == "strong" for b in r.bands))
check("identical copies correlate", r.correlation > 0.95)
q.track("B").gain_db = q.track("A").gain_db
q.track("A").pan, q.track("B").pan = -1.0, 1.0
r = compare.compare(q, q.track("A"), q.track("B"))
check("hard left/right -> no clash", not any(b["clash"] for b in r.bands), [b["clash_share"] for b in r.bands])
check("position read correctly", r.a.balance_db > 20 and r.b.balance_db < -20)
check("clipping flag on positive peaks", compare._stats(q.track("A"), np.array([[1.2, 0.1]] * 4800, dtype=np.float32), SR, 2)[0].clipping)
q.save()
check("compare CLI + --save", main(["-p", str(cmp_p), "compare", "A", "B", "--save"]) == 0
      and any((cmp_p / "analysis").glob("*.txt")) and any((cmp_p / "analysis").glob("*.png")))

# report comments: quieter + clipping with times, same place, clash
g2 = g.copy(); g2[int(1.5 * SR)] = 1.0; g2[int(4.25 * SR)] = -1.0; g2[int(4.26 * SR)] = 1.0
wavio.write_wav(tmp/"g2.wav", g2, SR)
main(["-p", str(cmp_p), "import", str(tmp/"g2.wav"), "--name", "C"])
q = Project.load(cmp_p)
q.track("A").pan = 0.0
q.track("C").gain_db = q.track("A").gain_db - 4.0
c = compare.compare(q, q.track("A"), q.track("C"))
cm = compare.comments(c)
txt = "\n".join(cm)
print(txt)
check("clip events at 0:01.50 and 0:04.25 (negative peak counts too, close hits merged)",
      c.b.clip_times == [1.5, 4.25], c.b.clip_times)
check("comment: quieter by ~4 dB with %", "C is about 4 dB quieter than A (sounds about 24% quieter)" in txt)
check("comment: clipping with times", "2 peaks that hit clipping" in txt and "0:01.50" in txt and "0:04.25" in txt)
check("comment: same place", "C sits in the same place as A (the centre)" in txt)
check("comment: clash range merged", "They clash clearly in" in txt and "Hz - " in txt and "pan them apart" in txt)
check("full report has summary + details", compare.full_report(c).count("Summary") == 1
      and "Frequency bands" in compare.full_report(c))
q.track("A").pan, q.track("C").pan = -0.6, 0.6
txt2 = "\n".join(compare.comments(compare.compare(q, q.track("A"), q.track("C"))))
print(txt2)
check("apart: no 'pan them apart' tip", "they are apart" in txt2 and "Tip: pan them apart" not in txt2)
check("all-fine comments", "No clipping in either recording." in "\n".join(
      compare.comments(compare.compare(q, q.track("A"), q.track("B")))))
# tone check: pink-like balance is fine; boosted low mids = mud; boosted 2-5 kHz = harsh
from scipy.signal import lfilter, butter
from sketchpad import tone
def pink(n, seed=0):
    w = np.random.default_rng(seed).standard_normal(n)
    x = lfilter([0.049922035, -0.095993537, 0.050612699, -0.004408786],
                [1, -2.494956002, 2.017265875, -0.522189400], w)
    x = lfilter(*butter(4, 70, "highpass", fs=SR), x)          # no sub rumble
    return (x / np.abs(x).max() * 0.3).astype(np.float32)
def boost(x, lo, hi, db):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR)
    X[(f >= lo) & (f < hi)] *= 10 ** (db / 20)
    return (np.fft.irfft(X, len(x)) * 0.5).astype(np.float32)
res = {}
for name, sig in (("fine", pink(SR * 8)), ("mud", boost(pink(SR * 8), 200, 500, 16)),
                  ("harsh", boost(pink(SR * 8), 2000, 5000, 10))):
    d = tmp / f"tone_{name}"; main(["new", str(d)])
    wavio.write_wav(tmp / f"{name}.wav", sig, SR)
    main(["-p", str(d), "import", str(tmp / f"{name}.wav"), "--name", "Guitar 1"])
    res[name] = "\n".join(tone.comments(tone.check(Project.load(d))))
print(res["fine"])
check("tone: balanced -> nothing to fix", "nothing to fix" in res["fine"])
cf = tone.check(Project.load(tmp / "tone_fine"))
check("tone: pink reaches the top (per-octave reach)", cf.highest_hz > 15000 and cf.lowest_hz < 90,
      f"{cf.lowest_hz}-{cf.highest_hz}")
check("tone: guitar-only sketch not flagged for missing bass", "No bass or drums in this sketch" in res["fine"])
check("tone: mud", "Muddy" in res["mud"] and "nothing to fix" not in res["mud"])
check("tone: harsh", "Harsh" in res["harsh"] and "nothing to fix" not in res["harsh"])
d = tmp / "tone_fine"
main(["-p", str(d), "import", str(tmp / "mud.wav"), "--name", "Guitar 2"])
main(["-p", str(d), "set", "Guitar 1", "--gain", "-12"])
txt = "\n".join(tone.comments(tone.check(Project.load(d))))
check("tone: names the track causing the mud", "Most of it comes from Guitar 2" in txt, txt)
check("check CLI + --save", main(["-p", str(d), "check", "--save"]) == 0
      and any((d / "analysis").glob("*check mix.png")) and main(["-p", str(d), "check", "Guitar 1"]) == 0)

# ---- a section a hair beside the bar line of the one before: no doubled hit, no lost bar ----
from sketchpad import midi as _midi
for st, db, first in ((3.91, 3.91, 3.91), (3.91, 3.89, 3.89), (3.86, 3.86, 3.86), (3.80, 3.80, 3.80)):
    q = Project(path=Path("unused"))
    q.sections = [Section("A", 0, 115, "3/4", 0.7295), Section("B", st, 115, "3/4", db)]
    kicks = sorted(t for t, i, v in drums.drum_hits(q, 12.1) if i == "kick")
    gaps = np.diff(kicks)
    assert abs(gaps - 1.565).max() < 0.07 and min(abs(k - first) for k in kicks) < 1e-6, (st, db, kicks)
    segs = _midi.tempo_map(q, 12.1)
    assert all(100 < s["qpm"] < 130 for s in segs), segs
    for k in kicks:
        assert abs(_midi.tick_to_seconds(segs, _midi.seconds_to_tick(segs, k)) - k) < 1e-3
print("section beside a bar line OK")

print("\nALL OK" if ok else "\nSOME FAILED")
sys.exit(0 if ok else 1)
