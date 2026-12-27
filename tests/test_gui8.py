# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""What beta 8 added to the window. Run: python tests/test_gui8.py"""
from fake_window import *
from scipy.signal import lfilter
import json, subprocess, zipfile
from PySide6.QtCore import QPoint
from sketchpad import bundle, facts, harmony, mcp, tab, voice
from sketchpad.gui import link, tools, voice_control
from sketchpad.gui.widgets import Lane
S = lambda t: int(t * SR)
CTRL, SHIFT, NONE = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton
opened = []
QMessageBox.exec = lambda self: opened.append(self.text())
lane = lambda name: next(x for x in w.lanes if x.track.name == name)

def fresh(*names, seconds=6, offsets=None):
    w.new_jam(); p = w.project; w._ensure_on_disk()
    for i, n in enumerate(names):
        p.add_audio(SOURCE[:S(seconds)] * 0.5, n, offset=(offsets or [0] * len(names))[i])
    window.mixer.auto_level(p); w._show_project(); w._save_now()
    return p

# ---- instruments ----
r = w.role; assert r.value() == "guitar"
r._open(); assert r.menu.isVisible(); r.menu.actions()[2].trigger(); r.menu.hide()
assert r.value() == "keys" and r.more.text() == " Keys" and r.more.isChecked()
r.buttons["bass"].click(); assert r.value() == "bass" and r.more.text() == " More"
r._open(); r.menu.hide(); assert r.value() == "bass"                               # closed without a choice
r._open(); r.menu.hide(); r._pick("vocal"); w.b_rec.click(); until(lambda: w.engine.recorded_seconds > 3, "take"); w.b_rec.click()
until(lambda: not w.busy, "tempo"); p = w.project; assert [(t.name, t.role) for t in p.tracks] == [("Vocal", "vocal")], p.tracks
x = w.lanes[0]; assert len(x.icon.menu().actions()) == 7
x.icon.menu().actions()[1].trigger(); assert p.tracks[0].role == "acoustic" and x.wave.color == theme.ROLE["acoustic"]
w._save_now(); assert Project.load(p.path).tracks[0].role == "acoustic"; w.undo(); assert p.tracks[0].role == "vocal"
r.set("guitar"); print("instruments OK")

# ---- several tracks at once ----
p = fresh("A", "B", "C", "D", offsets=[1, 2, 3, 4])
def click(name, mods=NONE, on="name"):
    ln = lane(name); QTest.mouseClick(ln.wave if on == "wave" else getattr(ln, on), LEFT, mods, QPoint(ln.wave.width() - 5, 60) if on == "wave" else QPoint(5, 5))
picked = lambda: {t.name for t in p.tracks if t.file in w.picked}
click("A", CTRL); click("C", CTRL, "level"); assert picked() == {"A", "C"} and lane("A").head.property("picked")
click("C", CTRL); assert picked() == {"A"}; click("C", SHIFT, "wave"); assert picked() == {"A", "B", "C"}
QTest.mouseClick(lane("D").head, LEFT, NONE, QPoint(3, 3)); assert picked() == {"D"}
w.activateWindow(); wait(20); QTest.keyClick(w, Qt.Key.Key_Escape); assert not picked()
click("A", CTRL); click("B", CTRL, "wave"); steps = len(w.past)
g = [t.gain_db for t in p.tracks]; lane("A").level_field.setValue(50); w._save_now()
assert [round(t.gain_db - o, 1) for t, o in zip(p.tracks, g)] == [-10, -10, 0, 0] and len(w.past) == steps + 1, (text, g, [t.gain_db for t in p.tracks], len(w.past), steps)
w.undo(); assert [t.gain_db for t in p.tracks] == g and picked() == {"A", "B"}
lane("B").mute.click(); assert [t.mute for t in p.tracks] == [True, True, False, False] and lane("A").mute.isChecked(); w._save_now(); w.undo()
assert not any(t.mute for t in p.tracks)
lane("A").solo.click(); assert w.soloed == {t.file for t in p.tracks[:2]}; lane("B").solo.click(); assert not w.soloed
def strip(name, a, b, mods=SHIFT, release=True):
    v = lane(name).wave; at = lambda t: QPoint(round(v.tl.x(t, v.width())), 5)
    QTest.mousePress(v, LEFT, NONE, at(a))
    for t in (a + (b - a) / 2, b):
        app.sendEvent(v, QMouseEvent(QEvent.Type.MouseMove, QPointF(at(t)), v.mapToGlobal(QPointF(at(t))), Qt.MouseButton.NoButton, LEFT, mods))
    if release: QTest.mouseRelease(v, LEFT, mods, at(b))
steps = len(w.past); strip("B", 4, 4.5, release=False); assert abs(lane("A").wave.ghost - 0.5) < 0.02 and lane("C").wave.ghost == 0; w.grab()
QTest.mouseRelease(lane("B").wave, LEFT, SHIFT, QPoint(5, 5)); o = [t.offset for t in p.tracks]
assert abs(o[0] - 1.5) < 0.02 and abs(o[1] - o[0] - 1) < 1e-6 and o[2:] == [3, 4] and len(w.past) == steps + 1, o
strip("B", 4, -9); o = [t.offset for t in p.tracks]; assert abs(o[0]) < 1e-6 and abs(o[1] - 1) < 1e-6; w.undo(); w.undo()
assert [t.offset for t in p.tracks] == [1, 2, 3, 4]
w._select(p.tracks[0], (3, 5)); assert lane("B").wave.sel == (3, 5) and lane("C").wave.sel is None
w.delete_part(); assert p.tracks[0].clips and p.tracks[1].clips and not p.tracks[2].clips
w.undo(); assert not p.tracks[0].clips; w._select(None, None); w._seek_click(4.0); w.split_here()
assert [len(t.clips or [0]) for t in p.tracks] == [2, 2, 1, 1]; strip("A", 2, 2.5); assert abs(p.tracks[0].offset - 1.5) < 0.02 and len(p.tracks[0].clips) == 2
w.undo(); w.undo(); assert w.a_del.isEnabled() and "tracks" in w.a_del.text()
w.a_del.trigger(); assert [t.name for t in p.tracks] == ["C", "D"] and not w.picked; w.undo(); assert len(p.tracks) == 4
print("several tracks OK")

# ---- reference track ----
wavio_file = tmp / "song.wav"; from sketchpad import wavio, mixer
wavio.write_wav(wavio_file, SOURCE[:S(14)] * 0.4, SR, 24)
p = fresh("Riff"); w.add_file(str(wavio_file), reference=True); ref = p.tracks[1]
assert ref.reference and w.tl.total > 13.9 and p.duration() == 6 and "not in the export" in w.status.text()
w._seek_click(10); w.toggle_play(); assert w.engine.state == "play" and w.engine._end == S(14) and len(w.engine.voices) == 2; w.stop()
p.sections = [window.Section("S", bpm=120)]; w.add_drums(); d = p.tracks[2]; assert d.kind == "drums" and p.track_end(d) < 9
done = []; real = dialogs.in_background
(p.path / "removed").mkdir(exist_ok=True); wavio.write_wav(p.path / "removed" / "old take.wav", SOURCE[:S(1)], SR, 24)
w.write_export(["wav", "flac", "mp3"], "flac", removed=True); until(lambda: not w.busy, "export"); wait(50)
out = next((p.path / "export").iterdir()); names = sorted(f.name for f in out.iterdir())
assert names == ["Drums.flac", "Riff.flac", "drums.mid", "mix.flac", "mix.mp3", "mix.wav", "notes.txt", "removed"], names
assert (out / "removed" / "old take.wav").read_bytes() == (p.path / "removed" / "old take.wav").read_bytes()
a, b, c = (wavio.read_wav(out / f"mix.{x}")[0] for x in ("wav", "flac", "mp3"))
assert len(a) == len(b) and np.abs(a - b).max() < 1e-6 and abs(len(c) - len(a)) < 3000 and len(a) < 9 * SR
notes = (out / "notes.txt").read_text(); assert "reference" in notes and "Key and chords" in notes, notes
next(x for x in lane("song").menu.actions() if x.isCheckable()).trigger()
assert not w.project.track("song").reference and p.duration() == 14 and p.track_end(p.tracks[2]) > 13; w.undo(); assert p.track("song").reference
d = tools.ExportDialog(w, [], "", [], True); assert not d.old.isEnabled() and not d.removed()
def answer(self):
    seen.append((self.old.isEnabled(), self.old.isChecked(), self.old.text())); self.old.setChecked(True); return 1
seen, asked = [], []; dlg, tools.ExportDialog.exec = tools.ExportDialog.exec, answer; write, w.write_export = w.write_export, lambda *a: asked.append(a)
w.export(); w.export(); tools.ExportDialog.exec, w.write_export = dlg, write
assert [s[:2] for s in seen] == [(True, False), (True, True)] and "(1, 0.3 MB)" in seen[0][2] and asked[0][3] is True and w.cfg["export_removed"], (seen, asked)
d = tools.ExportDialog(w, ["mp3"], ""); assert d.mix() == ["mp3"] and d.stems() == ""; d.boxes["mp3"].setChecked(False)
assert not d.buttons.buttons()[0].isEnabled(); print("reference track, MP3 and FLAC OK")

# ---- ZIP ----
z = tmp / "my jam.zip"; w.write_zip(z); until(lambda: not w.busy, "zip"); names = zipfile.ZipFile(z).namelist()
made = {n.split("/")[-1] for n in names if "/export/" in n}
assert len(names) - len(made) == 4 and not any("removed" in n or "REAPER" in n or "Ardour" in n for n in names), names
assert {"mix.wav", "drums.mid", "notes.txt", "Riff.wav", "Drums.wav"} <= made, made
old = [(t.name, t.offset, t.gain_db) for t in p.tracks]; w.open_zip(z)
assert w.project.path == tmp / "Jams" / "my jam" and [(t.name, t.offset, t.gain_db) for t in w.project.tracks] == old, (w.project.path, warnings)
w.open_zip(z); assert w.project.path.name == "my jam 2"
evil = tmp / "evil.zip"
with zipfile.ZipFile(evil, "w") as f:
    f.writestr("j/project.json", json.dumps({"name": "x", "tracks": []})); f.writestr("j/../../../boo.txt", "x"); f.writestr("j/audio/../../boo.wav", "x"); f.writestr("j/run.sh", "x")
w.open_zip(evil); assert not list(tmp.rglob("boo*")) and not list(tmp.rglob("run.sh"))
n = len(warnings); (tmp / "no.zip").write_text("no"); w.open_zip(tmp / "no.zip"); assert len(warnings) == n + 1 and "does not hold a jam" in warnings[-1]
with zipfile.ZipFile(tmp / "part.zip", "w") as f: f.writestr("project.json", json.dumps({"tracks": [{"name": "a", "file": "audio/a.wav"}]}))
w.open_zip(tmp / "part.zip"); assert "missing" in warnings[-1]; d = tools.ExportDialog(w, [], "", None); assert not d.daw and d.projects() == [] and d.buttons.buttons()[0].isEnabled(); d.close()
old_zip = tmp / "older.zip"                                        # as it was made up to 9.2: only the jam
with zipfile.ZipFile(z) as a, zipfile.ZipFile(old_zip, "w") as b: [b.writestr(n, a.read(n)) for n in names if "/export/" not in n]
w.open_zip(old_zip); assert [(t.name, t.offset, t.gain_db) for t in w.project.tracks] == old; print("ZIP OK")

# ---- key, chords, tab, the question for an AI chat ----
def string(n, t):                                    # a plucked string (Karplus-Strong)
    size = SR / (440 * 2 ** ((n - 69) / 12)); m = int(size); out = np.zeros(S(t)); out[:m] = np.random.default_rng(n).uniform(-1, 1, m)
    b = [0.0] * m + [1.0]; a = np.zeros(m + 2); a[0] = 1; f = size - m; g = 0.996; a[m] = -g * (1 - f); a[m + 1] = -g * f
    return lfilter([1.0], a, out)
def strum(notes, t): return sum(np.concatenate([np.zeros(i * 300), string(n, t)])[:S(t)] for i, n in enumerate(notes)) / 12
song = np.concatenate([strum(c, 2) for c in ([40, 47, 52, 55, 59, 64], [48, 52, 55, 60, 64], [43, 47, 50, 55, 59, 67], [50, 57, 62, 66])] * 2)
w.new_jam(); p = w.project; w._ensure_on_disk(); p.add_audio(song[:, None].astype(np.float32), "Chords"); p.sections = [window.Section("S", bpm=120)]; w._show_project(); w._save_now()
d = tools.HarmonyDialog(w, p); until(lambda: d.result, "chords"); assert "| Em" in d.details.toPlainText(), d.details.toPlainText()
d.explain.click(); text = QApplication.clipboard().text(); assert "Em" in text and "LUFS" in text and "Chords (guitar)" in text and str(p.path) not in text; d.accept()
names = [c[2] for c in d.chords]; assert names[0] == "Em" and {"C", "G"} <= set(names), d.chords; h0 = w.ruler.height(); w.tl.chords = d.chords; w.ruler.refresh(); assert w.ruler.height() == h0 + 20; w.grab()
d = tools.TabDialog(w, p); until(lambda: d.text, "tab"); assert "sketch" in d.text and "Em" in d.text and "E|" in d.text, d.text; d.copy_b.click(); assert QApplication.clipboard().text() == d.text
d.tuning.setCurrentIndex(3); until(lambda: "D|" in d.text, "drop D"); d.accept()
d = dialogs.AnalysisDialog(w, p, "check"); until(lambda: d.result, "check"); d.explain.click(); assert "Hz" in QApplication.clipboard().text(); d.accept(); print("key, chords, tab, Explain OK")

# ---- AI app ----
p = fresh("Left", "Right", "Late", offsets=[0, 0, 0.04]); p.tracks[1].gain_db += 8; w._save_now(); w._mix_changed()
os.environ["XDG_RUNTIME_DIR"] = str(tmp); assert not mcp.ask("get_jam", {})[0]
w.cfg["ai"] = True; w._start_link(); assert sys.platform == "win32" or oct(os.stat(mcp.address()).st_mode)[-3:] in ("600", "700"), oct(os.stat(mcp.address()).st_mode)
def ai(tool, during=None, **args):
    got = []; threading.Thread(target=lambda: got.append(mcp.ask(tool, args)), daemon=True).start()
    if during: until(lambda: app.activeModalWidget(), "question"); during(app.activeModalWidget())
    until(lambda: got, tool); return got[0]
ok, text = ai("get_jam"); j = json.loads(text); assert ok and [t["name"] for t in j["tracks"]] == ["Left", "Right", "Late"] and j["program"]["state"] == "stopped" and str(tmp) not in text
lane("Left").pan_field.setValue(-70); lane("Left").mute.click(); w._seek_click(2.5); w._select(p.tracks[1], (1, 2)); j = json.loads(ai("get_jam")[1])
assert j["tracks"][0]["pan"] == "L 70" and j["tracks"][0]["muted"] and j["program"]["cursor_s"] == 2.5 and j["program"]["selected_part"]["track"] == "Right"; lane("Left").mute.click(); w._select(None, None)
assert "Hz" in ai("check_sound")[1] and ai("compare_tracks", track_a="left", track_b="2")[0] and "key" in ai("key_and_chords")[1].lower()
assert not ai("compare_tracks", track_a="left", track_b="x")[0] and not ai("remove_tracks")[0] and not ai("_called")[0]
g = [t.gain_db for t in p.tracks]; ok, text = ai("propose_even_levels", lambda m: m.reject()); assert "against" in text and [t.gain_db for t in p.tracks] == g
w._save_now(); steps = len(w.past); ok, text = ai("propose_even_levels", lambda m: m.accept()); assert "agreed" in text and [t.gain_db for t in p.tracks] != g and len(w.past) == steps + 1, (text, g, [t.gain_db for t in p.tracks], len(w.past), steps)
w.undo(); assert [t.gain_db for t in p.tracks] == g
ok, text = ai("propose_alignment", lambda m: (m.ms.value() == -40 or 1 / 0, m.accept()), stays="Left", moves="Late"); assert "-40.0 ms" in text and p.track("Late").offset == 0, text; w.undo(); assert p.track("Late").offset == 0.04
w.toggle_record(); ok, text = ai("propose_even_levels"); assert not ok and "busy" in text; assert not ai("check_sound")[0] and ai("get_jam")[0]; w.stop()
d = link.LinkDialog(w, w.link, w.cfg); assert d.on.isChecked(); d.on.click(); assert not w.link.on and not w.cfg["ai"] and (sys.platform == "win32" or not os.path.exists(mcp.address())) and "not open" in mcp.ask("get_jam", {})[1]
assert json.loads(link.config_text())["mcpServers"]["guitar-sketchpad"]["args"][-1] == "mcp"; print("AI app OK")

# ---- several inputs ----
DEVS.append({"hostapi": 0, "name": "Mixer: USB Audio (hw:4,0)", "max_input_channels": 8, "max_output_channels": 2})
assert not w.input.buttons["several"].isVisible()
d = dialogs.AudioDialog(w, w.engine, w.cfg); assert not d.several.isVisibleTo(d)
d.device.setCurrentIndex(d.device.findText("Mixer: USB Audio")); assert d.several.isVisibleTo(d); d.several.setChecked(True); assert len(d.rows) == 8
for x in d.rows[4:]: d._drop_row(x)
d.rows[0].name.setText("Git"); d.rows[0].role.setCurrentIndex(0); d.rows[1].role.setCurrentIndex(2); d.rows[1].name.setText("Git")
d.rows[2].channel.setCurrentIndex(d.rows[2].channel.findText("3 + 4 (stereo)")); d._drop_row(d.rows[3]); d.add_b.click(); assert d.rows[3].value()["channels"] == [5]
assert len(d.meter.db) == 5, len(d.meter.db); d.accept(); w._set_cfg(); w._show_inputs(); w._back_restart()
assert w.cfg["input"] == "several" and w.input.buttons["several"].isVisible() and w.input.value() == "several"
assert w.engine.back_on and len(w.engine.back_meter) == 5
w.new_jam(); p = w.project; w.b_rec.click(); until(lambda: w.engine.recorded_seconds > 5, "band"); w.grab(); w.b_rec.click()
assert [(t.name, t.role, p.load_audio(t).shape[1]) for t in p.tracks] == [("Git", "guitar", 1), ("Git 2", "bass", 1), ("Input 3", "other", 2), ("Input 4", "other", 1)] or [t.name for t in p.tracks][:3] == ["Git", "Git 2", "Input 3"], [(t.name, t.role) for t in p.tracks]
x = [p.load_audio(t) for t in p.tracks]; assert len({len(y) for y in x}) == 1 and x[2].shape[1] == 2
until(lambda: not w.busy, "tempo"); w._save_now(); w.undo(); n = len(p.tracks); assert n in (0, 4)
until(lambda: w.engine.back_seconds > 6, "back"); w.b_take.click(); assert len(w.project.tracks) >= 4
m = widgets.Meter(); m.resize(200, 30)
for c in (1, 2, 3, 5, 8, 16, 32): m.reset(c); m.feed([0.5] * (c - 1) + [1.0]); m.grab(); assert m.clip
w.cfg["inputs"] = []; w._show_inputs(); assert w.input.value() == "mono"; w._set_cfg(device="Studio"); print("several inputs OK")

# ---- voice ----
class Words:
    def command(self, x): return "play"
voice.Recognizer, voice.ready = Words, lambda: True; voice_control.voice.ready = voice.ready
p = fresh("A"); w.obey("play"); assert w.engine.state == "play"; w.obey("play"); assert w.engine.state == "play"; w.obey("stop"); assert w.engine.state == "idle"
w._seek_click(3); w.obey("bookmark"); assert len(p.markers) == 1; w._save_now(); w.obey("undo"); assert not p.markers; w.obey("loop"); assert w.b_loop.isChecked(); w.obey("loop")
w.obey("from the start"); assert w.tl.cursor == 0; w.obey("record"); assert w.engine.state == "record"; w.obey("record"); assert w.engine.state == "record"; wait(150); w.obey("stop"); assert w.engine.state == "idle"
d = voice_control.VoiceDialog(w, w.voice, w.cfg); d.on.click(); assert w.voice.on and w.cfg["voice"]; wait(100); w.voice.heard.emit("loop"); assert "loop" in d.said.text(); d.accept()
w._show_voice(); assert w.b_voice.isVisible(); engine.refresh(); wait(50); assert w.voice.on; w.voice.stop(); w.cfg["voice"] = False; w._show_voice(); print("voice OK")
assert w.minimumSizeHint().width() <= NARROW, w.minimumSizeHint().width()
w.close(); shutil.rmtree(tmp, ignore_errors=True); print("\nALL OK"); sys.stdout.flush(); os._exit(0)
