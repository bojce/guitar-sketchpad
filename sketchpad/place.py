# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Where the program lives: installing it for one user, shortcuts, the libraries of the small package,
removing it again. No administrator rights anywhere.

Folder of a finished package (packaging/build.py makes it):
    python/     its own Python          libs/       the libraries
    sketchpad/  the program             voice/      the voice model (full package only)
    settings/   made on the first run; everything the program remembers
A copy of the source code has no python/ folder. There start.sh does the same work in its own way.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__, fetch

APP = Path(__file__).resolve().parents[1]
BUNDLED = (APP / "python").is_dir() and sys.platform != "darwin"        # on macOS the .app is simply dragged
WINDOWS = sys.platform == "win32"
NAME = "Guitar SketchPad"
ID = "guitar-sketchpad"
LAUNCHER = f"{NAME}.exe" if WINDOWS else "start.sh"
# everything a package or the program itself puts into the folder; only this is ever deleted
OURS = ("python", "libs", "sketchpad", "lang", "icons", "licenses", "voice", "settings", "tests", "packaging", "docs", "run.py", "start.sh",
        "LICENSE", "README.md", "THIRD-PARTY.md", "CHANGELOG.md", "requirements.txt", "packages.json", f"{NAME}.exe",
        f"{NAME} Terminal.bat")
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\GuitarSketchPad"


# ---- state ---------------------------------------------------------------------
def settings(app: Path = APP) -> Path:
    return app / "settings"


def mode(app: Path = APP) -> str | None:
    """'installed', 'portable' or None before the first run."""
    try:
        return json.loads((settings(app) / "place.json").read_text(encoding="utf-8"))["mode"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def missing(app: Path = APP) -> list[dict]:
    """Libraries that still have to be downloaded: [{'name', 'version', 'url', 'sha256', 'size'}]."""
    try:
        every = json.loads((app / "packages.json").read_text(encoding="utf-8"))
    except OSError:
        return []
    return [p for p in every if not _mark(app, p).exists()]


def _mark(app: Path, p: dict) -> Path:
    return app / "libs" / ".ready" / f"{p['name']}-{p['version']}"


def needs_first_run() -> bool:
    return BUNDLED and (mode() is None or bool(missing()))


def default_target() -> Path:
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs" / NAME
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / ID


def is_ours(folder: Path) -> bool:
    return (folder / "sketchpad" / "place.py").exists() or (folder / "sketchpad" / "gui" / "window.py").exists()


def target_in(folder: Path) -> Path:
    """A folder with other things in it gets a folder for the program; nothing there is touched."""
    try:
        empty = not folder.exists() or not any(folder.iterdir())
    except OSError:
        return folder
    return folder if empty or is_ours(folder) else folder / (NAME if WINDOWS else ID)


# ---- installing ------------------------------------------------------------------
def size_of(app: Path = APP) -> int:
    return sum(f.lstat().st_size for f in _files(app))


def _files(app: Path) -> list[Path]:
    out = []
    for name in OURS:
        top = app / name
        if name == "settings" or not top.exists():
            continue
        if top.is_file():
            out.append(top)
            continue
        for d, dirs, files in os.walk(top):
            dirs[:] = [x for x in dirs if x != "__pycache__"]
            out += [Path(d) / f for f in files] + [Path(d) / x for x in dirs if (Path(d) / x).is_symlink()]
    return out


def copy_to(target: Path, progress=lambda a, b: None, stop=lambda: False) -> None:
    """A copy of the program in target. An older version there is replaced, its settings stay.
    Until the copy is complete the older version is not touched."""
    target = target.absolute()
    if target == APP or APP in target.parents or target in APP.parents:
        raise OSError(f"{target}: this folder cannot be used, the program is being started from it")
    if target.exists() and any(target.iterdir()) and not is_ours(target):
        raise OSError(f"{target}: there is something else in this folder")
    new, old = (target.with_name(f"{target.name}.{x}") for x in ("new", "old"))
    shutil.rmtree(new, ignore_errors=True)
    files, done = _files(APP), 0
    every = sum(f.lstat().st_size for f in files) or 1
    try:
        for f in files:
            if stop():
                raise fetch.Stopped()
            to = new / f.relative_to(APP)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, to, follow_symlinks=False)
            done += f.lstat().st_size
            progress(done, every)
        if target.exists():
            shutil.rmtree(old, ignore_errors=True)
            if settings(target).is_dir():
                shutil.copytree(settings(target), settings(new), dirs_exist_ok=True)
            target.rename(old)                              # refused by Windows while that version is open
            for other in old.iterdir():                     # something the player put there
                if other.name not in OURS:
                    shutil.move(str(other), str(new / other.name))
        new.rename(target)
        shutil.rmtree(old, ignore_errors=True)
    except BaseException:
        if old.exists() and not target.exists():
            old.rename(target)
        shutil.rmtree(new, ignore_errors=True)
        raise


def download(app: Path, progress=lambda name, a, b: None, stop=lambda: False) -> None:
    """The missing libraries, checked against the sums that came with the package. progress(name, bytes, all bytes)
    counts everything together. After a break it goes on with the next library."""
    todo = missing(app)
    every, before = sum(p["size"] for p in todo), 0
    libs = app / "libs"
    (libs / ".ready").mkdir(parents=True, exist_ok=True)
    whl = libs / "download.whl"
    try:
        for p in todo:
            fetch.get(p["url"], whl, lambda a, b, n=p["name"], z=before: progress(n, z + a, every), stop, p["sha256"])
            fetch.unpack_wheel(whl, libs)
            _mark(app, p).touch()
            before += p["size"]
    finally:
        whl.unlink(missing_ok=True)


def remember(app: Path, how: str) -> None:
    settings(app).mkdir(parents=True, exist_ok=True)
    (settings(app) / "place.json").write_text(json.dumps({"mode": how, "version": __version__}), encoding="utf-8")


def old_settings() -> Path | None:
    """config.json of the version used before: the folder the menu shortcut points to, or the old place."""
    folders = [settings(default_target())]
    try:
        for line in desktop_file().read_text(encoding="utf-8").splitlines():
            if line.startswith("Exec=") and "/start.sh" in line:
                folders.insert(0, Path(line.split('"')[1]).parent / "settings")
    except (OSError, IndexError):
        pass
    if not WINDOWS:
        folders.append(Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "sketchpad")
    return next((d / "config.json" for d in folders if (d / "config.json").exists() and d != settings()), None)


# ---- shortcuts ---------------------------------------------------------------------
def desktop_file() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications" / f"{ID}.desktop"


def _desktop_entry(app: Path, installed: bool) -> str:
    start = str(app / "start.sh").replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    text = f"""[Desktop Entry]
Type=Application
Name={NAME}
GenericName=Idea recorder
Comment=Record a guitar idea, get drums that follow it
Exec=env SKETCHPAD_FROM_MENU=1 "{start}"
Path={Path.home()}
Icon={app}/icons/hicolor/256x256/apps/guitar-sketchpad.png
Terminal=false
StartupWMClass={ID}
Categories=AudioVideo;Audio;Recorder;
Keywords=guitar;record;drums;sketch;
StartupNotify=true
"""
    if installed:                                # right click on the icon in GNOME, KDE and others
        text += f"""Actions=uninstall;

[Desktop Action uninstall]
Name=Remove {NAME}
Name[sr]=Уклони {NAME}
Name[sr@latin]=Ukloni {NAME}
Exec="{start}" --uninstall
"""
    return text


def _desktop_folder() -> Path:
    from PySide6.QtCore import QStandardPaths
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation) or Path.home() / "Desktop")


def _windows_menu() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{NAME}.lnk"


def _windows_link(app: Path, to: Path) -> None:
    from PySide6.QtCore import QFile
    to.parent.mkdir(parents=True, exist_ok=True)
    to.unlink(missing_ok=True)
    if not QFile.link(str(app / LAUNCHER), str(to)):
        raise OSError(f"{to}: the shortcut could not be made")


def make_shortcuts(app: Path, menu: bool, desktop: bool, installed: bool) -> None:
    if WINDOWS:
        if menu:
            _windows_link(app, _windows_menu())
        if desktop:
            _windows_link(app, _desktop_folder() / f"{NAME}.lnk")
        if installed:
            _register(app)
        return
    for wanted, f in ((menu, desktop_file()), (desktop, _desktop_folder() / f"{ID}.desktop")):
        if not wanted:
            continue
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(_desktop_entry(app, installed), encoding="utf-8")
        f.chmod(0o755)
        if f != desktop_file() and shutil.which("gio"):       # GNOME asks for this before it starts it
            subprocess.run(["gio", "set", str(f), "metadata::trusted", "true"], capture_output=True)
    if menu and shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(desktop_file().parent)], capture_output=True)


def _register(app: Path) -> None:
    """The entry in Settings > Apps, for this user only."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        for name, value in (("DisplayName", NAME), ("DisplayVersion", __version__), ("Publisher", "Bojan Bogdanović"),
                            ("InstallLocation", str(app)), ("DisplayIcon", str(app / LAUNCHER)),
                            ("UninstallString", f'"{app / LAUNCHER}" --uninstall')):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        for name, value in (("NoModify", 1), ("NoRepair", 1), ("EstimatedSize", size_of(app) // 1024)):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)


# ---- removing ------------------------------------------------------------------------
def remove_shortcuts(app: Path = APP) -> None:
    """Only the ones that start this copy."""
    if WINDOWS:
        from PySide6.QtCore import QFile
        for f in (_windows_menu(), _desktop_folder() / f"{NAME}.lnk"):
            if f.exists() and Path(QFile.symLinkTarget(str(f))) == app / LAUNCHER:
                f.unlink()
        return
    for f in (desktop_file(), _desktop_folder() / f"{ID}.desktop"):
        if f.exists() and str(app / "start.sh") in f.read_text(encoding="utf-8"):
            f.unlink()


def uninstall(app: Path = APP) -> None:
    """Shortcuts and the program with its settings. Jams, and anything else in the folder, stay."""
    remove_shortcuts(app)
    if WINDOWS:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
                ours = Path(winreg.QueryValueEx(k, "InstallLocation")[0]) == app
            if ours:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        except OSError:
            pass
        # Python cannot delete itself while it runs: a small script does it a moment later
        lines = ["@echo off", "chcp 65001 >nul", "ping -n 4 127.0.0.1 >nul"]
        lines += [f'rmdir /s /q "{_bat(app / n)}"' if (app / n).is_dir() else f'del /q "{_bat(app / n)}"' for n in OURS if (app / n).exists()]
        lines += [f'rmdir "{_bat(app)}"', '(goto) 2>nul & del "%~f0"']     # rmdir: only when empty
        fd, bat = tempfile.mkstemp(suffix=".bat")
        with open(fd, "w", encoding="utf-8", newline="\r\n") as f:
            f.write("\n".join(lines) + "\n")
        # no window; and its output not into last-run.log, or settings would be in use and stay behind
        subprocess.Popen(["cmd", "/c", bat], creationflags=0x08000000, cwd=tempfile.gettempdir(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    for n in OURS:
        p = app / n
        shutil.rmtree(p, ignore_errors=True) if p.is_dir() and not p.is_symlink() else p.unlink(missing_ok=True)
    try:
        app.rmdir()                                    # only when nothing else is in it
    except OSError:
        pass


def _bat(p: Path) -> str:
    return str(p).replace("%", "%%")


# ---- starting --------------------------------------------------------------------------
def start(app: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k not in ("SKETCHPAD_CONFIG_DIR", "PYTHONPATH")}
    kw = {"creationflags": 0x00000008} if WINDOWS else {"start_new_session": True}
    subprocess.Popen([str(app / LAUNCHER)], env=env, cwd=str(Path.home()), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)


def mcp_command(app: Path = APP) -> tuple[str, list[str]]:
    """What an AI app has to start."""
    if (app / "python").is_dir() and sys.platform in ("win32", "darwin"):
        exe = app / "python" / ("python.exe" if WINDOWS else "bin/python3")
        return str(exe), ["-I", str(app / "run.py"), "mcp"]
    return str(app / "start.sh"), ["mcp"]
