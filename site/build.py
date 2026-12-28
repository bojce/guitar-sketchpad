#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""The website, https://bojce.github.io/guitar-sketchpad/

    python site/build.py            writes build/site; open index.html there to look at it
    python site/build.py --local    the same, with links that work when the files are opened from a folder

Texts are in texts.json (English and Serbian Cyrillic; the Latin page is made from the Cyrillic one, as in the program).
The story comes from docs/STORY*.md and the waveforms from packaging/manual/jam.json, the outline of a real jam.
Only Python's own library is used. .github/workflows/site.yml puts the result on GitHub Pages."""
import html
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "build" / "site"
HOME = "https://bojce.github.io/guitar-sketchpad/"
REPO = "https://github.com/bojce/guitar-sketchpad"
VERSION = "1.0.0"                    # the published release the buttons lead to
FILES = {"win": f"Guitar_SketchPad_v{VERSION}_Win64.exe", "full": f"Guitar_SketchPad_v{VERSION}_Linux_x64_Full.tar.xz",
         "small": f"Guitar_SketchPad_v{VERSION}_Linux_x64_Small.tar.xz", "cli": f"Guitar_SketchPad_v{VERSION}_Linux_CLI.tar.xz",
         "mac": f"Guitar_SketchPad_v{VERSION}-experimental_macOS_arm64.dmg"}
PAGES = {"en": ("", "en", "English"), "sr-Cyrl": ("sr/", "sr-Cyrl", "Српски"), "sr-Latn": ("sr-latn/", "sr-Latn", "Srpski")}

sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("update", ROOT / "lang" / "update.py")
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)


def latin(x):
    if isinstance(x, dict):
        return {k: latin(v) for k, v in x.items()}
    return [latin(v) for v in x] if isinstance(x, list) else update.latin(x)


def inline(s: str) -> str:
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(s, quote=False))
    return re.sub(r"\[(.+?)\]\((.+?)\)", r'<a href="\2">\1</a>', s)


def markdown(text: str) -> str:
    """As much of Markdown as the story uses."""
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        if block == "---":
            out.append("<hr>")
        elif m := re.match(r"(#+) (.+)", block):
            out.append(f"<h{len(m[1])}>{inline(m[2])}</h{len(m[1])}>")
        elif block.startswith("- "):
            out.append("<ul>" + "".join(f"<li>{inline(' '.join(x.split()))}</li>" for x in re.split(r"\n- ", block[2:])) + "</ul>")
        else:
            out.append(f"<p>{inline(' '.join(block.split()))}</p>")
    return "\n".join(out)


def wave(points: list[int], n: int = 300) -> str:
    """The outline of a recording as an SVG path, 0 to 1000 wide and 100 high."""
    step = len(points) / n
    top = [max(points[int(i * step): max(int((i + 1) * step), int(i * step) + 1)]) for i in range(n)]
    k = 46 / max(top)
    up = [f"{i * 1000 / (n - 1):.1f},{50 - v * k:.1f}" for i, v in enumerate(top)]
    down = [f"{i * 1000 / (n - 1):.1f},{50 + v * k:.1f}" for i, v in reversed(list(enumerate(top)))]
    return "M" + "L".join(up + down) + "Z"


def main() -> None:
    texts = json.loads((HERE / "texts.json").read_text(encoding="utf-8"))
    texts["sr-Latn"] = latin(texts["sr-Cyrl"])
    story = {"en": (ROOT / "docs/STORY.md").read_text(encoding="utf-8"), "sr-Cyrl": (ROOT / "docs/STORY.sr.md").read_text(encoding="utf-8")}
    story["sr-Latn"] = latin(story["sr-Cyrl"])
    tracks = json.loads((ROOT / "packaging/manual/jam.json").read_text(encoding="utf-8"))["tracks"]
    shape = {name: wave(tracks[i]["outline"]) for name, i in (("guitar1", 0), ("guitar2", 1), ("bass", 2), ("drums", 3))}

    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(HERE / "assets", OUT / "assets")
    shutil.copy2(HERE / "style.css", OUT / "assets")
    for size, name in ((32, "icon-32.png"), (180, "icon-180.png"), (512, "icon-512.png")):
        src = ROOT / f"icons/hicolor/{'192x192' if size == 180 else f'{size}x{size}'}/apps/guitar-sketchpad.png"
        shutil.copy2(src, OUT / "assets" / name)
    for x in ("en", "sr"):
        shutil.copy2(ROOT / f"docs/Guitar-SketchPad-manual-{x}.pdf", OUT)
    (OUT / ".nojekyll").touch()

    frame, index = ((HERE / f).read_text(encoding="utf-8") for f in ("frame.html", "index.html"))
    for lang, (folder, code, _) in PAGES.items():
        t = texts[lang]
        for page in ("", "story/"):
            up = "../" * (folder + page).count("/")
            values = {"root": up or "./", "home": up + folder or "./", "repo": REPO, "lang": code, "manual": f"{up}Guitar-SketchPad-manual-{'en' if lang == 'en' else 'sr'}.pdf",
                      "url": HOME + folder + page, "og": HOME + "assets/og.png", "version": VERSION, "window": f"window-{lang}"}
            values |= {f"file_{k}": f"{REPO}/releases/download/v{VERSION}/{v}" for k, v in FILES.items()} | {f"wave_{k}": v for k, v in shape.items()}
            values["languages"] = "".join(
                f'<a href="{up}{f}{page}" lang="{c}" hreflang="{c}"{" aria-current=true" if x == lang else ""}>{n}</a>' for x, (f, c, n) in PAGES.items())
            values["alternates"] = "\n".join(f'<link rel="alternate" hreflang="{c}" href="{HOME}{f}{page}">' for f, c, _ in PAGES.values())
            if page:
                md = re.sub(r"\n\[[^\]]+\]\(STORY[^)]*\)\n", "\n", story[lang])          # the link to the other language is in the header
                body = f'<main class="story band">{markdown(md)}</main>'
                title = re.search(r"# (.+)", md)[1]
            else:
                body, title = index, t["title"]
            whole = frame.replace("{{body}}", body).replace("{{page_title}}", title)
            for _ in range(2):                                         # texts may hold values too
                whole = re.sub(r"\{\{(\w+)\}\}", lambda m: str(values.get(m[1], t.get(m[1], m[0]))), whole)
            if left := re.findall(r"\{\{\w+\}\}", whole):
                raise SystemExit(f"{lang} {page}: no text for {sorted(set(left))}")
            if "--local" in sys.argv:
                whole = re.sub(r'<a ([^>]*)href="([./a-z-]*/)"', r'<a \1href="\2index.html"', whole)
            to = OUT / folder / page / "index.html"
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_text(whole, encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
