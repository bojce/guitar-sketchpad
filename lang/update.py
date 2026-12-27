#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Keep the translation files in step with the program:  python3 lang/update.py

- en.conf          every text of the program; copy it to start a new language
- other files      new texts are added at the end as comments ("# TODO"), unused ones are listed
- sr-Latn.conf     made from sr-Cyrl.conf; edit only the Cyrillic file
"""
from __future__ import annotations

import ast
import string
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from sketchpad.i18n import read_conf  # noqa: E402

FILES = ["gui/app.py", "gui/window.py", "gui/widgets.py", "gui/retro.py", "gui/dialogs.py", "gui/engine.py",
         "gui/tools.py", "gui/voice_control.py", "gui/link.py", "gui/first_run.py", "gui/help.py", "analysis.py", "compare.py", "tone.py", "harmony.py", "tab.py",
         "facts.py", "bundle.py", "daw.py", "project.py", "cli.py"]
BUTTONS = ["OK", "Cancel", "Yes", "No", "Close", "Show Details...", "Hide Details..."]
CYR = dict(zip("абвгдђежзијклљмнњопрстћуфхцчџш",
               ["a", "b", "v", "g", "d", "đ", "e", "ž", "z", "i", "j", "k", "l", "lj", "m", "n", "nj", "o", "p",
                "r", "s", "t", "ć", "u", "f", "h", "c", "č", "dž", "š"]))


def texts() -> dict[str, list[str]]:
    """{file: [text, ...]} in the order of the code: the first argument of every tr("...")."""
    out, seen = {"buttons of the standard dialogs": list(BUTTONS)}, set(BUTTONS)
    for name in FILES:
        found = []
        for n in ast.walk(ast.parse((HERE.parent / "sketchpad" / name).read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr" and isinstance(n.args[0], ast.Constant):
                found.append((n.lineno, n.col_offset, n.args[0].value.strip(" ")))
        out[name] = []
        for _, _, t in sorted(found):
            if t not in seen:
                seen.add(t)
                out[name].append(t)
    return out


def places(s: str) -> list[str]:
    return sorted(f"{a}:{b}" for _, a, b, _ in string.Formatter().parse(s) if a is not None)


def esc(s: str) -> str:
    return s.replace("\n", "\\n")


def latin(s: str) -> str:
    out = []
    for i, c in enumerate(s):
        low = CYR.get(c.lower())
        if low is None:
            out.append(c)
        elif c.islower():
            out.append(low)
        else:                              # Љубав -> Ljubav, but ЉУБАВ -> LJUBAV
            near = s[i + 1:i + 2] or s[i - 1:i] if i else s[i + 1:i + 2]
            out.append(low.upper() if near.isupper() else low.capitalize())
    return "".join(out)


def main() -> int:
    groups = texts()
    every = [t for g in groups.values() for t in g]
    bad = [t for t in every if " = " in t or t.startswith("#")]
    assert not bad, f"these texts cannot be stored: {bad}"
    head = ("# Guitar SketchPad, all texts of the program.\n"
            "# To translate: copy this file to <code>.conf (for example de.conf), translate the right side of\n"
            "# every line and write the name of your language after \"English = \". Keep {name} places and \\n.\n"
            "# A line that is missing or empty is shown in English. Made by lang/update.py.\n\n"
            "English = English\n")
    for g, ts in groups.items():
        head += f"\n# ---- {g}\n" + "".join(f"{esc(t)} = {esc(t)}\n" for t in ts)
    (HERE / "en.conf").write_text(head, encoding="utf-8", newline="\n")
    problems = 0
    for f in sorted(HERE.glob("*.conf")):
        if f.stem in ("en", "sr-Latn"):
            continue
        have = read_conf(f)
        missing = [t for t in every if t not in have]
        unused = [t for t in have if t not in every and t != "English"]
        wrong = [t for t in every if t in have and places(t) != places(have[t])]
        body = f.read_text(encoding="utf-8")
        todo = [t for t in missing if f"# TODO {esc(t)} = " not in body]
        if todo:
            f.write_text(body.rstrip("\n") + "\n" + "".join(f"# TODO {esc(t)} = \n" for t in todo), encoding="utf-8", newline="\n")
        for title, items in (("missing", missing), ("no longer used", unused), ("different {places}", wrong)):
            for t in items:
                print(f"{f.name}: {title}: {esc(t)}")
        problems += len(missing) + len(wrong)
    src = HERE / "sr-Cyrl.conf"
    if src.exists():
        lines = []
        for line in src.read_text(encoding="utf-8").splitlines():
            if line.startswith("English = "):
                line = "English = Srpski (latinica)"
            elif " = " in line and not line.startswith("#"):
                a, b = line.split(" = ", 1)
                line = f"{a} = {latin(b)}"
            elif line.startswith("#") and not line.startswith(("# ----", "# TODO")):
                continue
            lines.append(line)
        (HERE / "sr-Latn.conf").write_text("# Made from sr-Cyrl.conf by lang/update.py. Edit the Cyrillic file.\n"
                                           + "\n".join(lines).strip("\n") + "\n", encoding="utf-8", newline="\n")
    print(f"{len(every)} texts, {problems} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
