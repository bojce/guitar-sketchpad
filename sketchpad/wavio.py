# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""WAV reading/writing. Uses soundfile when available, otherwise the stdlib
`wave` module (PCM 16/24/32 only)."""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np


def _sf():
    try:
        import soundfile  # type: ignore
        return soundfile
    except (ImportError, OSError):
        return None


def read_wav(path) -> tuple[np.ndarray, int]:
    """Return (float32 array shaped [frames, channels], sample_rate)."""
    sf = _sf()
    if sf is not None:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return data, int(sr)
    with wave.open(str(path), "rb") as w:
        nch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sw == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v & 0x800000, v - 0x1000000, v)
        data = v.astype(np.float32) / 8388608.0
    elif sw == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV format in {path}; install 'soundfile'.")
    return data.reshape(-1, nch), int(sr)


def write_wav(path, data: np.ndarray, sr: int, bits: int = 24) -> None:
    """Write float audio ([frames] or [frames, channels]) as PCM WAV."""
    data = np.asarray(data, dtype=np.float32)
    if data.ndim == 1:
        data = data[:, None]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    sf = _sf()
    if sf is not None:
        sf.write(str(path), data, sr, subtype={16: "PCM_16", 24: "PCM_24", 32: "PCM_32"}[bits])
        return
    nch = data.shape[1]
    x = np.clip(data, -1.0, 1.0)
    if bits == 16:
        raw = np.round(x * 32767).astype("<i2").tobytes()
    elif bits == 24:
        i = np.round(x * 8388607).astype("<i4")
        raw = i.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    else:
        raw = np.round(x * 2147483647).astype("<i4").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(nch)
        w.setsampwidth(bits // 8)
        w.setframerate(sr)
        w.writeframes(raw)


def write_audio(path, data: np.ndarray, sr: int, bits: int = 24) -> None:
    """WAV, FLAC or MP3 (about 190 kbit/s, varying), by the ending of the name."""
    kind = Path(path).suffix.lower().lstrip(".")
    if kind == "wav":
        write_wav(path, data, sr, bits)
        return
    sf = _sf()
    if sf is None or kind.upper() not in sf.available_formats():
        raise ValueError(f"{kind.upper()} needs the 'soundfile' library.")
    data = np.clip(np.asarray(data, dtype=np.float32), -1.0, 1.0)
    data = data[:, None] if data.ndim == 1 else data
    how = {"flac": {"format": "FLAC", "subtype": "PCM_24" if bits >= 24 else "PCM_16"},
           "mp3": {"format": "MP3", "subtype": "MPEG_LAYER_III", "bitrate_mode": "VARIABLE", "compression_level": 0.2}}[kind]
    with sf.SoundFile(str(path), "w", samplerate=sr, channels=data.shape[1], **how) as f:
        for i in range(0, len(data), sr):          # in pieces: the MP3 encoder cannot take a long song at once
            f.write(data[i:i + sr])


def to_mono(data: np.ndarray) -> np.ndarray:
    return data.mean(axis=1) if data.ndim == 2 else data
