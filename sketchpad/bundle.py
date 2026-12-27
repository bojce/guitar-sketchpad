# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Everything a jam gives, in a folder or in one ZIP file to keep or to send to somebody, and the ZIP file back."""
from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from .i18n import tr
from .project import PROJECT_FILE, Project
from . import daw, harmony, midi, mixer

MOST = 20 * 1024 ** 3                    # more than any jam; a damaged or hostile file must not fill the disk


def write_all(project: Project, out: Path, mix=("wav",), stems: str = "wav", projects=(), removed: bool = False) -> list[Path]:
    """The mix in every format of `mix`, every track in the format `stems` ("" = none), the projects ("reaper", "ardour"),
    the drums as MIDI and the notes; with `removed` also the deleted recordings, in removed/. Returns the files."""
    from .cli import notes_text
    out.mkdir(parents=True, exist_ok=True)
    files = mixer.export(project, out, stems=bool(stems), formats=mix, stem_format=stems or "wav") if mix or stems else []
    files += [getattr(daw, name)(project, out) for name in projects]
    if project.sections:
        files.append(midi.write_drum_midi(project, out / "drums.mid"))
    try:
        chords = harmony.details(project, h) if (h := harmony.find(project)).chords else ""
        chords = "\n".join(["", tr("Key and chords")] + [f"- {x}" for x in harmony.comments(h)] + ["", chords])
    except ValueError:                                   # only drums, or silence
        chords = ""
    (out / "notes.txt").write_text(notes_text(project) + chords, encoding="utf-8")
    files.append(out / "notes.txt")
    if removed:
        for f in project.removed_files():
            (out / "removed").mkdir(exist_ok=True)
            files.append(Path(shutil.copy2(f, out / "removed" / f.name)))
    return files


def save_zip(project: Project, target: Path, mix=("wav",), stems: str = "wav", progress=None) -> Path:
    """The jam itself (project.json and the recordings in use), which open_zip brings back, and beside it, in export/,
    what write_all makes. Removed takes, REAPER and Ardour projects, earlier exports and reports stay out."""
    target = Path(target)
    with tempfile.TemporaryDirectory(prefix="sketchpad-") as tmp:
        made = write_all(project, Path(tmp), mix, stems) if project.duration(include_drums=True) > 0 else []
        return _pack(project, target, sorted(made), progress)


def _pack(project: Project, target: Path, made: list[Path], progress) -> Path:
    project.save()
    files = [(f, f.relative_to(project.path).as_posix()) for f in
             [project.path / PROJECT_FILE] + [project.path / f for f in sorted(project.files_in_use())]]
    files += [(f, f"export/{f.name}") for f in made]
    whole = sum(f.stat().st_size for f, _ in files) or 1
    folder = target.stem
    part = target.with_name(target.name + ".part")
    done = 0
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            for f, name in files:
                name = f"{folder}/{name}"
                with f.open("rb") as src, z.open(zipfile.ZipInfo.from_file(f, name), "w", force_zip64=True) as dst:
                    while block := src.read(1 << 20):
                        dst.write(block)
                        done += len(block)
                        if progress:
                            progress(done / whole)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    return target


def open_zip(source: Path, folder: Path) -> Path:
    """Unpacks a jam into a new folder inside `folder` and returns it. Nothing else in the ZIP is unpacked;
    what is in export/ can be made again."""
    source, folder = Path(source), Path(folder)
    bad = ValueError(tr("This ZIP file does not hold a jam."))
    try:
        z = zipfile.ZipFile(source)
    except (zipfile.BadZipFile, OSError):
        raise bad from None
    with z:
        tops = [PurePosixPath(n) for n in z.namelist() if PurePosixPath(n).name == PROJECT_FILE]
        if not tops:
            raise bad
        root = min(tops, key=lambda p: len(p.parts)).parent
        wanted = []
        for i in z.infolist():
            p = PurePosixPath(i.filename)
            if i.is_dir() or not p.is_relative_to(root):
                continue
            rel = p.relative_to(root)
            if rel == PurePosixPath(PROJECT_FILE) or (
                    len(rel.parts) == 2 and rel.parts[0] == "audio" and rel.suffix.lower() == ".wav"
                    and "\\" not in rel.name and ":" not in rel.name):
                wanted.append((i, rel))
        if sum(i.file_size for i, _ in wanted) > MOST:
            raise bad
        try:
            info = json.loads(z.read(str(root / PROJECT_FILE)))
            used = {t["file"] for t in info.get("tracks", [])}
            used |= {c["file"] for t in info.get("tracks", []) for c in t.get("clips") or []}
        except (ValueError, KeyError, TypeError, AttributeError):
            raise bad from None
        missing = used - {str(rel) for _, rel in wanted}
        if missing:
            raise ValueError(tr("Recordings are missing in this ZIP file: {names}",
                                names=", ".join(sorted(str(PurePosixPath(m).name) for m in missing))))
        folder.mkdir(parents=True, exist_ok=True)
        base = root.name or source.stem
        with tempfile.TemporaryDirectory(dir=folder, prefix=".unpack-") as tmp:
            out = Path(tmp) / "jam"
            (out / "audio").mkdir(parents=True)
            for i, rel in wanted:
                with z.open(i) as src, (out / str(rel)).open("wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
            Project.load(out)
            target, n = folder / base, 2
            while target.exists():
                target, n = folder / f"{base} {n}", n + 1
            out.rename(target)
    return target
