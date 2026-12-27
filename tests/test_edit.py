# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Cuts, moves and undo on the project itself. Run: python tests/test_edit.py"""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from sketchpad import edit, mixer
from sketchpad.project import Project

SR = 48000
tmp = Path(tempfile.mkdtemp())
p = Project.create(tmp / "j", "j")
rng = np.random.default_rng(1)
A = (rng.random((10 * SR, 2)) * 0.5 - 0.25).astype(np.float32)
B = (rng.random((4 * SR, 1)) * 0.5 - 0.25).astype(np.float32)
a, b = p.add_audio(A, "A"), p.add_audio(B, "B", offset=2.0)
A, B = p.load_audio(a).copy(), p.load_audio(b).copy()
raw = (p.path / a.file).read_bytes()
F = int(edit.FADE_S * SR)
s = lambda t: int(t * SR)
start = p.state()

assert edit.split(p, a, 4.0) and len(a.clips) == 2
assert np.array_equal(p.load_audio(a), A), "a cut alone must not be heard"
assert not edit.split(p, a, 20.0) and not edit.split(p, b, 1.0)
assert edit.part_at(p, a, 5.0) == (4.0, 10.0) and edit.part_at(p, a, 11.0) is None

edit.delete(p, a, 4.0, 6.0)
x = p.load_audio(a)
assert not x[s(4):s(6)].any() and np.array_equal(x[s(6) + F:], A[s(6) + F:]) and np.array_equal(x[:s(4) - F], A[:s(4) - F])
assert abs(x[s(6)]).max() == 0 and abs(x[s(4) - 1]).max() == 0          # faded, no click

edit.move(p, a, 6.0, 8.0, 3.0)                                            # onto the first part
x = p.load_audio(a)
assert np.array_equal(x[s(3) + F:s(5) - F], A[s(6) + F:s(8) - F]) and not x[s(5):s(8)].any()
assert np.array_equal(x[:s(3) - F], A[:s(3) - F]) and np.array_equal(x[s(8) + F:], A[s(8) + F:])

pieces = edit.copy(p, b, 3.0, 5.0)                                        # mono into a stereo track
edit.paste(p, a, pieces, 11.0, 2.0)
x = p.load_audio(a)
assert len(x) == s(13) and np.array_equal(x[s(11) + F:s(13) - F, 1], B[s(1) + F:s(3) - F, 0])

edit.delete(p, a, 0.0, 1.0)                                               # the track now starts later
assert a.offset == 1.0 and np.array_equal(p.load_audio(a)[F:s(1)], A[s(1) + F:s(2)])
mix = mixer.mixdown(p)
q = Project.load(p.path) if not p.save() else None
assert np.array_equal(mixer.mixdown(q), mix) and len(mix) == s(13)
edited = p.state()

edit.delete(p, b, 0.0, 99.0)
assert b.clips == [] and p.duration() == 13.0 and len(p.load_audio(b)) == 0
mixer.mixdown(p)
p.tracks.remove(b); p.sort_files()
assert (p.path / b.file).exists(), "still used by a clip in A"
p.restore(start)
assert np.array_equal(p.load_audio(p.tracks[0]), A) and p.tracks[1].offset == 2.0
p.tracks.pop(); p.sort_files()
assert not (p.path / b.file).exists() and (p.path / "removed" / "B.wav").exists()
assert p.add_audio(B, "B").file != b.file
p.restore(edited); p.sort_files(); p._cache.clear()
assert np.array_equal(mixer.mixdown(p), mix)
assert (p.path / a.file).read_bytes() == raw, "the recording must stay as it was"
p.master_db = -6.0
assert np.allclose(mixer.mixdown(p), mix * 10 ** (-6 / 20), atol=1e-6)
print("ALL OK")
