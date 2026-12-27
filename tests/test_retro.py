# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""The controls of the retro desk. Run: python tests/test_retro.py"""
from fake_window import *
from sketchpad.gui import retro

w.close()
theme.use("retro"); theme.dress(app)
v = window.Window(); v.show(); v._ensure_on_disk()
v.project.add_audio(np.tile(SOURCE[:, :1], (6, 1)).astype("f4"), "Riff", role="guitar"); v._show_project()
click = lambda b: (QTest.mouseClick(b, Qt.MouseButton.LeftButton), app.processEvents())
assert v.minimumSizeHint().width() <= NARROW, v.minimumSizeHint().width()

click(v.b_play); assert v.engine.state == "play" and v.b_play.held and not v.b_rec.held
click(v.b_stop); assert v.engine.state == "idle" and not v.b_play.held
click(v.b_loop); assert v.tl.loop and v.b_loop.lit and not v.b_loop.held          # up again, the lamp stays on
click(v.b_loop); assert not v.tl.loop and not v.b_loop.lit
click(v.role.keys["bass"]); assert v.role.value() == "bass" and [k.held for k in v.role.keys.values()] == [False, True, False]
v.role._pick("keys"); assert v.role.value() == "keys" and v.role.keys["other"].held and not v.role.keys["bass"].held
at = lambda x: (QTest.mouseClick(v.input, Qt.MouseButton.LeftButton, pos=QPoint(x, 25)), app.processEvents())
at(120); assert v.input.value() == "stereo" == v.cfg["input"] and len(v._channels()) == 2
at(67); assert v.input.value() == "mono" == v.cfg["input"]
v.cfg["inputs"] = [{"name": "Vox", "role": "vocal", "channels": [1]}]; v._show_inputs(); at(67); assert v.input.value() == "several" and not v.meter.isHidden()
at(5); assert v.input.value() == "mono"
click(v.b_rec); until(lambda: v.engine.state == "record", "recording"); assert v.b_rec.held and not v.b_play.held and v.meter.isHidden()
until(lambda: v.out_meter.db[0] > -60, "the mix is shown during a take")
v.meter.feed([1.0]); wait(50); assert v.vu[0].clipped; v.meter.feed([0.1]); assert v.vu[0].clipped; v.meter.reset(1); assert not v.vu[0].clipped
wait(200); n = len(v.project.tracks); click(v.b_stop); assert v.engine.state == "idle" and not v.b_rec.held and not v.b_play.held
until(lambda: len(v.project.tracks) == n + 1, "the new track")
c = v.counter
c.show_seconds(9.5, True); assert c.at == 9; c.show_seconds(9.85, True); assert 9.4 < c.at < 9.6; c.grab()

# ---- the choice of the look ----
S = Qt.ColorScheme
hints = types.SimpleNamespace(colorScheme=lambda: scheme[0]); scheme = [S.Unknown]
theme.QGuiApplication = types.SimpleNamespace(styleHints=lambda: hints)
assert config.DEFAULTS["theme"] == "retro-system"
for sch, retro_, modern in ((S.Unknown, "retro-light", "dark"), (S.Light, "retro-light", "light"), (S.Dark, "retro", "dark")):
    scheme[0] = sch; assert (theme.resolve("retro-system"), theme.resolve("system")) == (retro_, modern), sch
    assert [theme.resolve(x) for x in ("light", "dark", "retro", "retro-light")] == ["light", "dark", "retro", "retro-light"]
config.save({"theme": "dark"}); assert config.load()["theme"] == "dark"             # a choice made earlier stays
again = []; window.Window.reopen = staticmethod(lambda old: again.append(theme.name))
u = window.Window(); u.show(); acts = [x for x in u.look_menu.actions() if not x.isSeparator()]
assert [x.text() for x in acts if x.isChecked()] == ["Modern", "Dark"], [x.text() for x in acts if x.isChecked()]
acts[0].trigger(); assert u.cfg["theme"] == "retro" and again == ["retro"] and config.load()["theme"] == "retro"
u = window.Window(); u.show(); acts = [x for x in u.look_menu.actions() if not x.isSeparator()]
acts[4].trigger(); assert u.cfg["theme"] == "retro-system"
u = window.Window(); u.show(); scheme[0] = S.Light; again.clear(); u.system_look(); assert again == ["retro-light"], again
from sketchpad import i18n
from sketchpad.gui import widgets
r = retro.InstrumentKeys(); r._pick("vocal"); assert r.keys["other"].text_ == "Vocal"; r._pick("bass"); assert r.keys["other"].text_ == "More" and r.value() == "bass"
r = widgets.Instruments(); r._pick("vocal"); assert r.more.text() == " Vocal" and r.value() == "vocal"
r.buttons["guitar"].click(); assert r.more.text() == " More" and r.value() == "guitar"
from sketchpad.gui import help as help_, tools
for lang, end in (("en", "en"), ("sr-Cyrl", "sr"), ("sr-Latn", "sr")):               # the manual in the language of the window
    i18n.set_language(lang); assert i18n.language() == lang and help_.manual().name == f"Guitar-SketchPad-manual-{end}.pdf"
    assert help_.manual().read_bytes()[:5] == b"%PDF-"
    d = tools.ExportDialog(u, ["wav"], "wav"); d.show(); wait(20)
    assert all(b.width() >= b.sizeHint().width() for b in d.boxes.values()), lang    # nothing is cut off
    d.close()
i18n.set_language("en"); h = help_.HelpDialog(u); h.show(); assert h.pdf.isVisible(); h.close()
for x in app.topLevelWidgets():           # stops the sound of every window: Windows can crash on leaving while it runs
    x.close()
wait(100); print("retro OK", flush=True); os._exit(0)
