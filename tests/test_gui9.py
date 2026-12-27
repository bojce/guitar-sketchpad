"""What beta 9 added: themes, project export, Help, About, first run. Run: python tests/test_gui9.py"""
from fake_window import *
import hashlib, http.server, json, stat, threading, zipfile
from xml.etree import ElementTree as ET
from sketchpad import cli, config, daw, i18n, place
from sketchpad.gui import app as gui_app, first_run, help, link, theme, tools
from sketchpad.gui.widgets import Knob, Lane

# ---- themes ----
w = window.Window(); w.show(); p = w.project; w._ensure_on_disk()
t = np.arange(SR * 4) / SR
for name, role, f in (("Ritam", "guitar", 196.0), ("Bas", "bass", 65.4), ("Uvezeni bubnjevi", "drums", 100.0)):
    p.add_audio((0.2 * np.sin(2 * np.pi * f * t)).astype("f4")[:, None], name, role=role)
p.tracks[0].pan, p.tracks[1].mute = -0.7, True
p.sections = [window.Section("A", bpm=100, time_sig="4/4"), window.Section("B", start=2.4, downbeat=2.4, bpm=120, time_sig="3/4")]
w._show_project(); w._save_now()
again = []
window.Window.reopen = staticmethod(lambda old: again.append(old))
for name in ("light", "retro", "retro-light", "system", "dark"):
    theme.use(name); theme.dress(app)
    v = window.Window(); v.show(); v.open_jam(p.path); wait(30)
    assert bool(v.findChildren(Knob)) == bool(theme.DESK) == bool(v.vu), name
    assert v.minimumSizeHint().width() <= NARROW, (name, v.minimumSizeHint().width())
    if theme.DESK:
        k = v.findChildren(Knob)[0]; before = v.project.tracks[0].gain_db; k.setValue(k.value() - 100); wait(20); assert v.project.tracks[0].gain_db != before
    v.close()
print("themes OK")
w.open_jam(p.path); p = w.project
assert [a.text() for a in w.role.menu.actions()][-2:] == ["Drums", "Other"], [a.text() for a in w.role.menu.actions()]

# ---- projects for studio programs ----
d = tools.ExportDialog(w, [], "", ["reaper"]); ok = d.buttons.button(d.buttons.StandardButton.Ok)
assert d.projects() == ["reaper"] and ok.isEnabled(); d.daw["reaper"].setChecked(False); assert not ok.isEnabled(); d.close()
told = []; window.QMessageBox.exec = lambda self: told.append(self.text())
w.write_export([], "", ["reaper", "ardour"]); until(lambda: not w.busy, "export"); wait(50)
out = max((p.path / "export").iterdir()); assert told and "REAPER" in told[-1] and "the mix" not in told[-1], told
rpp = next(out.rglob("*.rpp")); text = rpp.read_text(); assert text.count("<TRACK") == 3 and text.count("<ITEM") == 3 and "PT 2.4" in text, text[:300]
for line in text.splitlines():
    if line.strip().startswith("FILE "):
        assert (rpp.parent / line.split('"')[1]).exists(), line
s = ET.parse(next(out.rglob("*.ardour"))).getroot(); assert len(s.find("Routes")) >= 4 and not list(out.glob("mix.*"))
assert cli.main(["-p", str(p.path), "export", str(tmp / "cli out"), "--mix-only", "--reaper"]) == 0 and next((tmp / "cli out").rglob("*.rpp")); print("projects OK")

# ---- help and about ----
for code in ("en", "sr-Cyrl", "sr-Latn"):
    i18n.set_language(code)
    pages = help.topics(); assert len(pages) == 12 and len({a for a, _ in pages}) == 12 and all(parts for _, parts in pages)
    h = help.HelpDialog(w)
    for i in range(12):
        h.list.setCurrentRow(i); assert h.pages[i][0] in h.text.toPlainText() and "&gt;" not in h.text.toPlainText()
    h.close(); wait(10)
i18n.set_language("en")
w.help(); one = w.help_window; w.help(); assert w.help_window is one; one.close(); wait(30); assert w.help_window is None; w.help(); w.help_window.close()
shown = []; help.QDialog.exec = lambda self: shown.append(self.findChild(help.QPlainTextEdit).toPlainText()) if self.findChild(help.QPlainTextEdit) else None
a = help.AboutDialog(w); a._licence(); a._libraries(); assert "Version 3, 29 June 2007" in shown[0] and "PySide6" in shown[1]
del help.QDialog.exec; print("help and about OK")

# ---- first run: a small package made of small files, served from this computer ----
src = tmp / "unpacked"; (src / "python").mkdir(parents=True)
for n in ("sketchpad", "lang", "icons"):
    shutil.copytree(place.APP / n, src / n, ignore=shutil.ignore_patterns("__pycache__"))
(src / "start.sh").write_text("#!/bin/sh\n"); (src / "start.sh").chmod(0o755); (src / "mine.txt").write_text("x")
web = tmp / "web"; web.mkdir()
with zipfile.ZipFile(web / "big.whl", "w") as z:
    z.writestr("big/__init__.py", b"x = 1\n" * 200000); z.writestr("big/tests/no.py", "")
raw = (web / "big.whl").read_bytes()
class Quiet(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a): super().__init__(*a, directory=str(web))
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet); threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1"
def packages(sha): (src / "packages.json").write_text(json.dumps([{"name": "big", "version": "1", "url": f"http://127.0.0.1:{srv.server_port}/big.whl", "sha256": sha, "size": len(raw)}]))
os.environ["XDG_DATA_HOME"], os.environ["XDG_CONFIG_HOME"] = str(tmp / "data home"), str(tmp / "conf")
os.environ["LOCALAPPDATA"], os.environ["APPDATA"] = str(tmp / "data home"), str(tmp / "conf")
WIN = sys.platform == "win32"
if WIN:
    (src / place.LAUNCHER).write_text("x"); place.UNINSTALL_KEY += "Test"
place.APP, place.BUNDLED = src, True
for fn in (place.settings, place.mode, place.missing, place.size_of, place.uninstall, place.remove_shortcuts, place.mcp_command):
    fn.__defaults__ = tuple(src if isinstance(x, Path) else x for x in fn.__defaults__)
first = tmp / ("data home/Programs/Guitar SketchPad/settings" if WIN else "conf/sketchpad")
first.mkdir(parents=True); (first / "config.json").write_text(json.dumps({"device": "Old card", "language": "sr-Latn"}))
if WIN:                                                     # an installed copy is where its settings are
    (first.parent / "sketchpad").mkdir(); (first.parent / "sketchpad/place.py").write_text("")
warned = []; first_run.QMessageBox.warning = lambda *a: warned.append(a[2])
packages("0" * 64); assert place.needs_first_run()
f = first_run.FirstRun(dict(config.DEFAULTS)); f.show(); assert f.language.currentData() == "sr-Latn" and "Dobro" in f.intro.text()
f.language.setCurrentIndex(0); assert "Welcome" in f.intro.text()
target = place.default_target(); assert f.target == target and tmp in target.parents
f.ok.click(); until(lambda: not f.working, "bad sum"); assert warned and "damaged" in warned[0] and f.isVisible() and place.missing(target) and not (target / "libs/big").exists()
packages(hashlib.sha256(raw).hexdigest())
f.ok.click(); until(lambda: not f.working, "install"); assert f.result() == 1 and f.elsewhere == target and len(warned) == 1
assert (target / "libs/big/__init__.py").exists() and not (target / "libs/big/tests").exists() and not place.missing(target) and place.mode(target) == "installed"
got = json.loads((target / "settings/config.json").read_text()); assert got["device"] == "Old card" and got["language"] == "en", got
entry = place._windows_menu() if WIN else place.desktop_file(); assert entry.exists() and not (target / "mine.txt").exists()
assert WIN or f'"{target}/start.sh"' in entry.read_text() and "uninstall" in entry.read_text()
assert (WIN or (target / "start.sh").stat().st_mode & stat.S_IXUSR) and (src / "mine.txt").exists()
# a newer version over it keeps settings and foreign files
(target / "my riff.txt").write_text("keep"); (target / "settings/config.json").write_text('{"device": "New card", "language": "en"}')
f = first_run.FirstRun(dict(config.DEFAULTS)); assert "replaced" in f.need.text(); f.ok.click(); until(lambda: not f.working, "again")
assert json.loads((target / "settings/config.json").read_text())["device"] == "New card" and (target / "my riff.txt").exists()
other = tmp / "Music things"; other.mkdir(); (other / "a.wav").write_text("a"); assert place.target_in(other) == other / (place.NAME if WIN else place.ID)
try: place.copy_to(other); assert 0
except OSError: pass
assert (other / "a.wav").exists()
place.uninstall(target)
if WIN:                                                     # done by a small script a few seconds later
    until(lambda: len(list(target.iterdir())) == 1, "uninstall")
assert sorted(x.name for x in target.iterdir()) == ["my riff.txt"] and not entry.exists()
# portable: everything stays here
f = first_run.FirstRun(dict(config.DEFAULTS)); f.portable.setChecked(True); f.menu.setChecked(False); f.ok.click(); until(lambda: not f.working, "portable")
assert f.elsewhere is None and place.mode() == "portable" and not place.needs_first_run() and not entry.exists() and (src / "libs/big").exists()
srv.shutdown(); print("first run OK")
assert "guitar-sketchpad" in link.config_text() and json.loads(link.config_text())["mcpServers"]["guitar-sketchpad"]["args"]
w.close(); shutil.rmtree(tmp, ignore_errors=True); print("\nALL OK"); sys.stdout.flush(); os._exit(0)
