# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Windows: a card set to a sound format it refuses. The device list is what PortAudio gave on a real Windows 10.
Run: python tests/test_windows_card.py"""
from fake_window import *
import io

APIS = [{"name": "MME"}, {"name": "Windows DirectSound"}, {"name": "Windows WASAPI", "default_input_device": 4, "default_output_device": 5}]
dev = lambda name, api, i, o: {"name": name, "hostapi": api, "max_input_channels": i, "max_output_channels": o, "default_samplerate": 48000.0}
BAD = [dev("Microphone (2- Nanocore)", 0, 2, 0), dev("Primary Sound Capture Driver", 1, 2, 0), dev("Microphone (2- Nanocore)", 1, 2, 0),
       dev("Speakers (Realtek Audio)", 1, 0, 2), dev("", 2, 0, 0), dev("Speakers (Realtek Audio)", 2, 0, 2)]
GOOD = BAD[:4] + [dev("Microphone (2- Nanocore)", 2, 2, 0), BAD[5]]
now = [BAD]


def query(device=None, kind=None):
    if device is None and kind is None:
        return now[0]
    d = now[0][{"input": 4, "output": 5}[kind] if device is None else device]
    if kind and not d[f"max_{kind}_channels"]:
        raise ValueError(f"Not an {kind} device: {d['name']!r}")
    return d


sd.query_devices, sd.query_hostapis = query, lambda i=None: APIS[i] if i is not None else tuple(APIS)
real, sys.platform = sys.platform, "linux"
assert engine.refused_cards() == []                                # not on Windows
sys.platform = "win32"
try:
    assert engine.refused_cards() == ["Microphone (2- Nanocore)"] and "Nanocore" in engine.refused_text() and all(x in engine.refused_text() for x in ("48000", "44100"))
    err, sys.stderr = sys.stderr, io.StringIO()
    d = dialogs.AudioDialog(w, w.engine, dict(w.cfg, device=None)); d.show(); wait(30)
    said, sys.stderr = sys.stderr.getvalue(), err
    assert d.refused.height() >= d.refused.heightForWidth(d.refused.width())
    assert d.refused.isVisible() and "Nanocore" in d.refused.text() and "Nanocore" not in d.message.text()
    assert "Not an input device" in said and "Windows WASAPI: ''" in said, said
    for lang in ("sr-Cyrl", "sr-Latn"):
        from sketchpad import i18n
        i18n.set_language(lang); assert "Nanocore" in engine.refused_text() and "What to do" not in engine.refused_text()
    i18n.set_language("en")
    now[0] = GOOD; d._fill(); wait(30)
    assert engine.refused_cards() == [] and not d.refused.isVisible(), d.refused.text()
    try:
        engine.find_device("another card"); raise SystemExit("found?")
    except engine.AudioError as e:
        assert "was not found" in str(e)
    now[0] = BAD
    try:
        engine.find_device("Nanocore"); raise SystemExit("found?")
    except engine.AudioError as e:
        assert "48000" in str(e)
    d.close()
finally:
    sys.platform = real
print("Windows card OK", flush=True); os._exit(0)
