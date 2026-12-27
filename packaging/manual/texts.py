# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""The Serbian guide and manual as Word documents, for proofreading, and the corrections back into lang/sr-Cyrl.conf.

    python packaging/manual/texts.py out FOLDER       writes Kratko-uputstvo.docx and Uputstvo.docx
    python packaging/manual/texts.py in FILE.docx     shows what was changed; with --write also puts it into lang/sr-Cyrl.conf

Every paragraph is one text of the program (in the quick guide a piece of the one long text). Paragraphs are matched in order, so they
may be rewritten freely; when some were added or removed, the program says which ones have to be done by hand.
Afterwards: python lang/update.py, python packaging/manual/make_pdf.py. Needs python-docx."""
import difflib
import html
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]
from docx import Document  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Pt  # noqa: E402
from sketchpad import i18n  # noqa: E402
from sketchpad.gui import help as help_  # noqa: E402

CONF = ROOT / "lang/sr-Cyrl.conf"
FILES = {"guide": "Kratko-uputstvo.docx", "manual": "Uputstvo.docx"}
GUIDE = "<b>1.</b> Options &gt; Audio device"                 # how the text of the quick guide begins
VALUES = {"mb": 104}


def texts(kind: str) -> list[tuple[str, str, str]]:
    """[(style, English text, Serbian text)]; an empty English text: only in the PDF, or a title."""
    i18n.set_language("sr-Cyrl")
    if kind == "guide":
        key = next(k for k in i18n.read_conf(CONF) if k.startswith(GUIDE))
        return [("Title", "Quick guide", i18n.tr("Quick guide"))] + [("Normal", key, p) for p in i18n.tr(key).split("<br><br>")]
    keys, real = {}, i18n.tr

    def tr(text, /, **values):
        out = real(text, **values)
        keys[out] = text
        return out
    help_.tr = tr
    out = [("Title", "", "Guitar SketchPad: упутство")]
    for title, parts in help_.topics():
        out.append(("Heading 1", keys[title], title))
        for p in parts:
            style, text = ("List Bullet", p[2:]) if p.startswith("- ") else ("Heading 2", p[3:]) if p.startswith("## ") else ("Normal", p)
            out.append((style, keys[text], text))
    help_.tr = real
    from make_pdf import WORDS
    word = WORDS["sr-Cyrl"]
    out.append(("Heading 1", "", "Натписи који постоје само у PDF-у"))
    for v in word.values():
        out += [("Normal", "", x) for x in (v if isinstance(v, list) else [v])]
    return out


def write(kind: str, folder: Path) -> Path:
    d = Document()
    for name in ("Normal", "Title", "Heading 1", "Heading 2", "List Bullet"):
        rpr = d.styles[name].element.get_or_add_rPr()
        lang = rpr.makeelement(qn("w:lang"), {qn("w:val"): "sr-Cyrl-RS"})
        rpr.append(lang)
    d.styles["Normal"].font.name, d.styles["Normal"].font.size = "Liberation Sans", Pt(11)
    for style, _, text in texts(kind):
        p, bold, italic = d.add_paragraph(style=style), False, False
        for bit in re.split(r"(</?[bi]>)", text):
            if re.fullmatch(r"</?[bi]>", bit):
                if "b" in bit:
                    bold = "/" not in bit
                else:
                    italic = "/" not in bit
            elif bit:
                r = p.add_run(html.unescape(bit))
                r.bold, r.italic = bold or None, italic or None
    to = folder / FILES[kind]
    d.core_properties.title, d.core_properties.author = to.stem.replace("-", " "), ""
    d.save(to)
    return to


def read(path: Path) -> list[str]:
    out = []
    for p in Document(path).paragraphs:
        text, heading = "", p.style.name.startswith(("Title", "Heading"))
        for r in p.runs:
            s = html.escape(r.text, quote=False)
            for tag, on in (("i", r.italic), ("b", r.bold)):
                if on and not heading and s:
                    s = f"<{tag}>{s}</{tag}>"
            text += s
        text = re.sub(r"</([bi])>(\s*)<\1>", r"\2", text)
        text = re.sub(r"(\s+)</([bi])>", r"</\2>\1", re.sub(r"<([bi])>(\s+)", r"\2<\1>", text)).strip()
        if text:
            out.append(text)
    return out


def changes(kind: str, new: list[str]) -> tuple[list[tuple[str, str, str]], list[str]]:
    """([(English, old, new)], [what has to be done by hand])"""
    old, done, by_hand = texts(kind), [], []
    plain = [t for _, _, t in old]
    for what, a, b, c, d in difflib.SequenceMatcher(None, plain, new, autojunk=False).get_opcodes():
        if what == "equal":
            continue
        if b - a != d - c:
            by_hand.append(f"OLD: {plain[a:b]}\nNEW: {new[c:d]}")
            continue
        done += [(old[i][1], plain[i], new[j]) for i, j in zip(range(a, b), range(c, d))]
    return done, by_hand


def main() -> None:
    if sys.argv[1] == "out":
        folder = Path(sys.argv[2])
        folder.mkdir(parents=True, exist_ok=True)
        for kind in FILES:
            f = write(kind, folder)
            assert changes(kind, read(f)) == ([], []), "a document does not read back the same"
            print(f)
        return
    new = read(Path(sys.argv[2]))
    kind = "manual" if any("PDF" in t for t in new[-20:]) else "guide"
    done, by_hand = changes(kind, new)
    conf = CONF.read_text(encoding="utf-8")
    for key, a, b in done:
        print(f"- {a}\n+ {b}\n")
        if not key:
            by_hand.append(f"only in make_pdf.py (WORDS): {a} -> {b}")
            continue
        line = next(x for x in conf.splitlines() if x.startswith(key + " = "))
        value = line[len(key) + 3:]
        for name, v in VALUES.items():
            if f"{{{name}}}" in value:
                a, b = a.replace(str(v), f"{{{name}}}"), b.replace(str(v), f"{{{name}}}")
        if a not in value:
            by_hand.append(f"{a} -> {b}")
            continue
        conf = conf.replace(line, f"{key} = {value.replace(a, b, 1)}")
    print(f"{len(done)} changed", *("BY HAND " + x for x in by_hand), sep="\n")
    if "--write" in sys.argv:
        CONF.write_text(conf, encoding="utf-8")


if __name__ == "__main__":
    main()
