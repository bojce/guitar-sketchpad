# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Pictures of the window for the PDF manual and the README, made without a screen and without a sound card.

    python packaging/manual/pictures.py FOLDER LANGUAGE LOOK      for example: build/manual sr-Cyrl retro

jam.json holds the outlines of a real jam (two guitars, a bass, the drums); the sound is not in it.
Writes LANGUAGE-LOOK.png, twice the size of the window, and LANGUAGE-LOOK.json with the places of the controls."""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_SCALE_FACTOR", "2")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
out, lang, look = Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3]
sys.argv = ["pictures"]
from fake_window import *  # noqa: E402,F403
from PySide6.QtGui import QFont  # noqa: E402
from sketchpad import i18n  # noqa: E402
from sketchpad.gui import app as gui_app, tools  # noqa: E402

w.close()
app.setFont(QFont("Ubuntu", 10))
i18n.set_language(lang), theme.use(look), theme.dress(app)
app.installTranslator(gui_app.ButtonTexts(app))
wait(50)
jam, sr = json.loads((HERE / "jam.json").read_text()), lang.startswith("sr")


def sound(points, pitch):
    """A tone with the outline of the recording: enough for a picture."""
    n = int(len(points) / jam["per_second"] * SR)
    a = np.interp(np.arange(n) / SR * jam["per_second"], np.arange(len(points)), np.array(points) / 100)
    return (a * np.sin(2 * np.pi * pitch * np.arange(n) / SR)).astype("f4")[:, None]


v = window.Window()
v._back_restart = lambda *a, **k: None
v._render_drums = lambda *a, **k: None
v.show(), v.resize(1720, 1010)
p = v.project
v._ensure_on_disk()
tr = i18n.tr
names = {"guitar": tr("Guitar"), "bass": tr("Bass"), "drums": tr("Drums")}
for i, t in enumerate(jam["tracks"]):
    p.add_audio(sound(t["outline"], (196, 147, 65, 100)[i]), names[t["role"]] + (f" {i + 1}" if t["role"] == "guitar" else ""), role=t["role"])
    p.tracks[-1].pan = t["pan"]
p.tracks[-1].kind, p.drum_room = "drums", 0.4
p.sections = [window.Section("Риф" if sr else "Riff", bpm=183, time_sig="4/4")]
v._show_project()
v.title.setText("Свирка - Мој риф" if sr else "Jam - My Riff"), v.title.setCursorPosition(0)
for lane in v.lanes:
    lane.level_field.setValue(80)
v.master_field.setValue(90)
wait(150)
for t in (v.back_timer, v.save_timer, v.drum_timer, v.tick):
    t.stop()
v.engine.stop_back()
v.input.set("stereo")
v.tl.cursor = 5.2
v.time.setText("0:05.2")
if v.retro:
    v.b_play.hold(True), v.counter.show_seconds(42.0, True), v.b_back.shine(True), v.b_back.hold(True)
else:
    v.b_play.setText(tr(" Stop")), v.b_play.setIcon(theme.icon("stop"))
v.out_meter.reset(2), v.out_meter.feed([0.42, 0.5])
for m, x in zip(v.vu, (0.02, 0.95, 0.85)):
    m.timer.stop()
    m.at = x
for lane in v.lanes:                                      # as large as they were in the real jam
    lane.wave.gain *= 100 / 60 / max(1e-6, float(lane.wave.peaks.max()) * lane.wave.gain) * max(jam["tracks"][v.lanes.index(lane)]["outline"]) / 100
    lane.wave.redraw()
v.b_take.setEnabled(True)
v.status.setText("")
v._show_view()
app.processEvents()
out.mkdir(parents=True, exist_ok=True)
v.grab().save(str(out / f"{lang}-{look}.png"))


def place(x):
    q = x.mapTo(v, QPoint(0, 0))
    return [q.x(), q.y(), q.x() + x.width(), q.y() + x.height()]


places = {"window": [0, 0, v.width(), v.height()], "row": place(v.b_play.parentWidget()), "tempo_row": place(v.tempo_panel), "lane": place(v.lanes[0]),
          "last_lane": place(v.lanes[-1]), "master": place(v.master_panel)}
places |= {n: place(getattr(v, n)) for n in ("b_play", "b_rec", "bpm", "b_find", "b_beat_r", "b_compare", "b_check", "b_export", "input")}
(out / f"{lang}-{look}.json").write_text(json.dumps(places))
d = tools.ExportDialog(v, ["wav"], "wav", ["reaper"])
d.show(), wait(50)
d.grab().save(str(out / f"{lang}-{look}-export.png"))
os._exit(0)
