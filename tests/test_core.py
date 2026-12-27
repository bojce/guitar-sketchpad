# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from sketchpad import wavio, analysis, drums, mixer
from sketchpad.project import Project, Section
from sketchpad.cli import main
from make_test_audio import riff

SR = 48000
ok = True
def check(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name, extra)
    ok &= bool(cond)

# wav roundtrip 24-bit
tmp = Path(tempfile.mkdtemp())
x = (np.sin(np.arange(SR)/20.0) * 0.5).astype(np.float32)
wavio.write_wav(tmp/"a.wav", x, SR, 24)
y, sr = wavio.read_wav(tmp/"a.wav")
check("wav 24-bit roundtrip", sr == SR and y.shape == (SR, 1) and np.abs(y[:,0]-x).max() < 2e-7, f"err={np.abs(y[:,0]-x).max():.2e}")

# tempo / meter detection
for bpm, nb in ((100, 4), (80, 4), (120, 3), (140, 4), (90, 3)):
    sig = riff(SR, bpm, nb, bars=max(6, int(25 / (nb * 60 / bpm))), seed=bpm)
    r = analysis.analyze(sig, SR)
    d_ok = min(abs(r.downbeat - 0.37) % (nb*60/bpm), nb*60/bpm - abs(r.downbeat - 0.37) % (nb*60/bpm)) < 0.03
    check(f"detect {bpm} BPM {nb}/4", abs(r.bpm - bpm) / bpm < 0.02 and r.time_sig == f"{nb}/4",
          f"-> {r.bpm} {r.time_sig} downbeat={r.downbeat} conf={r.confidence} alts={r.alt_bpm} scores={r.meter_scores}")
    check(f"  downbeat near 0.37 ({bpm}/{nb})", d_ok)

# project + sections + drums + mix + export via CLI
proj = tmp / "idea"
check("new", main(["new", str(proj)]) == 0)
verse = riff(SR, 80, 4, 8, seed=1)
chorus = riff(SR, 120, 3, 12, offset=0.1, seed=2)
full = np.concatenate([verse[: int((0.37 + 8*4*0.75) * SR)], chorus])
wavio.write_wav(tmp/"take.wav", full, SR)
check("import", main(["-p", str(proj), "import", str(tmp/"take.wav"), "--name", "Guitar 1"]) == 0)
check("analyze", main(["-p", str(proj), "analyze", "--apply"]) == 0)
sec2_start = (0.37 + 8*4*0.75)
check("section add", main(["-p", str(proj), "section", "add", "Chorus", "--start", f"{sec2_start}", "--bpm", "120", "--ts", "3/4", "--notes", "bass follows melody"]) == 0)
check("section set verse", main(["-p", str(proj), "section", "set", "1", "--bpm", "80", "--ts", "4/4", "--notes", "palm mute"]) == 0)
check("analyze section 2", main(["-p", str(proj), "analyze", "--section", "Chorus", "--apply"]) == 0)
check("drums", main(["-p", str(proj), "drums"]) == 0)
p = Project.load(proj)
check("drums track exists", any(t.kind == "drums" for t in p.tracks))
d = p.load_audio(p.track("Drums"))[:, 0]
bar = p.sorted_sections()[-1].bar_seconds()
check("drums end one bar after the take", bar - 0.1 * bar < len(d) / SR - len(full) / SR < 2 * bar + 0.01, f"{len(d)} vs {len(full)}")
check("drums not clipped, not silent", 0.2 < np.abs(d).max() <= 1.0)
mix = mixer.mixdown(p)
check("mix stereo & finite", mix.shape[1] == 2 and np.isfinite(mix).all(), f"peak={np.abs(mix).max():.2f}")
check("export", main(["-p", str(proj), "export"]) == 0)
check("files", (proj/"export"/"mix.wav").exists() and (proj/"export"/"Guitar 1.wav").exists() and (proj/"export"/"Drums.wav").exists())
m, _ = wavio.read_wav(proj/"export"/"mix.wav")
check("mix peak <= -1 dBFS", np.abs(m).max() <= 0.8913 + 1e-4, f"{np.abs(m).max():.3f}")
check("note+mark+info", main(["-p", str(proj), "note", "idea: heavy verse, waltz chorus"]) == 0 and main(["-p", str(proj), "mark", "0:12.5", "drop to half time?"]) == 0 and main(["-p", str(proj), "info"]) == 0)

# drums align with the riff: onset of first kick near the detected downbeat
p = Project.load(proj)
s1 = p.sorted_sections()[0]
kpos = np.argmax(np.abs(p.load_audio(p.track("Drums"))[:,0]) > 0.05) / SR
check("first drum hit near section downbeat", abs(kpos - s1.downbeat) < 0.02 or abs((kpos - s1.downbeat) % s1.bar_seconds()) < 0.02, f"kick {kpos:.3f}s downbeat {s1.downbeat}")
print("\nALL OK" if ok else "\nSOME FAILED")
sys.exit(0 if ok else 1)
