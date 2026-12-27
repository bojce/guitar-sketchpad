# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Draws the brushed metal of the retro themes, sketchpad/gui/metal/*.png (needs numpy and Pillow).
The pictures are made once and shipped; they repeat in both directions without a seam."""
from pathlib import Path

import numpy as np
from PIL import Image

W, H = 1024, 384


def brushed(seed: int) -> np.ndarray:
    """Scratches of several lengths, all along the plate; mean 0, deviation 1."""
    rng = np.random.default_rng(seed)
    f = np.fft.rfftfreq(W)
    out = np.zeros((H, W))
    for length, weight in ((40, 0.3), (260, 0.9), (900, 1.0)):
        x = np.fft.irfft(np.fft.rfft(rng.normal(size=(H, W)), axis=1) * np.exp(-2 * (np.pi * f * length) ** 2 / 6), W, axis=1)
        out += weight * x / x.std()
    soft = (np.roll(out, 1, 0) + 2 * out + np.roll(out, -1, 0)) / 4       # not a separate line in every pixel
    out = 1.0 * out + 0.35 * soft
    return out / out.std()


def save(name: str, color: tuple, depth: float, seed: int) -> None:
    x = np.clip(brushed(seed), -2.8, 2.8) * depth
    rgb = np.clip(np.array(color)[None, None] + x[:, :, None] * np.array([1.0, 0.98, 0.94]), 0, 255).astype(np.uint8)
    out = Path(__file__).resolve().parents[1] / "sketchpad" / "gui" / "metal" / f"{name}.png"
    Image.fromarray(rgb).quantize(48, dither=0).save(out, optimize=True)
    print(out, out.stat().st_size // 1024, "KB")


save("black", (31, 30, 30), 2.7, 5)
save("silver", (198, 196, 191), 4.6, 8)
