#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Make a finished package: the program with its own Python, nothing to install beforehand.

    python packaging/build.py linux   small|full [--libs FOLDER]     .tar.xz
    python packaging/build.py linux   cli                            .tar.xz, typed commands only, uses the system's Python
    python packaging/build.py windows full                           .exe that installs
    python packaging/build.py mac-arm full                           .dmg (experimental)

small = the window opens at once and downloads the sound and analysis libraries on the first run
full  = everything inside, the voice model too; needs no internet

The Linux and the Windows packages are both made on Linux; the .dmg needs a Mac (codesign, hdiutil).
The parts are ready-made files from python-build-standalone, PyPI and sherpa-onnx, checked against the
published SHA-256 sums. Only the starters are compiled (Windows: mingw-w64, and NSIS makes the installer).
--libs: the folder made by packaging/linux-libs.sh.
Needs Python 3.11 or newer with pip. Result in dist/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sketchpad import __version__, fetch  # noqa: E402

PYTHON, PYTHON_DATE = "3.13.18", "20261215"
TARGETS = {
    "linux": ("x86_64-unknown-linux-gnu", ["manylinux_2_34_x86_64", "manylinux_2_28_x86_64", "manylinux_2_27_x86_64", "manylinux_2_17_x86_64",
                                           "manylinux2014_x86_64", "manylinux_2_5_x86_64", "manylinux1_x86_64"]),
    "windows": ("x86_64-pc-windows-msvc", ["win_amd64"]),
    "mac-arm": ("aarch64-apple-darwin", ["macosx_14_0_arm64", "macosx_14_0_universal2", "macosx_12_0_arm64", "macosx_11_0_arm64",
                                         "macosx_11_0_universal2", "macosx_10_9_universal2"]),
}
FIRST = {"PySide6_Essentials", "shiboken6"}                   # in every package: the first window needs them
CACHE = ROOT / "build" / "downloads"
FILES = {("linux", "full"): f"Guitar_SketchPad_v{__version__}_Linux_x64_Full.tar.xz",
         ("linux", "small"): f"Guitar_SketchPad_v{__version__}_Linux_x64_Small.tar.xz",
         ("linux", "cli"): f"Guitar_SketchPad_v{__version__}_Linux_CLI.tar.xz",
         ("windows", "full"): f"Guitar_SketchPad_v{__version__}_Win64.exe",
         ("mac-arm", "full"): f"Guitar_SketchPad_v{__version__}-experimental_macOS_arm64.dmg"}
PROGRAM = ["sketchpad", "lang", "icons", "licenses", "LICENSE", "README.md", "THIRD-PARTY.md", "CHANGELOG.md", "docs", "run.py"]

# Qt is large; the program uses windows, SVG pictures and the local connection
QT = "Core|Gui|Widgets|Network|Svg|OpenGL|DBus|XcbQpa|WaylandClient|WaylandEglClientHwIntegration|WlShellIntegration"
QT_KEEP = re.compile(
    rf"^PySide6/(__init__|_config|_git_pyside_version)\.py$|^PySide6/support/|"
    rf"^PySide6/Qt(Core|Gui|Widgets|Network|Svg)\.(abi3\.so|pyd)$|^PySide6/(lib)?pyside6\.|^PySide6/[^/]*(msvcp|vcruntime|concrt)[^/]*\.dll$|"
    rf"^PySide6/Qt6({QT})\.dll$|^PySide6/Qt/lib/libQt6({QT})\.so|^PySide6/Qt/lib/libicu|^PySide6/Qt/lib/Qt({QT})\.framework/|"
    r"^PySide6/(Qt/)?icu[^/]*\.dll$|"
    r"^PySide6/(Qt/)?plugins/(iconengines|platformthemes|wayland-decoration-client|wayland-graphics-integration-client|"
    r"wayland-shell-integration|xcbglintegrations|styles)/|"
    r"^PySide6/(Qt/)?plugins/imageformats/(lib)?q(svg|ico|jpeg|icns)\.|"
    r"^PySide6/(Qt/)?plugins/platforminputcontexts/lib(compose|ibus)|"
    r"^PySide6/(Qt/)?plugins/platforms/(lib)?q(xcb|wayland|windows|cocoa|offscreen)\.|"
    r"^pyside6_essentials-.*\.dist-info/", re.I)
PY_DROP = re.compile(r"/(idlelib|tkinter|turtledemo|ensurepip|test|lib2to3|site-packages|pydoc_data)(/|$)|/(tcl|tk|itcl|tdbc|thread)[\d.]*(/|$)|"
                     r"^python/(include|share|libs|Scripts|tcl)(/|$)|/(_tkinter|tcl\d+t?|tk\d+t?|_test\w*)[\w.-]*\.(so|pyd|dll)$|"
                     r"/lib(tcl|tk)[\w.]*\.(so|dylib)$|/pkgconfig(/|$)|/config-3|/bin/(idle|pip|pydoc|2to3)|/turtle\.py$")


def download(url: str, sha256: str = "") -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / url.rsplit("/", 1)[1]
    if not f.exists() or (sha256 and hashlib.sha256(f.read_bytes()).hexdigest() != sha256):
        print("  downloading", f.name)
        fetch.get(url, f, lambda a, b: None, lambda: False, sha256)
    return f


def python(triple: str, into: Path) -> None:
    base = f"https://github.com/astral-sh/python-build-standalone/releases/download/{PYTHON_DATE}/"
    name = f"cpython-{PYTHON}+{PYTHON_DATE}-{triple}-install_only_stripped.tar.gz"
    with urllib.request.urlopen(base + "SHA256SUMS", timeout=60) as r:
        sums = dict(reversed(line.split()) for line in r.read().decode().splitlines())
    with tarfile.open(download(base + name, sums[name])) as t:
        t.extractall(into, [m for m in t.getmembers() if not PY_DROP.search(m.name)], filter="tar")


def wheels(platforms: list[str], packages: list[str]) -> list[dict]:
    """What pip would install there: name, version, address, sum and size of every file."""
    report = CACHE.parent / "report.json"
    cmd = [sys.executable, "-m", "pip", "install", "--quiet", "--dry-run", "--ignore-installed", "--only-binary=:all:", "--target", str(CACHE / "x"),
           "--python-version", PYTHON, "--implementation", "cp", "--report", str(report)]
    subprocess.run(cmd + [x for p in platforms for x in ("--platform", p)] + packages, check=True)
    out = []
    for i in json.loads(report.read_text(encoding="utf-8"))["install"]:
        info = i["download_info"]
        size = int(urllib.request.urlopen(urllib.request.Request(info["url"], method="HEAD"), timeout=60).headers["Content-Length"])
        out.append({"name": i["metadata"]["name"], "version": i["metadata"]["version"], "url": info["url"],
                    "sha256": info["archive_info"]["hashes"]["sha256"], "size": size})
    return sorted(out, key=lambda p: p["name"].lower())


def is_first(p: dict) -> bool:
    return p["name"].lower().replace("-", "_") in {x.lower() for x in FIRST}


def unpack(p: dict, libs: Path) -> None:
    whl = download(p["url"], p["sha256"])
    if is_first(p) and p["name"].lower().startswith("pyside6"):
        with zipfile.ZipFile(whl) as z:
            for n in z.namelist():
                if QT_KEEP.search(n):
                    z.extract(n, libs)
    else:
        fetch.unpack_wheel(whl, libs)


def windows_starter(app: Path) -> None:
    """Guitar SketchPad.exe: starts python\\pythonw.exe with run.py."""
    work = CACHE.parent / "starter"
    work.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    # .ico with every size from the finished pictures
    sizes = [16, 24, 32, 48, 64, 256]
    pics = [Image.open(ROOT / f"icons/hicolor/{s}x{s}/apps/guitar-sketchpad.png").convert("RGBA") for s in sizes]
    pics[-1].save(work / "app.ico", sizes=[(s, s) for s in sizes], append_images=pics[:-1])
    n = [int(x) for x in re.findall(r"\d+", __version__)][:4]
    values = {"NUMBERS": ",".join(map(str, n + [0] * (4 - len(n)))), "VERSION": __version__}
    rc = (ROOT / "packaging/windows/starter.rc").read_text(encoding="utf-8")
    for k, v in values.items():
        rc = rc.replace(f"@{k}@", v)
    (work / "starter.rc").write_text(rc, encoding="utf-8")
    cc = "x86_64-w64-mingw32-"
    subprocess.run([cc + "windres", "-c", "65001", "starter.rc", "-O", "coff", "-o", "starter.res"], cwd=work, check=True)
    subprocess.run([cc + "gcc", "-O2", "-s", "-municode", "-mwindows", "-static", "-o", str(app / "Guitar SketchPad.exe"),
                    str(ROOT / "packaging/windows/starter.c"), "starter.res"], cwd=work, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("system", choices=TARGETS), ap.add_argument("size", choices=["cli", "small", "full"])
    ap.add_argument("--libs", type=Path, help="Linux: folder with libportaudio.so.2 and others")
    a = ap.parse_args()
    if a.system != "linux" and a.size != "full":
        ap.error("Windows and macOS have only the full package")
    if a.size == "cli":
        return commands_only()
    if a.system == "linux" and not (a.libs and (a.libs / "libportaudio.so.2").exists()):
        ap.error("--libs is needed: run packaging/linux-libs.sh FOLDER first")
    if a.system == "mac-arm" and sys.platform != "darwin":
        ap.error("the .dmg can be made only on a Mac")
    triple, platforms = TARGETS[a.system]
    work = ROOT / "build" / f"{a.system}-{a.size}"
    shutil.rmtree(work, ignore_errors=True)
    app = work / "guitar-sketchpad"
    if a.system == "mac-arm":
        app = work / "Guitar SketchPad.app" / "Contents" / "Resources" / "app"
    libs = app / "libs"
    (libs / ".ready").mkdir(parents=True)
    print("Python", PYTHON)
    python(triple, app)
    lines = [line.split("#")[0].strip() for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()]
    every = wheels(platforms, [x for x in lines if x])
    for p in every:
        if a.size == "full" or is_first(p):
            print(" ", p["name"], p["version"])
            unpack(p, libs)
            (libs / ".ready" / f"{p['name']}-{p['version']}").touch()
    if a.size == "full" and a.system != "mac-arm":
        voice(platforms, app)
    if a.system != "mac-arm":
        (app / "packages.json").write_text(json.dumps(every, indent=1), encoding="utf-8")
    for name in PROGRAM:
        src = ROOT / name
        if src.is_dir():
            shutil.copytree(src, app / name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(src, app / name)
    if a.system == "linux":
        qt = libs / "PySide6" / "Qt" / "lib"
        for f in a.libs.iterdir():
            shutil.copy2(f, app / "licenses" if f.suffix == ".txt" else qt if "xcb" in f.name else libs)
        shutil.copy2(ROOT / "start.sh", app)
    elif a.system == "windows":
        windows_starter(app)
        shutil.copy2(ROOT / "packaging/windows/Guitar SketchPad Terminal.bat", app)
    else:
        mac(work)
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    done = out / FILES[a.system, a.size]
    print("packing", done.name)
    if a.system == "windows":
        installer(app, done)
    elif a.system == "mac-arm":
        image(work, done)
    else:
        with tarfile.open(done, "w:xz") as t:
            t.add(app, app.name, filter=_nobody)
    print(f"{done}  {done.stat().st_size / 1e6:.0f} MB")
    return 0


def installer(app: Path, done: Path) -> None:
    from PIL import Image
    side = Image.new("RGB", (164 * 2, 314 * 2), "#1f1a17")                # the left side of the first and the last page
    pic = Image.open(ROOT / "icons/hicolor/512x512/apps/guitar-sketchpad.png").convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS)
    side.paste(pic, (36, 60), pic)
    side.save(CACHE.parent / "starter/side.bmp")
    n = [int(x) for x in re.findall(r"\d+", __version__)][:4]
    subprocess.run(["makensis", "-V2", f"-DVERSION={__version__}", f"-DNUMBERS={'.'.join(map(str, n + [0] * (4 - len(n))))}", f"-DAPP={app}",
                    f"-DICON={CACHE.parent / 'starter/app.ico'}", f"-DSIDE={CACHE.parent / 'starter/side.bmp'}", f"-DOUT={done}", str(ROOT / "packaging/windows/installer.nsi")], check=True)


def commands_only() -> int:
    """The source code without the window; start.sh installs the libraries beside it."""
    out, top = ROOT / "dist" / FILES["linux", "cli"], ROOT / "build" / "linux-cli" / "guitar-sketchpad-cli"
    shutil.rmtree(top.parent, ignore_errors=True)
    out.parent.mkdir(exist_ok=True)
    for name in ("sketchpad", "icons", "LICENSE", "THIRD-PARTY.md", "CHANGELOG.md", "start.sh"):
        src = ROOT / name
        for f in sorted(src.rglob("*")) if src.is_dir() else [src]:
            r = f.relative_to(ROOT)
            if f.is_file() and "__pycache__" not in r.parts and r.parts[:2] != ("sketchpad", "gui") and r.name not in ("mcp.py", "place.py"):
                (top / r).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, top / r)
    (top / "tests").mkdir()
    for name in ("test_core.py", "test_new.py", "test_edit.py", "test_cli.py", "test_record_mock.py", "make_test_audio.py"):
        shutil.copy2(ROOT / "tests" / name, top / "tests")
    shutil.copy2(ROOT / "docs/CLI.md", top / "README.md")
    text = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines(keepends=True)
    (top / "requirements.txt").write_text("".join(x for x in text if not x.startswith("PySide6")), encoding="utf-8")
    with tarfile.open(out, "w:xz") as t:
        t.add(top, top.name, filter=_nobody)
    print(f"{out}  {out.stat().st_size / 1e6:.1f} MB")
    return 0


def _nobody(m: tarfile.TarInfo) -> tarfile.TarInfo:
    m.uid = m.gid = 0
    m.uname = m.gname = ""
    return m


def voice(platforms: list[str], app: Path) -> None:
    """The same files that Options > Voice commands downloads in the small package."""
    text = (ROOT / "sketchpad/voice.py").read_text(encoding="utf-8")          # not imported: it needs numpy
    model = re.search(r'^MODEL = "(.+?)"', text, re.M)[1]
    url = re.search(r'^MODEL_URL = f"(.+?)"', text, re.M)[1].replace("{MODEL}", model)
    own = app / "voice"
    p = next(p for p in wheels(platforms, ["onnxruntime"]) if p["name"] == "onnxruntime")
    print(" ", p["name"], p["version"])
    fetch.unpack_wheel(download(p["url"], p["sha256"]), own / f"python{PYTHON.rsplit('.', 1)[0]}")
    with tarfile.open(download(url), "r:bz2") as t:
        for name in ("model.int8.onnx", "tokens.txt"):
            with t.extractfile(f"{model}/{name}") as src, open(own / name, "wb") as f:
                shutil.copyfileobj(src, f)


def mac(work: Path) -> None:
    contents = work / "Guitar SketchPad.app" / "Contents"
    (contents / "MacOS").mkdir()
    subprocess.run(["clang", "-O2", "-Wall", "-arch", "arm64", "-mmacosx-version-min=14.0", "-o", str(contents / "MacOS" / "Guitar SketchPad"),
                    str(ROOT / "packaging/mac/starter.c")], check=True)
    text = (ROOT / "packaging/mac/Info.plist").read_text(encoding="utf-8").replace("@VERSION@", __version__)
    (contents / "Info.plist").write_text(text, encoding="utf-8")
    from PIL import Image
    Image.open(ROOT / "icons/hicolor/512x512/apps/guitar-sketchpad.png").save(contents / "Resources" / "app.icns")


def image(work: Path, done: Path) -> None:
    """The .dmg: the app, a link to Applications to drag it to, and a note about the first start."""
    app, disk = work / "Guitar SketchPad.app", work / "disk"
    # no certificate, only the "ad hoc" signature: without any, macOS calls a downloaded app damaged
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)
    subprocess.run(["codesign", "--verify", "--strict", str(app)], check=True)
    disk.mkdir()
    app.rename(disk / app.name)
    (disk / "Applications").symlink_to("/Applications")
    shutil.copy2(ROOT / "packaging/mac/first-start.txt", disk / "READ ME FIRST.txt")
    done.unlink(missing_ok=True)
    subprocess.run(["hdiutil", "create", "-volname", "Guitar SketchPad", "-srcfolder", str(disk), "-fs", "HFS+", "-format", "UDZO", str(done)], check=True)


if __name__ == "__main__":
    sys.exit(main())
