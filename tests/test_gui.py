# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""The window, driven like a user would do it.
Run: python tests/test_gui.py"""
from fake_window import *

# ---- values ----
assert [widgets.db_to_percent(d) for d in (0, -10, 10, -60)] == [100, 50, 200, 0]
for pct in range(1, widgets.db_to_percent(24) + 1):
    back = widgets.db_to_percent(widgets.percent_to_db(pct))
    assert back == pct or pct < 3, (pct, back)
P = widgets.PanField.parse
assert [P(x) for x in ("L50", "50 r", "R 100", "c", "0", "-30", "l70%", "L120", "x")] == \
    [-50, 50, 100, 0, 0, -30, -70, None, None]
print("level and pan values OK")

# ---- devices ----
assert [d["name"] for d in engine.input_devices()] == ["Studio: USB Audio", "Webcam: USB Audio"]
assert engine.find_device("Studio") == 0 and engine.find_device("Webcam: USB Audio") == 2
try:
    engine.find_device("Missing card"); assert False
except engine.AudioError:
    pass
print("device list OK")

# ---- nothing on disk until something is recorded ----
assert not (tmp / "Jams").exists()
w.input.buttons["stereo"].click()
w.b_rec.click()
assert w.engine.state == "record"
assert not w.b_play.isEnabled() and not w.b_new.isEnabled()
until(lambda: w.engine.recorded_seconds > 16, "recording")
QTest.keyClick(w, Qt.Key.Key_Space)               # Space also ends a take
p = w.project
assert w.engine.state == "idle" and [t.name for t in p.tracks] == ["Guitar 1"]
a = p.load_audio(p.tracks[0])
assert a.shape[1] == 2 and np.allclose(a[:SR], SOURCE[:SR], atol=1e-4), "first take must not be trimmed"
until(lambda: p.sections, "tempo")
assert abs(p.sections[0].bpm - 120) < 1.5 and p.sections[0].time_sig == "4/4", p.sections
print("first take, stereo, tempo", p.sections[0].bpm, "OK")

# ---- drums follow the tempo ----
w.b_drums.click()
d = p.tracks[1]
assert d.kind == "drums"
before = p.load_audio(d).copy()
d.gain_db = -5.0
w.bpm.setValue(90)
until(lambda: not np.array_equal(p.load_audio(d)[:len(before)], before), "drums follow")
assert d.gain_db == -5.0 and len([t for t in p.tracks if t.kind == "drums"]) == 1
w.b_double.click(); assert p.sections[0].bpm == 180
w.b_half.click(); w.bpm.setValue(120)
x = p.sections[0].downbeat
w.b_beat_r.click(); assert abs(p.sections[0].downbeat - x - 0.5) < 1e-3
w.b_beat_l.click()
print("drums follow tempo, level kept OK")

# ---- typed values, live mix ----
lane = w.lanes[0]
auto = p.tracks[0].auto_db
assert p.tracks[0].gain_db == auto and lane.level_field.text() == "100 %"
lane.level_field.setValue(80)
assert abs(p.tracks[0].gain_db - auto + 3.22) < 0.01
w.set_unit("dB"); assert lane.level_field.text() == "-3.2 dB"
lane.level_field.setValue(-6); w.set_unit("%"); assert lane.level_field.text() == "66 %"
lane.pan_field.setFocus()
lane.pan_field.selectAll()
QTest.keyClicks(lane.pan_field, "L70"); QTest.keyClick(lane.pan_field, Qt.Key.Key_Return)
assert p.tracks[0].pan == -0.7 and lane.pan.value() == -70 and w.engine.state == "idle"
out = np.zeros((SR, 2), np.float32)
w.engine._pos = 0
w.engine._mix(out)
from sketchpad import mixer
assert np.allclose(out, np.clip(mixer.mixdown(p)[:SR], -1, 1), atol=1e-5), "what you hear = what is exported"
print("typed values, live mix equals export OK")

# ---- play to the end, second take is lined up ----
w.volume_field.changed.emit(-3.0); assert w.volume.value() == -30 and abs(w.engine.volume - 10 ** -.15) < 1e-6
w.volume.setValue(60); assert w.engine.volume == 1 and w.volume_field.value() == w.volume_field.maximum() == 100
w.volume.setValue(-300); assert w.engine.volume == 0 and w.volume_field.value() == 0
w.volume.setValue(-60); assert w.volume_field.value() == 66
w.toggle_play(); assert w.engine.state == "play"
until(lambda: w.engine.state == "idle", "end of playback")
w.role.buttons["bass"].click()
w._seek_click(4.0)
w.b_rec.click()
until(lambda: w.engine.recorded_seconds > 3, "second take")
w.b_rec.click()
b = p.tracks[-1]
assert (b.name, b.role, b.offset, b.pan) == ("Bass", "bass", 4.0, 0.0), b
trim = round(0.03 * SR)
assert np.allclose(p.load_audio(b)[:SR], SOURCE[trim:trim + SR], atol=1e-4), "round trip must be cut"
print("overdub from the cursor OK")

# ---- a renamed track keeps its file, a new take must not overwrite it ----
keep = p.load_audio(b).copy()
w.lanes[-1].name.setText("Solo"); w.lanes[-1]._rename()
assert b.name == "Solo"
w._seek_click(0.0); w.b_rec.click()
until(lambda: w.engine.recorded_seconds > 1, "third take")
w.b_rec.click()
assert p.tracks[-1].name == "Bass" and p.tracks[-1].file != b.file
again = Project.load(p.path)
assert np.array_equal(again.load_audio(again.track("Solo")), keep)
w.remove_track(p.tracks[-1])
assert len(list((p.path / "removed").iterdir())) == 1 and len(p.tracks) == 3
print("rename, new take, remove OK")

# ---- sections ----
QInputDialog.getText = staticmethod(lambda *a, **k: ("Chorus", True))
s1 = p.sections[0]
w._seek_click(s1.downbeat + 8 + 0.05); w.add_section()       # 50 ms beside the bar line
assert abs(p.sections[1].start - s1.downbeat - 8) < 1e-3 and p.sections[1].downbeat == p.sections[1].start
assert [s.name for s in p.sorted_sections()] == ["Section 1", "Chorus"]
w.bpm.setValue(140); w.sig.setCurrentText("3/4"); w.sig.activated.emit(0)
assert (p.sections[1].bpm, p.sections[1].time_sig, p.sections[0].bpm) == (140, "3/4", 120)
w._seek_click(1.0); assert w.section.currentText() == "Section 1" and w.bpm.value() == 120
print("sections OK")

# ---- a jam from beta 2: same sound, new numbers; unknown fields do not stop it ----
import json
old = tmp / "old"
shutil.copytree(p.path, old)
j = json.loads((old / "project.json").read_text())
for t in j["tracks"]:
    t.pop("auto_db"); t["from_the_future"] = 1
j.pop("drum_bars"), j.pop("drum_room")
(old / "project.json").write_text(json.dumps(j))
q = Project.load(old)
assert [t.gain_db for t in q.tracks] == [t.gain_db for t in p.tracks]
assert abs(mixer.reference_db(q, q.tracks[0]) - auto) < 3 and q.tracks[0].gain_db == p.tracks[0].gain_db
print("older jam OK")

# ---- drum room ----
lane = next(x for x in w.lanes if x.track.kind == "drums")
wait(500)                                    # drums still being made for the last edit
dry, gain = p.load_audio(d).copy(), d.gain_db
lane.room.setValue(60)
until(lambda: p.load_audio(d).shape[1] == 2, "room")
assert lane.room_field.value() == 60 and d.gain_db == gain and len(p.load_audio(d)) == len(dry)
lane.room_field.setValue(0)
until(lambda: p.load_audio(d).shape[1] == 1, "dry again")
assert np.array_equal(p.load_audio(d), dry)
print("drum room OK")

# ---- analysis ----
for mode in ("compare", "check"):
    dlg = dialogs.AnalysisDialog(w, p, mode)
    dlg.show()
    until(lambda: dlg.result, mode, 40000)
    text = dlg.summary.text()
    assert "sp set" not in text and "--" not in text and not dlg.chart.full.isNull(), text
    dlg._save(); dlg.accept()
assert sorted(f.suffix for f in (p.path / "analysis").iterdir()) == [".png", ".png", ".txt", ".txt"]
print("compare and check with saved report OK")

# ---- audio window ----
dlg = dialogs.AudioDialog(w, w.engine, w.cfg)
assert dlg.device.currentText() == "Studio: USB Audio" and w.engine.state == "listen"
until(lambda: max(dlg.meter.db) > -40, "level in the audio window")
dlg.accept()
assert w.engine.state == "idle" and w.cfg["device"] == "Studio: USB Audio"
fail_open[0] = 1; w.toggle_play(); assert w.engine.state == "play" and not warnings   # retried
w.stop()
fail_open[0] = 2; w.toggle_play(); assert w.engine.state == "idle" and "could not be opened" in warnings[-1]
w.cfg["device"] = "Webcam: USB Audio"; w.b_rec.click()
assert w.engine.state == "idle" and "Mono" in warnings[-1], warnings
w.cfg["device"] = "Studio"; fail_open[0] = 0
print("audio window, device errors OK")

# ---- export ----
QMessageBox.exec = lambda self: 0
w.write_export()
until(lambda: not w.busy, "export")
out = next((p.path / "export").iterdir())
assert {f.name for f in out.iterdir()} == {"Guitar 1.wav", "Drums.wav", "Solo.wav", "mix.wav", "drums.mid", "notes.txt"}
print("export OK")

# ---- device lost while recording: the take is kept ----
n = len(p.tracks)
w.b_rec.click()
until(lambda: w.engine.recorded_seconds > 1, "take")
w.engine._stream.run = False
until(lambda: w.engine.state == "idle", "device lost")
assert len(p.tracks) == n + 1 and "stopped working" in warnings[-1]
print("device lost, take kept OK")

# ---- drums first, then play along; tap tempo ----
first_jam = p.path
w.activateWindow(); wait(50)                               # the test screen does not do it after a dialog
w.new_jam(); p = w.project
assert w.bars.isVisible() and not w.b_find.isVisible() and not p.path.exists()
clock = [100.0]
window.time = types.SimpleNamespace(monotonic=lambda: clock[0])
for gap in (0, .5, .5, .5, 1.0, .5):                      # 120 BPM with one missed tap
    clock[0] += gap
    QTest.keyClick(w, Qt.Key.Key_T)
until(lambda: p.sections, "taps")
assert p.sections[0].bpm == 120, p.sections
w.bars.setValue(4); w.b_drums.click()
assert [t.kind for t in p.tracks] == ["drums"] and abs(p.track_end(p.tracks[0]) - 8) < 0.01
w.bars.setValue(6)
until(lambda: abs(p.track_end(p.tracks[0]) - 12) < 0.01, "more bars")
w.role.buttons["guitar"].click(); w.b_rec.click()
until(lambda: w.engine.recorded_seconds > 14, "play along")
w.b_rec.click()
assert p.tracks[-1].name == "Guitar 1" and p.sections[0].bpm == 120 and p.sections[0].downbeat == 0
assert np.allclose(p.load_audio(p.tracks[-1])[:SR], SOURCE[trim:trim + SR], atol=1e-4)
along = p.path
assert p.track_end(p.tracks[0]) > 13.9 and w.bars.value() == 6          # drums reach the end of the take
w.new_jam(); p = w.project                                 # tempo typed, no drums: only beat 1 is looked for
w.bpm.setValue(120); w.b_rec.click()
until(lambda: w.engine.recorded_seconds > 10, "take with known tempo")
w.b_rec.click()
until(lambda: not w.busy, "beat 1")
assert p.sections[0].bpm == 120 and abs(p.sections[0].downbeat - 0.37) < 0.03, p.sections
w.open_jam(first_jam); p = w.project
print("drums first, tap tempo OK")

# ---- parts, undo, bookmarks, solo, whole mix, tags ----
def drag(wave, a, b, double=False):
    at = lambda t: QPoint(round(w.tl.x(t, wave.width())), 40)
    if double:
        QTest.mouseDClick(wave, Qt.MouseButton.LeftButton, pos=at(a)); return
    QTest.mousePress(wave, Qt.MouseButton.LeftButton, pos=at(a))
    for t in (a + (b - a) / 2, b):
        app.sendEvent(wave, QMouseEvent(QEvent.Type.MouseMove, QPointF(at(t)), wave.mapToGlobal(QPointF(at(t))),
                                        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    QTest.mouseRelease(wave, Qt.MouseButton.LeftButton, pos=at(b))


def key(k, mod=Qt.KeyboardModifier.NoModifier):
    w.setFocus(); QTest.keyClick(w, k, mod)


def lane_of(name): return next(x for x in w.lanes if x.track.name == name)


CTRL = Qt.KeyboardModifier.ControlModifier
w.open_jam(along); p = w.project                           # 120 BPM, beat 1 at 0
w.activateWindow(); wait(50)
assert not w.a_undo.isEnabled() and len(w.past) == 1
g = p.track("Guitar 1"); file = p.path / g.file
raw, whole = file.read_bytes(), p.load_audio(g).copy()
drag(lane_of("Guitar 1").wave, 4.03, 5.98)                          # snaps to beats 4.0 and 6.0
assert w.sel and w.sel[0] is g and abs(w.sel[1] - 4) < 1e-6 and abs(w.sel[2] - 6) < 1e-6, w.sel
key(Qt.Key.Key_Delete)
S = lambda t: round(t * SR)
now = p.load_audio(g)
assert len(now) == len(whole) and not now[S(4):S(6)].any() and np.array_equal(now[S(6) + 200:], whole[S(6) + 200:])
key(Qt.Key.Key_Z, CTRL); g = p.track("Guitar 1")
assert np.array_equal(p.load_audio(g), whole) and g.clips is None
w.redo(); g = p.track("Guitar 1"); assert np.array_equal(p.load_audio(g), now)
w.undo(); g = p.track("Guitar 1")
wave = lane_of("Guitar 1").wave                                     # copy 2..4 to 8, then move it to 10
drag(wave, 2, 4); key(Qt.Key.Key_C, CTRL); w._seek_click(8.02); key(Qt.Key.Key_V, CTRL)
x = p.load_audio(g)
assert np.array_equal(x[S(8) + 200:S(10) - 200], whole[S(2) + 200:S(4) - 200]) and w.sel[1:] == (8, 10), w.sel
drag(wave, 9, 11.03)
x = p.load_audio(g)
assert np.array_equal(x[S(10) + 200:S(12) - 200], whole[S(2) + 200:S(4) - 200]) and not x[S(8):S(10)].any()
assert file.read_bytes() == raw, "the recording is never written"
w._select(None, None); w._seek_click(1.0); key(Qt.Key.Key_S)
drag(lane_of("Guitar 1").wave, 0.4, 0, double=True)
assert w.sel == (g, 0, 1.0), w.sel
again = Project.load(p.path); assert np.array_equal(again.load_audio(again.track("Guitar 1")), p.load_audio(g))
while len(w.past) > 1: w.undo()
g = p.track("Guitar 1"); assert np.array_equal(p.load_audio(g), whole)
lane_of("Guitar 1").wave.pick.emit(1.0); w.delete_part()            # an empty track is still a track
assert not len(p.load_audio(g)) and len(w.lanes) == 2
w.undo()
print("select, delete, copy, move, split OK")

drum = p.load_audio(p.track("Drums")).copy()
w.remove_track(p.track("Guitar 1")); assert not file.exists() and len(w.lanes) == 1
w.remove_track(p.track("Drums")); assert not w.lanes
w.undo(); assert np.array_equal(p.load_audio(p.track("Drums")), drum[:len(p.load_audio(p.track("Drums")))])
w.undo(); assert file.read_bytes() == raw and np.array_equal(p.load_audio(p.track("Drums")), drum)
lane = lane_of("Guitar 1"); before = lane.track.gain_db
for v in (60, 70, 80): lane.level_field.setValue(v)                 # one slider move is one step
w.bpm.setValue(100); w.undo(); w.undo()
assert p.track("Guitar 1").gain_db == before and p.sections[0].bpm == 120
print("undo of removed tracks, levels, tempo OK")

w._seek_click(3.0); w.toggle_play(); wait(100); key(Qt.Key.Key_B); w.stop()
assert len(p.markers) == 1 and p.markers[0].text == "Mark 1" and p.markers[0].time >= 3 and w.ruler.row
flag = w.ruler._flags()[0].center(); w._seek_click(0.0)
QTest.mouseClick(w.ruler, Qt.MouseButton.LeftButton, pos=flag.toPoint())
assert w.tl.cursor == p.markers[0].time
w.rename_mark(p.markers[0]); assert p.markers[0].text == "Chorus"
w.remove_mark(p.markers[0]); assert not w.ruler.row


def heard():
    out, vol = np.zeros((SR, 2), np.float32), w.engine.volume
    w.engine._pos, w.engine.volume = 0, 1.0                         # the listening volume is another thing
    w.engine._mix(out)
    w.engine.volume = vol
    return out


w.master_field.setValue(80)
assert abs(p.master_db + 3.22) < 0.01
full = np.clip(mixer.mixdown(p)[:SR], -1, 1); assert np.allclose(heard(), full, atol=1e-5)
lane_of("Guitar 1").solo.click(); alone = heard(); assert not np.allclose(alone, full, atol=1e-3)
p.track("Drums").mute = True; assert np.allclose(alone, mixer.mixdown(p)[:SR], atol=1e-5); p.track("Drums").mute = False
assert np.allclose(np.clip(mixer.mixdown(p)[:SR], -1, 1), full)      # solo is not in the export
lane_of("Guitar 1").solo.click(); assert np.allclose(heard(), full, atol=1e-5)
w.set_tags("progress", "riff, slow, riff"); assert w.b_tags.isVisible() and w.b_tags.text() == "In progress \u00b7 riff, slow"
assert Project.load(p.path).tags == ["riff", "slow"] and "riff" in w._recent_tags(str(p.path))
w.open_jam(first_jam); p = w.project
print("bookmarks, solo, whole mix, tags OK")

# ---- drums only in some parts ----
w.open_jam(along); p = w.project
def hit_times(): return sorted({round(t, 2) for t, _, _ in drums.drum_hits(p, drums.full_length(p))})
def sel(a, b, name="Guitar 1"): w._select(p.track(name), (a, b))
p.drum_bars = 0
assert p.duration() < drums.full_length(p) <= p.duration() + 4.01 and drums.full_length(p) % 2 < 1e-6
sel(4.1, 7.8); w.drums_in_part(False)                                # to whole bars: 4 to 8
h = hit_times(); assert not [t for t in h if 4 <= t < 8] and 3.75 in h and 8 in h
assert p.drum_parts == [[0, 4], [8, None]] and Project.load(p.path).drum_parts == p.drum_parts
x = p.load_audio(p.track("Drums")); assert not x[S(4.9):S(7.99)].any() and x[S(8):S(8.1)].any()
from sketchpad import midi
f = midi.write_drum_midi(p, tmp / "gap.mid"); size = f.stat().st_size
w.bpm.setValue(119); wait(500)                                      # the gap stays when the tempo changes
h = hit_times(); assert not [t for t in h if 4.1 < t < 8] and [t for t in h if t > 8.1] and [t for t in h if t < 4]
w.undo(); assert p.sections[0].bpm == 120
w.undo(); assert p.drum_parts is None and 5 in hit_times()
midi.write_drum_midi(p, f); assert f.stat().st_size > size
w.remove_track(p.track("Drums")); sel(2, 6); w.b_drums.click()          # only there
assert min(hit_times()) == 2 and max(hit_times()) < 6 and p.track("Drums")
sel(8, 10); w.drums_in_part(True); assert p.drum_parts == [[2, 6], [8, 10]]
w._select(p.track("Drums"), (0, 12)); w.delete_part(); assert "Drums" not in [t.name for t in p.tracks]
w.b_drums.click(); assert p.drum_parts is None and 0 in hit_times()
sel(4, 8); w.add_section(); w.bpm.setValue(90); wait(500)               # a part with its own tempo
assert [(s.start, s.bpm) for s in p.sorted_sections()] == [(0, 120), (4, 90), (8, 120)], p.sections
assert p.sorted_sections()[2].downbeat == 8
w.open_jam(along); p = w.project; end = p.duration()
p.drum_bars = 16; w._refresh(); assert w.bars.isVisible()                # drums made first keep their length
assert drums.full_length(p) == 32
w.remove_track(p.track("Drums")); assert not w.bars.isVisible()
p.drum_bars = 16; w._select(None, None); w._refresh(); w.b_drums.click()       # a count left over from an empty jam
assert p.drum_bars == 0 and p.track_end(p.track("Drums")) <= end + 4.01 and not w.bars.isVisible()
w.undo(); w.undo()
print("drums in parts, section from a part OK")

# ---- loop ----
eng = engine.Engine(SR); eng.state = "play"
ramp = (np.arange(4 * SR, dtype=np.float32) / (4 * SR))[:, None]
eng.voices = (engine.Voice(ramp, 0, 1.0, 1.0),); eng._end = 4 * SR; eng.set_loop((1.0, 1.5)); eng.seek(0.9)
got = []
for _ in range(200):
    out = np.zeros((480, 2), np.float32); eng._play_block(out); got.append(out)
got = np.concatenate(got)[:, 0]
k = S(0.6); assert abs(got[k - 200] - ramp[S(1.5) - 200, 0]) < 1e-6 and abs(got[k + 200] - ramp[S(1) + 200, 0]) < 1e-6
assert abs(got[k + S(0.5) + 200] - got[k + 200]) < 1e-7 and got.max() <= 1.5 / 4
sel(2, 3); w.activateWindow(); wait(30); key(Qt.Key.Key_L); assert w.tl.loop == (2, 3) and w.b_loop.isChecked()
w._seek_click(0.5); w.toggle_play(); assert w.engine._pos >= S(2)
seen = []
until(lambda: seen.append(w.tl.cursor) or len(seen) > 40, "loop"); assert w.engine.state == "play" and 1.95 < min(seen) and max(seen) < 3.05
sel(5, 6); assert w.tl.loop == (5, 6)
w.stop(); w._select(None, None); w.b_loop.click(); assert w.tl.loop is None and w.engine.loop is None
w._seek_click(5.0); w.b_loop.click(); assert w.tl.loop == (4, 8); w.b_loop.click()
print("loop OK")

# ---- zoom ----
wave = lane_of("Guitar 1").wave; W = wave.width()
assert not w.time_bar.isEnabled() and w.tl.x(0, W) == 0
def wheel(x, mods, dy=120):
    app.sendEvent(wave, QWheelEvent(QPointF(x, 40), wave.mapToGlobal(QPointF(x, 40)), QPoint(), QPoint(0, dy),
                                    Qt.MouseButton.NoButton, mods, Qt.ScrollPhase.NoScrollPhase, False))
t = w.tl.t(W * 0.4, W)
for _ in range(6): wheel(W * 0.4, CTRL)
assert abs(w.tl.t(W * 0.4, W) - t) < 0.02 and w.tl.span < w.tl.total / 3 and w.time_bar.isEnabled()
at = w.tl.start; wheel(5, Qt.KeyboardModifier.ShiftModifier, -120); assert w.tl.start > at
w.time_bar.setValue(w.time_bar.maximum()); assert abs(w.tl.start + w.tl.span - w.tl.total) < 0.02
w.zoom_fit(); w.tl.show(8, 4); w._show_view()
drag(wave, 9.02, 10.98); assert w.sel[1:] == (9, 11), w.sel               # the mouse is right when zoomed
w._seek_click(11); w.toggle_play(); until(lambda: w.tl.cursor > 12.3, "page"); assert w.tl.start > 9; w.stop()
for _ in range(20): w.zoom(2)
assert w.tl.span == 2; w.zoom_fit(); assert w.tl.start == 0 and w.tl.span == w.tl.total
w.new_jam(); assert w.bars.value() == 24 and w.project.drum_bars == 0       # a minute at 100 BPM
print("zoom OK")
w.open_jam(first_jam); p = w.project

# ---- the last 60 seconds: where a take lands ----
eng = engine.Engine(SR); eng._back_latency = eng._out_latency = 0.02
song = SOURCE[: S(6)]
def fill(events, total, t0=100.0):
    """events: (moment, sound); the input as the device delivers it, in blocks."""
    x = np.zeros((S(total), 2), np.float32)
    for at, y in events: x[S(at):S(at) + len(y)] += y[: len(x) - S(at)]
    eng.clear_back(); eng._back_chunks.extend((i, x[i:i + 480], t0 + i / SR) for i in range(0, len(x), 480)); return x
def heard(a, b, pos, t0=100.0): eng._heard.extend((t0 + a + k / 100, S(pos) + 480 * k) for k in range(int((b - a) * 100)))
x = fill([(3, song)], 20); take, start = eng.grab()
assert start is None and abs(len(take) / SR - 6.4) < 0.6 and np.abs(take).max() == np.abs(song).max()     # silence left out
assert (fill([], 5) == 0).all() and eng.grab() is None
x = fill([(3, song)], 20); heard(2, 10, 30); take, start = eng.grab()                                 # along with the jam
assert abs(start - 30) < 1e-3 and np.array_equal(take[:S(7)], x[S(2):S(9)]), start
take, start = eng.grab(60.0, 5.0); assert np.array_equal(take[:S(5)], x[S(2.025):S(7.025)])            # measured delay
x = fill([(1, song), (12, song)], 20); heard(0, 5, 0); assert eng.grab()[1] is None                    # played on after the jam
x = fill([(0, song), (6, song)], 9); heard(0, 4, 8); heard(4, 8, 8); heard(8, 8.6, 8)                 # loop: the full round
take, start = eng.grab(); assert abs(start - 8) < 1e-3 and np.array_equal(take[:S(3)], x[S(4):S(7)])
x = fill([(0, song)], 6); heard(-3, 6, 0); take, start = eng.grab(); assert abs(start - 3) < 1e-2      # began before the minute

n = len(p.tracks)
assert w.engine.back_on and w.b_back.text() != " 60 s"                                                # on from the start
w.a_back.trigger(); assert not w.engine.back_on and not w.cfg["always_back"] and w.b_back.text() == " 60 s"
w.b_back.click(); assert w.engine.back_on and w.cfg["always_back"] and w.a_back.isChecked()
until(lambda: w.engine.back_seconds > 9, "back"); wait(120); assert w.b_back.text() != " 60 s" and max(w.meter.db) > -40
kept = w.engine.back_seconds; w.b_back.click(); assert not w.engine.back_on and w.engine.back_seconds >= kept and w.b_take.isEnabled()   # off, and nothing is lost
w._seek_click(2.0); w.b_take.click(); assert len(p.tracks) == n + 1 and not w.b_take.isEnabled(); w.undo(); assert len(p.tracks) == n
w.b_back.click(); assert w.engine.back_on; until(lambda: w.engine.back_seconds > 9, "back")
w._seek_click(2.0); t0 = time.time(); w.b_take.click()
left = w.engine.back_seconds; assert left < (time.time() - t0) * SPEED + 1, left                      # started again from nothing
assert len(p.tracks) == n + 1 and p.tracks[-1].offset == 2.0 and p.track_end(p.tracks[-1]) > 8
w.b_rec.click(); assert w.engine.state == "record" and not w.engine.back_on; wait(150); w.b_rec.click()
assert w.engine.back_on; w.undo(); w.undo(); assert len(p.tracks) == n
w.toggle_play(); wait(50); assert w.engine.back_on and w.engine.state == "play"; w.stop()
w.a_back.trigger(); assert not w.engine.back_on and not w.cfg["always_back"]
print("last 60 seconds OK")

# ---- level all, align two recordings ----
g = p.track("Guitar 1"); g.gain_db += 7; p.tracks[1].gain_db -= 3; old = [t.gain_db for t in p.tracks]
w._mix_changed(); w._save_now(); w.level_all()
assert all(t.gain_db == t.auto_db for t in p.tracks) and w.lanes[0].level_field.text() == "100 %"
w.undo(); assert [t.gain_db for t in p.tracks] == old
g = p.track("Guitar 1")                                          # one guitar recorded much quieter; the mix too loud
quiet = p.add_audio(p.raw_audio(g.file) * 0.15, "Quiet"); hot = np.clip(p.raw_audio(g.file)[:S(8)] * 3, -1, 1)
bad = p.add_audio(hot, "Hot"); p.master_db = 9.0; w._show_project(); w._save_now(); steps = len(w.past)
w.level_all(); text = w.status.text()
loud = [mixer.loudness(p.load_audio(t), SR) + t.gain_db for t in p.tracks if t.role == "guitar"]
assert max(loud) - min(loud) < 0.11, loud
assert np.abs(mixer.mixdown(p)).max() <= 0.8901 and p.master_db < 9 and len(w.past) == steps + 1
assert "Quiet:" in text and "whole mix" in text and "Hot clipped" in text and w.master_field.text() != "100 %", text
m = p.master_db; w.level_all(); assert p.master_db == m and "already" in w.status.text()
w.undo(); assert p.master_db == 9 and p.track("Quiet").gain_db == 0
p.tracks = [t for t in p.tracks if t.name not in ("Quiet", "Hot")]; p.master_db = 0.0; w._save_now(); w._show_project()
from sketchpad import align
g = p.track("Guitar 1"); late = p.add_audio(p.raw_audio(g.file)[:S(12)], "Late", offset=0.04); w._show_project(); w._save_now()
dlg = dialogs.AlignDialog(w, p, w.engine, w.cfg)
dlg.move_.setCurrentIndex(dlg.move_.findText("Late")); dlg.still.setCurrentIndex(dlg.still.findText("Guitar 1"))
assert dlg.ms.value() == -40 and "40 ms late" in dlg.message.text(), dlg.message.text()
dlg.listen.click(); assert w.engine.state == "play" and w.engine.voices[1].start == 0; wait(60)
dlg.accept(); assert w.engine.state == "idle"
w.shift_track(dlg.moving(), dlg.shift(), dlg.part()); assert p.track("Late").offset == 0
w.undo(); assert p.track("Late").offset == 0.04
w._select(p.track("Late"), (4.0, 7.0)); dlg = dialogs.AlignDialog(w, p, w.engine, w.cfg, w.sel)
assert dlg.moving().name == "Late" and dlg.ms.value() == -40 and dlg.part() == (4, 7)
x = p.load_audio(p.track("Late")).copy(); w.shift_track(dlg.moving(), dlg.shift(), dlg.part()); dlg.reject()
y = p.load_audio(p.track("Late")); assert np.array_equal(y[:S(3.9)], x[:S(3.9)]) and np.array_equal(y[S(4.1):S(6.5)], x[S(4.14):S(6.54)])
for bpm in (96, 150):                                              # another guitar part, and the drums
    a, b = riff(SR, bpm, 4, 4), riff(SR, bpm, 4, 4, seed=9)
    for ms in (-90, 0, 35):
        r = align.find_shift(a[:, None], np.roll(b, S(ms / 1000))[:, None], SR); assert abs(r.seconds * 1000 + ms) < 3, r
w.open_jam(first_jam); p = w.project
print("level all, align OK")

# ---- a whole recording moved by hand ----
w.new_jam(); p = w.project; w._ensure_on_disk()
y = SOURCE[: S(5)].copy(); y[: S(0.3)] = 0                                    # silence before the playing
A = p.add_audio(y, "A", offset=1.0); B = p.add_audio(y[S(0.2):], "B", offset=3.0); w._show_project(); w._save_now()
def strip(a, b, mods=Qt.KeyboardModifier.NoModifier, name="B", release=True):
    v = lane_of(name).wave; at = lambda t: QPoint(round(v.tl.x(t, v.width())), 5)
    QTest.mousePress(v, Qt.MouseButton.LeftButton, mods, at(a))
    for t in (a + (b - a) / 2, b):
        app.sendEvent(v, QMouseEvent(QEvent.Type.MouseMove, QPointF(at(t)), v.mapToGlobal(QPointF(at(t))),
                                     Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, mods))
    if release: QTest.mouseRelease(v, Qt.MouseButton.LeftButton, mods, at(b))
wa, wb = (lane_of(x).wave for x in "AB")
gap = wa.clips[0][2] - 1.0; assert 0.29 < gap < 0.45 and abs(wb.clips[0][2] - 3.0 - gap + 0.2) < 0.002, (wa.clips, wb.clips)
steps = len(w.past)
strip(5, 3.04, release=False); assert w.tl.guide == 1.0
QTest.mouseRelease(wb, Qt.MouseButton.LeftButton, pos=QPoint(5, 5)); assert B.offset == 1.0 and w.tl.guide is None and len(w.past) == steps + 1   # start on start
assert "0:01.00" in w.status.text()
strip(3, 3.21); assert abs(B.offset - 1.2) < 0.002                               # first sound on first sound
strip(3, 2.5, Qt.KeyboardModifier.ShiftModifier); assert abs(B.offset - 0.7) < 0.02 and B.offset != 1.0
strip(3, -9); assert B.offset == 0.0
w.undo(); w.undo(); w.undo(); w.undo(); assert p.track("B").offset == 3.0 and p.track("B").clips is None
B = p.track("B"); w._select(None, None); w._seek_click(5.0); w._select(B, (5, 5)); w.split_here()         # a piece of a split recording
assert len(lane_of("B").wave.clips) == 2
strip(6, 8, Qt.KeyboardModifier.ShiftModifier); c = lane_of("B").wave.clips
assert len(c) == 2 and c[0][:2] == (3, 5) and abs(c[1][0] - 7) < 0.02
strip(4, 4); assert w.sel[0] is B and w.sel[1:] == (3, 5)                            # a click only marks it
w.open_jam(first_jam); p = w.project
print("moving a recording OK")

# ---- languages: files complete, Latin made from Cyrillic, everything shown in Serbian ----
import subprocess
from sketchpad import i18n
langs = Path(i18n.LANG_DIR)
sums = {f.name: f.read_bytes() for f in langs.glob("*.conf")}
r = subprocess.run([sys.executable, str(langs / "update.py")], capture_output=True, text=True)
assert r.returncode == 0, r.stdout
assert sums == {f.name: f.read_bytes() for f in langs.glob("*.conf")}, "run lang/update.py"
assert [c for c, _ in i18n.languages()] == ["en", "sr-Cyrl", "sr-Latn"]
for code, word, pan in (("sr-Cyrl", "Сними", "Л 70"), ("sr-Latn", "Snimi", "L 70")):
    i18n.set_language(code)
    v = window.Window(); v.open_jam(first_jam)
    assert v.b_rec.text().strip() == word and v.lanes[0].pan_field.text() == pan, v.lanes[0].pan_field.text()
    menus = [x.title() for x in v.findChildren(QMenu)]
    assert {"sr-Cyrl": "Језик", "sr-Latn": "Jezik"}[code] + " (Language)" in menus, menus
    assert widgets.PanField.parse("R30") == widgets.PanField.parse(i18n.tr("R") + "30") == 30
    dlg = dialogs.AnalysisDialog(v, v.project, "compare")
    until(lambda: dlg.result, "compare in Serbian")
    assert "quieter" not in dlg.summary.text() and "Level" not in dlg.details.toPlainText()
    dlg.accept(); v.close()
bad = tmp / "bad.conf"
bad.write_text("Added {name}. = Dodato {ime}\n")
i18n._texts.update(i18n.read_conf(bad)); assert i18n.tr("Added {name}.", name="x") == "Added x."
i18n.set_language("../x"); assert i18n.tr("Record") == "Record"
i18n.set_language("en")
print("languages OK")

# ---- rename jam, new jam, reopen ----
w.title.setText("Rainy riff"); w._rename_jam()
assert p.path == tmp / "Jams" / "Rainy riff" and (p.path / "project.json").exists()
w.new_jam(); assert not w.project.tracks and w.empty.isVisible()
assert w.open_jam(tmp / "Jams" / "Rainy riff") and w.project.name == "Rainy riff" and len(w.lanes) == n + 1
p = w.project
d = next(t for t in p.tracks if t.kind == "drums")
good = p.load_audio(d).copy()
p.replace_audio(d, good * 0); w._save_now(); w.open_jam(p.path)      # old drums are made again
assert np.array_equal(w.project.load_audio(w.project.track("Drums")), good)
assert not w.open_jam(tmp) and "no jam" in warnings[-1]
w.close()
w2 = window.Window(); w2.open_last()
assert w2.project.name == "Rainy riff" and w2.cfg["volume_db"] == -6.0
w2._set_cfg(volume_db=6.0); w2.close(); config.save({**config.load(), "volume_db": 6.0})       # as older versions could save it
w3 = window.Window(); assert w3.cfg["volume_db"] == 0 and w3.engine.volume == 1 and w3.volume_field.value() == 100; w3.close()
print("rename, new, reopen OK")
shutil.rmtree(tmp, ignore_errors=True)
print("\nALL OK")
sys.stdout.flush()
os._exit(0)
