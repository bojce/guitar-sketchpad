# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Typed commands that came with 2.0. Run: python tests/test_cli.py"""
import contextlib, io, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["SKETCHPAD_CONFIG_DIR"] = tempfile.mkdtemp()
import numpy as np
from make_test_audio import riff
from sketchpad import cli, wavio
from sketchpad.project import Project

SR, tmp = 48000, Path(tempfile.mkdtemp())
def sp(*a, code=0):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        assert cli.main(["-p", str(tmp / "jam"), *map(str, a)]) == code, (a, out.getvalue())
    return out.getvalue()
jam = lambda: Project.load(tmp / "jam")

x = np.asarray(riff(SR, 100, 4, 8), "f4")
x = x.reshape(len(x), -1)[:, :1]
wavio.write_wav(tmp / "a.wav", x, SR, 24); wavio.write_wav(tmp / "b.wav", np.concatenate([np.zeros((960, 1), "f4"), x * 0.3]), SR, 24)
sp("new", tmp / "jam"); sp("import", tmp / "a.wav", "--name", "One"); sp("import", tmp / "b.wav", "--name", "Two")
sp("import", tmp / "a.wav", "--name", "Song", "--reference"); assert jam().track("Song").reference and "REFERENCE" in sp("info")
assert "20.0 ms late" in sp("align", "One", "Two") and jam().track("Two").offset == 0
sp("align", "One", "Two", "--apply"); assert abs(jam().track("Two").offset + 0.02) < 1e-4
sp("align", "One", "One", code=1)
assert "Two:" in sp("level"); sp("master", "-3"); assert jam().master_db == -3 and "-3.0" in sp("master")
sp("edit", "One", "delete", "1", "2"); p = jam(); y = p.load_audio(p.track("One")); assert not np.abs(y[int(1.1 * SR):int(1.9 * SR)]).any() and np.abs(y[2 * SR:3 * SR]).any()
sp("edit", "One", "copy", "2", "3", "--to", "1"); p = jam(); y = p.load_audio(p.track("One")); assert np.allclose(y[int(1.2 * SR):int(1.8 * SR)], y[int(2.2 * SR):int(2.8 * SR)], atol=1e-4)
sp("edit", "One", "move", "2", "3", code=1)
sp("section", "add", "A", "--start", "0", "--bpm", "100"); sp("drums"); sp("drums", "--without", "0:05-0:10"); p = jam()
d = p.load_audio(p.track("Drums")); assert not np.abs(d[int(6.5 * SR):int(7 * SR)]).max() > 1e-3 and np.abs(d[:SR]).max() > 0.01; sp("drums", "--everywhere"); assert jam().drum_parts is None
sp("tag", "riff, slow", "--status", "idea"); assert jam().tags == ["riff", "slow"] and jam().status == "idea"
sp("set", "Two", "--name", "Lead"); f = jam().track("Lead").file; sp("remove", "Lead"); assert (tmp / "jam/removed" / Path(f).name).exists() and len(jam().tracks) == 3
sp("export", tmp / "out", "--reaper", "--ardour", "--stems", "flac"); assert next((tmp / "out").rglob("*.rpp")) and next((tmp / "out").rglob("*.ardour")) and not list((tmp / "out").glob("Song*"))
# a quiet recording: the faders stay within Ardour's +6 dB, and fader x part is still the gain heard here
from sketchpad import daw, mixer
p = jam(); t = daw.tracks(p)[0]; t.auto_db, t.gain_db, t.pan, p.master_db = 20.0, 23.0, 0.8, 9.0
knob, part = daw.split(p, t, daw.fader(t)); assert knob <= mixer.db_to_lin(6) + 1e-9 and daw.master(p) == 6
assert abs(knob * part * mixer.db_to_lin(daw.master(p)) / (daw.fader(t) * mixer.db_to_lin(9)) - 1) < 1e-9
t.gain_db, t.pan, p.master_db = 20.0, 0.0, 0.0; assert abs(daw.split(p, t, daw.fader(t))[0] - 1) < 1e-9
print("ALL OK")
