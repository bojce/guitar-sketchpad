# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Builds the PDF manuals from the program's own Help text (sketchpad/gui/help.py and lang/*.conf).

    python packaging/manual/make_pdf.py            after any change of the Help text; writes docs/Guitar-SketchPad-manual-LANGUAGE.pdf
    python packaging/manual/make_pdf.py --keep     the same with the window pictures of the last run, when only the text has changed

Needs PySide6 (the pictures are made without a screen), Pillow, Chrome or Chromium, pdftotext and the font Inter."""
import base64
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PICTURES = ROOT / "build/manual"
sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402
from sketchpad import VERSION_NAME  # noqa: E402
from sketchpad.gui.help import page, topics  # noqa: E402
from sketchpad.i18n import set_language, tr  # noqa: E402

LOGO = ROOT / "icons/hicolor/scalable/apps/guitar-sketchpad.svg"
LOOKS = ("retro", "retro-light", "dark", "light")
W, H, SPACE = 1720, 1010, 130

# texts that only the manual has; everything else comes from the program
WORDS = {
    "en": {"manual": "Manual", "where": "What is where", "page": "p.", "version": "Version",
           "marks": ["Press Record, play, then Stop.", "Find the tempo, correct it or tap it. The drums follow.",
                     "Level and pan of every track, and the whole mix below.", "Compare two tracks or check the sound of the whole mix.",
                     "WAV, FLAC, MP3 or a project for REAPER and Ardour."],
           "looks": ["Retro, dark", "Retro, light", "Modern, dark", "Modern, light"],
           "row": "The keys for playing and recording, the last 60 seconds, the instrument and Mono / Stereo",
           "tempo": "The section, its tempo and meter, and the arrows for beat 1",
           "track": "One track: solo, mute and more, level and pan", "export": "What is exported and where"},
    "sr-Cyrl": {"manual": "Упутство", "where": "Где се шта налази", "page": "стр.", "version": "Верзија",
                "marks": ["Притисни Сними, свирај, па Стоп.", "Нађи темпо, поправи га или га откуцај. Бубњеви га прате.",
                          "Ниво и пан сваке траке, а доле цео микс.", "Упореди две траке или провери звук целог микса.",
                          "WAV, FLAC, MP3 или пројекат за REAPER и Ardour."],
                "looks": ["Ретро, тамни", "Ретро, светли", "Модерни, тамни", "Модерни, светли"],
                "row": "Дугмад за пуштање и снимање, последњих 60 секунди, инструмент и Моно / Стерео",
                "tempo": "Секција, њен темпо и такт, и стрелице за први ударац",
                "track": "Једна трака: соло, искључен звук и остало, ниво и пан", "export": "Шта се извози"},
}


def marks(at: dict) -> list:
    """(chapter, marked area, x of the arrow, side the arrow comes from, x of the middle of the label)"""
    def around(*names, pad=5):
        b = [at[n] for n in names]
        return min(x[0] for x in b) - pad, min(x[1] for x in b) - pad, max(x[2] for x in b) + pad, max(x[3] for x in b) + pad
    rec, tempo, com, exp = around("b_play", "b_rec"), around("bpm", "b_beat_r"), around("b_compare", "b_check", pad=4), around("b_export", pad=4)
    head = (at["lane"][0] - 6, at["lane"][1] - 6, at["lane"][0] + 300, at["master"][3] + 6)
    return [("Recording", rec, 225, "top", 180), ("Tempo and drums", tempo, 620, "top", 560), ("Tracks and mix", head, 172, "bottom", 190),
            ("Analysis", com, sum(com[::2]) / 2, "top", 1385), ("Export and sharing", exp, sum(exp[::2]) / 2, "top", 1610)]


def data(raw: bytes, kind: str) -> str:
    return f"data:image/{kind};base64," + base64.b64encode(raw).decode()


def jpeg(path: Path, box=None, width=None) -> str:
    """A picture, or a part of it (in points of the window), small enough for a manual."""
    im = Image.open(path).convert("RGB")
    if box:
        im = im.crop([round(2 * v) for v in box])
    if width and im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.Resampling.LANCZOS)
    f = io.BytesIO()
    im.save(f, "JPEG", quality=86, subsampling=0)
    return data(f.getvalue(), "jpeg")


CSS = """
@page{size:A4;margin:20mm 20mm 20mm;@bottom-center{content:counter(page);font:9pt Inter;color:#8a7a6c}}
@page cover{margin:0;@bottom-center{content:none}}
@page view{margin:16mm 12mm 18mm}
*{box-sizing:border-box}
body{margin:0;font:10.5pt/1.52 Inter,'Noto Sans',sans-serif;color:#241c16;-webkit-print-color-adjust:exact}
.cover{page:cover;width:210mm;height:297mm;background:radial-gradient(circle at 50% 44%,#5a2a12 0,#2b1a10 42%,#17110d 78%);
 color:#f6ead6;text-align:center;padding-top:34mm;position:relative;break-after:page;overflow:hidden}
.cover h1{font:700 40pt/1.1 'Inter Display',Inter;margin:0 0 5mm;letter-spacing:-.01em}
.cover .tag{font-size:13pt;color:#d9c3a5;margin:0}
.cover img{width:118mm;margin:14mm 0 11mm}
.cover .u{font:600 32pt/1.1 'Inter Display',Inter;color:#f7a63a;margin:0}
.cover .foot{position:absolute;left:0;right:0;bottom:17mm;font-size:10.5pt;color:#c4ae92}
.view{page:view;break-after:page}
h2{font:700 21pt/1.2 'Inter Display',Inter;margin:0 0 5mm;break-after:avoid;display:flex;align-items:center;gap:3.5mm}
h2 small{font-size:.6em;font-weight:500;color:#7a6a5c}
h3{font:600 12.5pt/1.3 'Inter Display',Inter;margin:6mm 0 2mm;color:#a63d12;break-after:avoid}
p{margin:0 0 3mm;orphans:3;widows:3}ul{margin:0 0 3mm;padding-left:5.5mm}li{margin-bottom:2mm!important;break-inside:avoid}li::marker{color:#e0561c}
.shot{width:100%;display:block;margin-bottom:6mm}.shot .n{font:700 30px Inter;fill:#fff}.shot .t{font:600 30px Inter;fill:#f6ead6}
.b{display:inline-flex;flex:none;width:1.45em;height:1.45em;border-radius:50%;background:#ff5a1f;color:#fff;font-weight:700;align-items:center;justify-content:center;font-size:.8em}
.legend{display:grid;grid-template-columns:auto auto 1fr auto;gap:2mm 4mm;align-items:baseline;margin-bottom:7mm}
.legend .b{font-size:9.5pt}.legend a,.toc a{color:inherit;text-decoration:none}.legend .p,.toc .p{color:#8a7a6c;font-variant-numeric:tabular-nums}
.toc{columns:2;column-gap:12mm;border-top:.3mm solid #d8cabb;padding-top:4mm}.toc a{display:flex;justify-content:space-between;padding:.9mm 0;break-inside:avoid}
section{margin-bottom:11mm}.whole{break-inside:avoid}
figure{margin:4mm 0 6mm;break-inside:avoid;text-align:center}figure img{max-width:100%;border-radius:2mm;display:inline-block}
figure.one img{border:.2mm solid #cbbba9}figcaption{font-size:9pt;color:#7a6a5c;margin-top:1.5mm}
.four{width:74%;margin:3mm auto 0;break-inside:avoid;display:grid;grid-template-columns:1fr 1fr;gap:3mm 4mm}.four figure{margin:0}
"""



class Manual:
    def __init__(self, lang: str):
        set_language(lang)
        self.lang, self.words, self.chapters = lang, WORDS[lang], topics()
        self.at = json.loads((PICTURES / f"{lang}-retro.json").read_text())
        self.marks = marks(self.at)
        self.shot = PICTURES / f"{lang}-retro.png"
        self.out = ROOT / f"docs/Guitar-SketchPad-manual-{lang[:2]}.pdf"

    def overview(self) -> str:
        s = [f'<svg class="shot" viewBox="0 {-SPACE} {W} {H + 2 * SPACE}">',
             '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto">'
             '<path d="M0 0L10 5L0 10z" fill="#ff5a1f"/></marker></defs>',
             f'<image href="{jpeg(self.shot, width=2600)}" width="{W}" height="{H}"/>']
        for n, (title, (x1, y1, x2, y2), x, side, lx) in enumerate(self.marks, 1):
            up = side == "top"
            ly, end = (-85, y1 - 3) if up else (H + 85, y2 + 3)
            edge = ly + 30 if up else ly - 30
            s.append(f'<rect x="{x1}" y="{y1}" width="{x2 - x1}" height="{y2 - y1}" rx="8" fill="none" stroke="#ff5a1f" stroke-width="4"/>')
            d = f"M{x} {edge}L{x} {end}"
            s.append(f'<path d="{d}" stroke="#fff" stroke-opacity=".55" stroke-width="9" fill="none"/>'
                     f'<path d="{d}" stroke="#ff5a1f" stroke-width="5" fill="none" marker-end="url(#a)"/>')
            text = re.split(" and sharing| и дељење", tr(title))[0]
            w = len(text) * 17 + 98
            s.append(f'<rect x="{lx - w / 2}" y="{ly - 32}" width="{w}" height="64" rx="32" fill="#2a1d14"/>'
                     f'<circle cx="{lx - w / 2 + 32}" cy="{ly}" r="25" fill="#ff5a1f"/>'
                     f'<text x="{lx - w / 2 + 32}" y="{ly + 11}" text-anchor="middle" class="n">{n}</text>'
                     f'<text x="{lx - w / 2 + 68}" y="{ly + 11}" class="t">{text}</text>')
        return "".join(s) + "</svg>"

    def figures(self) -> dict[str, tuple[str, str]]:
        """{chapter: (the text it comes after, the figure)}"""
        t, word = self.at, self.words

        def one(src, caption, width):
            return f'<figure class="one"><img style="width:{width}" src="{src}"><figcaption>{caption}</figcaption></figure>'
        x1, y1, x2, y2 = t["lane"]
        looks = "".join(f'<figure><img src="{jpeg(PICTURES / f"{self.lang}-{look}.png", width=1100)}"><figcaption>{name}</figcaption></figure>'
                        for look, name in zip(LOOKS, word["looks"]))
        return {tr("First steps"): ("", f'<div class="four">{looks}</div>'),
                tr("Recording"): ("<h2>", one(jpeg(self.shot, (t["row"][0], t["row"][1], t["input"][2] + 20, t["row"][3])), word["row"], "100%")),
                tr("Tempo and drums"): ("<h2>", one(jpeg(self.shot, (t["tempo_row"][0], t["tempo_row"][1], t["b_beat_r"][2] + 16, t["tempo_row"][3])), word["tempo"], "100%")),
                tr("Tracks and mix"): ("<h2>", one(jpeg(self.shot, (x1, y1, x1 + 640, y2)), word["track"], "68%")),
                tr("Export and sharing"): ("<h2>", one(jpeg(PICTURES / f"{self.lang}-retro-export.png"), word["export"], "62%"))}

    def html(self, pages: dict) -> str:
        word, num = self.words, {tr(m[0]): i for i, m in enumerate(self.marks, 1)}
        at = {t: i for i, (t, _) in enumerate(self.chapters)}
        legend = "".join(f'<span class="b">{i}</span><b><a href="#c{at[tr(m[0])]}">{tr(m[0])}</a></b><span>{text}</span>'
                         f'<span class="p">{word["page"]} {pages.get(tr(m[0]), "00")}</span>' for i, (m, text) in enumerate(zip(self.marks, word["marks"]), 1))
        toc = "".join(f'<a href="#c{i}"><span>{t.split(" (")[0]}</span><span class="p">{pages.get(t, "00")}</span></a>' for i, (t, _) in enumerate(self.chapters))
        figures, body = self.figures(), []
        for i, (t, parts) in enumerate(self.chapters):
            text = re.sub(r" (\([^<]*\))</h2>", r" <small>\1</small></h2>", page(t, parts), count=1)
            after, figure = figures.get(t, ("", ""))
            text = text.replace("</h2>", "</h2>" + figure, 1) if after else text + figure
            body.append(f'<section id="c{i}"{" class=whole" if t == tr("Keyboard shortcuts") else ""}>' + text.replace("<h2>", "<h2>" + (f'<span class="b">{num[t]}</span>' if t in num else ""), 1) + "</section>")
        return f"""<!doctype html><html lang="{self.lang[:2]}"><meta charset="utf-8"><title>Guitar SketchPad: {word["manual"]}</title><style>{CSS}</style>
<div class="cover"><h1>Guitar SketchPad</h1><p class="tag">{tr("Record a guitar idea, get drums that follow it.")}</p>
<img src="{data(LOGO.read_bytes(), "svg+xml")}"><p class="u">{word["manual"]}</p>
<p class="foot">{word["version"]} {html.escape(VERSION_NAME)}<br>© 2026 {tr("Bojan Bogdanović")}</p></div>
<div class="view"><h2>{word["where"]}</h2>{self.overview()}<div class="legend">{legend}</div><div class="toc">{toc}</div></div>{"".join(body)}</html>"""

    def render(self, pages: dict) -> dict:
        """Prints the manual and returns the page of every chapter."""
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.html"
            f.write_text(self.html(pages), encoding="utf-8")
            subprocess.run([CHROME, "--headless", "--no-sandbox", "--no-pdf-header-footer", "--generate-pdf-document-outline",
                            f"--print-to-pdf={self.out}", f.as_uri()], check=True, capture_output=True)
        text = subprocess.run(["pdftotext", "-layout", str(self.out), "-"], check=True, capture_output=True, text=True, encoding="utf-8").stdout.split("\f")
        found = {}
        for t, _ in self.chapters:
            for n, p in enumerate(text[2:], 3):
                if re.search(rf"^\s*(\d\s+)?{re.sub(r"(\\ )+", r"\\s+", re.escape(t))}\s*$", p, re.M):
                    found[t] = n
                    break
            else:
                sys.exit(f"chapter not found in the PDF: {t}")
        return found

    def make(self) -> None:
        pages = self.render({})
        if self.render(pages) != pages:
            sys.exit("the page numbers moved")
        print(f"{self.out.relative_to(ROOT)}: {self.out.stat().st_size / 1e6:.1f} MB, {pages}")


if __name__ == "__main__":
    CHROME = next((c for c in ("google-chrome", "chromium", "chromium-browser", "chrome") if shutil.which(c)), None) or sys.exit("Chrome or Chromium is needed")
    if "--keep" not in sys.argv:
        env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
        for lang in WORDS:
            for look in LOOKS:
                subprocess.run([sys.executable, str(HERE / "pictures.py"), str(PICTURES), lang, look], check=True, env=env)
    for lang in WORDS:
        Manual(lang).make()
