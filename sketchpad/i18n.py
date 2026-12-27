# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Translations. The texts in the code are English; lang/<code>.conf holds lines

    English text = translated text

The typed commands always stay English; the window calls set_language()."""
from __future__ import annotations

from pathlib import Path

LANG_DIR = Path(__file__).resolve().parents[1] / "lang"
_texts: dict[str, str] = {}
_code = "en"


def read_conf(path) -> dict[str, str]:
    """Lines 'English = translation'; # starts a comment line, \\n is a line break."""
    out = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if line.lstrip().startswith("#") or " = " not in line:
            continue
        a, b = line.split(" = ", 1)
        a, b = (x.strip().replace("\\n", "\n") for x in (a, b))
        if b:
            out[a] = b
    return out


def languages() -> list[tuple[str, str]]:
    """[(code, name in that language)], English first. A new file in lang/ shows up by itself."""
    found = [("en", "English")]
    for f in sorted(LANG_DIR.glob("*.conf")):
        if f.stem != "en":
            try:
                found.append((f.stem, read_conf(f).get("English", f.stem)))
            except (OSError, UnicodeError):
                pass
    return found


def language() -> str:
    """The language in use, for example "sr-Latn"."""
    return _code


def set_language(code: str | None) -> None:
    global _code
    _texts.clear()
    _code = "en"
    f = LANG_DIR / f"{code or 'en'}.conf"
    try:
        if code and f.parent == LANG_DIR and f.exists():
            _texts.update(read_conf(f))
            _code = code
    except (OSError, UnicodeError):
        pass                                   # a damaged file: English


def tr(text: str, /, **values) -> str:
    """The text in the chosen language, with {name} places filled in."""
    # spaces at the ends join sentences; they are not part of the translation
    core = text.strip(" ")
    out = _texts.get(core, core)
    if values:
        try:
            out = out.format(**values)
        except (KeyError, IndexError, ValueError):     # a mistake in the translation
            out = core.format(**values)
    lead, tail = len(text) - len(text.lstrip(" ")), len(text) - len(text.rstrip(" "))
    return " " * lead + out + " " * tail
