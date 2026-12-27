# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Project model. A project is a folder: project.json + audio/*.wav."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from . import edit, wavio
from .i18n import tr

PROJECT_FILE = "project.json"
SAMPLE_RATE = 48000
ROLES = ("guitar", "acoustic", "bass", "vocal", "keys", "drums", "other")     # what a recording can be


def role_name(role: str) -> str:
    return {"guitar": tr("Guitar"), "acoustic": tr("Acoustic"), "bass": tr("Bass"), "vocal": tr("Vocal"),
            "keys": tr("Keys"), "drums": tr("Drums")}.get(role, tr("Other"))


@dataclass
class Track:
    name: str
    role: str = "guitar"          # guitar | acoustic | bass | vocal | keys | drums | other
    file: str = ""                # path relative to the project folder
    kind: str = "audio"           # audio | drums (drums can be regenerated)
    gain_db: float = 0.0
    pan: float = 0.0              # -1 (left) .. +1 (right)
    mute: bool = False
    offset: float = 0.0           # position on the timeline, seconds
    auto_db: float | None = None  # the gain auto-level chose; the window shows this as 100 % / 0 dB
    clips: list | None = None     # None = the whole file; else see edit.py
    reference: bool = False       # somebody else's song to compare with: heard, never exported


@dataclass
class Section:
    name: str
    start: float = 0.0            # seconds
    bpm: float = 100.0            # quarter notes per minute
    time_sig: str = "4/4"
    downbeat: float = 0.0         # time (s) of a bar-1 downbeat; bar grid is anchored here
    notes: str = ""

    def sig(self) -> tuple[int, int]:
        n, d = self.time_sig.split("/")
        return int(n), int(d)

    def bar_seconds(self) -> float:
        n, d = self.sig()
        return n * (4.0 / d) * 60.0 / self.bpm


@dataclass
class Marker:
    time: float
    text: str


def _known(cls, d: dict):
    """Ignore fields written by a newer version instead of refusing the project."""
    return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class Project:
    path: Path
    name: str = "Untitled"
    sample_rate: int = SAMPLE_RATE
    notes: str = ""
    tracks: list[Track] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    markers: list[Marker] = field(default_factory=list)
    drum_bars: int = 0            # drums made before recording: how many bars; 0 = as long as the recording
    drum_parts: list | None = None  # [[from, to], ...] in seconds where the drums play, to = None: the end; None = everywhere
    drum_room: float = 0.0        # 0 = dry .. 1 = the most room on the drums
    master_db: float = 0.0        # level of the whole mix
    tags: list[str] = field(default_factory=list)
    status: str = ""              # "" | idea | progress | done
    _cache: dict = field(default_factory=dict, repr=False)

    # ---- persistence -------------------------------------------------
    @classmethod
    def create(cls, path, name: str | None = None) -> "Project":
        path = Path(path)
        if (path / PROJECT_FILE).exists():
            raise FileExistsError(f"{path} already contains a project")
        (path / "audio").mkdir(parents=True, exist_ok=True)
        p = cls(path=path, name=name or path.name)
        p.save()
        return p

    @classmethod
    def load(cls, path) -> "Project":
        path = Path(path)
        f = path / PROJECT_FILE
        if not f.exists():
            raise FileNotFoundError(f"No {PROJECT_FILE} in {path} (use 'new' or -p DIR)")
        d = json.loads(f.read_text(encoding="utf-8"))
        return cls(
            path=path,
            name=d.get("name", path.name),
            sample_rate=d.get("sample_rate", SAMPLE_RATE),
            notes=d.get("notes", ""),
            tracks=[_known(Track, t) for t in d.get("tracks", [])],
            sections=[_known(Section, s) for s in d.get("sections", [])],
            markers=[_known(Marker, m) for m in d.get("markers", [])],
            drum_bars=int(d.get("drum_bars", 0)),
            drum_parts=d.get("drum_parts"),
            drum_room=float(d.get("drum_room", 0.0)),
            master_db=float(d.get("master_db", 0.0)),
            tags=[str(t) for t in d.get("tags", [])],
            status=str(d.get("status", "")),
        )

    def save(self) -> None:
        d = {
            "name": self.name,
            "sample_rate": self.sample_rate,
            "notes": self.notes,
            "tracks": [asdict(t) for t in self.tracks],
            "sections": [asdict(s) for s in self.sections],
            "markers": [asdict(m) for m in self.markers],
            "drum_bars": self.drum_bars,
            "drum_parts": self.drum_parts,
            "drum_room": self.drum_room,
            "master_db": self.master_db,
            "tags": self.tags,
            "status": self.status,
        }
        tmp = self.path / (PROJECT_FILE + ".tmp")
        tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path / PROJECT_FILE)

    # ---- undo ---------------------------------------------------------
    _STATE = ("drum_bars", "drum_parts", "drum_room", "master_db")

    def state(self) -> dict:
        """Everything an undo brings back: tracks and their cuts, sections, bookmarks, drums."""
        d = {"tracks": [asdict(t) for t in self.tracks], "sections": [asdict(s) for s in self.sections],
             "markers": [asdict(m) for m in self.markers]}
        return d | {k: getattr(self, k) for k in self._STATE}

    def restore(self, d: dict) -> None:
        d = json.loads(json.dumps(d))                 # the stored state must not change later
        self.tracks = [_known(Track, t) for t in d["tracks"]]
        self.sections = [_known(Section, s) for s in d["sections"]]
        self.markers = [_known(Marker, m) for m in d["markers"]]
        for k in self._STATE:
            setattr(self, k, d[k])

    def files_in_use(self) -> set[str]:
        return {t.file for t in self.tracks} | {c["file"] for t in self.tracks for c in t.clips or []}

    def sort_files(self) -> None:
        """Recordings nothing uses any more go to removed/, and come back when an undo needs them."""
        used = self.files_in_use()
        for rel in used:
            away = self.path / "removed" / Path(rel).name
            if not (self.path / rel).exists() and away.exists():
                away.replace(self.path / rel)
        for f in (self.path / "audio").glob("*.wav"):
            rel = f"audio/{f.name}"
            if rel not in used:
                to = self.path / "removed" / f.name
                to.parent.mkdir(exist_ok=True)
                if to.exists():                       # a take removed long ago had the same name
                    i = 2
                    while (old := to.with_stem(f"{to.stem} ({i})")).exists():
                        i += 1
                    to.replace(old)
                f.replace(to)
                self._cache.pop(rel, None)

    def removed_files(self) -> list[Path]:
        return sorted((self.path / "removed").glob("*.wav"))

    # ---- tracks ------------------------------------------------------
    def track(self, name: str) -> Track:
        for t in self.tracks:
            if t.name.lower() == name.lower():
                return t
        raise KeyError(f"No track named '{name}'. Tracks: {[t.name for t in self.tracks]}")

    def unique_name(self, base: str) -> str:
        names = {t.name.lower() for t in self.tracks}
        if base.lower() not in names:
            return base
        i = 2
        while f"{base} {i}".lower() in names:
            i += 1
        return f"{base} {i}"

    def add_audio(self, data: np.ndarray, name: str, role: str = "guitar",
                  offset: float = 0.0, kind: str = "audio") -> Track:
        name = self.unique_name(name)
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "track"
        rel, i = f"audio/{slug}.wav", 2
        # never overwrite another take: renamed tracks keep their file, removed ones can come back
        while (self.path / rel).exists() or (self.path / "removed" / Path(rel).name).exists():
            rel, i = f"audio/{slug}_{i}.wav", i + 1
        wavio.write_wav(self.path / rel, data, self.sample_rate, 24)
        t = Track(name=name, role=role, file=rel, kind=kind, offset=offset)
        self.tracks.append(t)
        self._cache.pop(rel, None)
        return t

    def replace_audio(self, track: Track, data: np.ndarray) -> None:
        wavio.write_wav(self.path / track.file, data, self.sample_rate, 24)
        self._cache.pop(track.file, None)

    def load_audio(self, track: Track) -> np.ndarray:
        """The track as it plays, with its cuts: float32 [frames, channels] at the project sample rate."""
        if track.clips is None:
            return self.raw_audio(track.file)
        key = json.dumps(track.clips)
        old = self._cache.get(("edited", track.file))
        if old is None or old[0] != key:
            old = self._cache[("edited", track.file)] = (key, edit.compose(self, track.clips))
        return old[1]

    def raw_audio(self, file: str) -> np.ndarray:
        """A recording as it is on the disk."""
        if file not in self._cache:
            data, sr = wavio.read_wav(self.path / file)
            if sr != self.sample_rate:
                from scipy.signal import resample_poly
                from math import gcd
                g = gcd(sr, self.sample_rate)
                data = resample_poly(data, self.sample_rate // g, sr // g, axis=0).astype(np.float32)
            self._cache[file] = data
        return self._cache[file]

    def track_end(self, track: Track) -> float:
        return track.offset + self.load_audio(track).shape[0] / self.sample_rate

    def duration(self, include_drums: bool = False) -> float:
        """How long the jam is. A reference track does not make it longer."""
        return max((self.track_end(t) for t in self.tracks
                    if not t.reference and (include_drums or t.kind != "drums")), default=0.0)

    def end(self) -> float:
        """The last moment at which anything can be heard, reference tracks included."""
        return max((self.track_end(t) for t in self.tracks), default=0.0)

    def takes(self) -> list[Track]:
        """What was played: no drums made by the program and no reference tracks."""
        return [t for t in self.tracks if t.kind == "audio" and not t.reference]

    def planned(self) -> float:
        """End of the drums that were asked for before recording, seconds."""
        if not self.drum_bars or not self.sections:
            return 0.0
        s = self.sorted_sections()[0]
        return max(0.0, s.downbeat) + self.drum_bars * s.bar_seconds()

    def length(self) -> float:
        """What the drums have to cover: the recording, or the planned bars when they are longer."""
        return max(self.duration(), self.planned())

    # ---- sections ----------------------------------------------------
    def sorted_sections(self) -> list[Section]:
        return sorted(self.sections, key=lambda s: s.start)
