# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Exercise audio_io.record_take/play_mix with a fake sounddevice module."""
import sys, types, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np

SR = 48000
class CallbackStop(Exception): pass
class FakeStream:
    latency = (0.010, 0.020)
    def __init__(self, samplerate, device=None, channels=None, dtype=None, callback=None, finished_callback=None):
        self.cb, self.ch, self.fin = callback, channels, finished_callback
        self.sr = samplerate
    def __enter__(self):
        def run():
            fr = 512
            n_in = self.ch[0] if isinstance(self.ch, tuple) else 0
            n_out = self.ch[1] if isinstance(self.ch, tuple) else self.ch
            for i in range(int(1.0 * self.sr / fr)):          # 1 second of audio
                ind = np.full((fr, max(n_in,1)), 0.25, dtype=np.float32)
                ind[:, 0] = np.sin(np.arange(i*fr, (i+1)*fr) * 0.05)
                out = np.zeros((fr, n_out), dtype=np.float32)
                try:
                    if isinstance(self.ch, tuple): self.cb(ind, out, fr, None, None)
                    else: self.cb(out, fr, None, None)
                except CallbackStop:
                    break
                time.sleep(0.0005)
            if self.fin: self.fin()
            fake_stop_input()
        self.t = threading.Thread(target=run, daemon=True); self.t.start()
        return self
    def __exit__(self, *a): self.t.join(timeout=5)
Stream = FakeStream
OutputStream = FakeStream
def query_devices(device=None, kind=None):
    return {"max_output_channels": 2, "max_input_channels": 2}
sd = types.ModuleType("sounddevice"); sd.Stream = Stream; sd.OutputStream = OutputStream
sd.query_devices = query_devices; sd.query_hostapis = lambda: (); sd.CallbackStop = CallbackStop
sys.modules["sounddevice"] = sd

import builtins
ev = threading.Event()
def fake_stop_input(): ev.set()
def fake_input(*a):
    ev.wait(timeout=5); return ""
builtins.input = fake_input

from sketchpad import audio_io
mix = np.zeros((SR*2, 2), dtype=np.float32); mix[:, :] = 0.1
take, info = audio_io.record_take(mix, SR, channels=(1,), latency_ms=None, adjust_ms=0.0)
exp_trim = round(0.030 * SR)
assert info["trimmed_samples"] == exp_trim, info
assert take.shape[1] == 1 and len(take) > SR // 2, take.shape
print("record_take OK", info, "len", len(take))
ev.clear()
take2, info2 = audio_io.record_take(np.zeros((0, 2), dtype=np.float32), SR, channels=(1,))
assert info2["trimmed_samples"] == 0
print("first-take (no playback, no trim) OK")
ev.clear()
take3, _ = audio_io.record_take(np.zeros((0, 2), dtype=np.float32), SR, channels=(1, 2))
assert take3.shape[1] == 2 and np.allclose(take3[:, 1], 0.25) and np.abs(take3[:, 0]).max() > 0.9, take3.shape
print("stereo take (channels 1+2) OK")
ev.clear()
audio_io.play_mix(mix, SR)
print("play_mix OK")
