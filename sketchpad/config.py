# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""User settings: settings/config.json in the program folder when started with start.sh,
otherwise ~/.config/sketchpad/config.json."""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULTS = {
    "device": None,          # sounddevice name or index; null = system default
    "channel": 1,            # 1-based input channel (the guitar); stereo uses this one and the next
    "input": "mono",         # "mono" (one input channel) or "stereo" (two: channel, channel+1)
    "latency_ms": None,      # measured round-trip latency; null = use what the driver reports
    "latency_adjust_ms": 0.0,  # manual fine-tune added on top (positive = shift take earlier)
    "volume_db": 0.0,        # headphone/playback level (only what you hear, never the recorded data)
    # window (GUI) settings
    "level_unit": "%",       # track level shown in "%" or "dB"
    "always_back": True,     # keep listening and hold the last minute, so it can be saved afterwards
    "inputs": [],            # several inputs at once: [{"name", "role", "channels": [1] or [1, 2]}, ...]
    "export_mix": ["wav"],   # formats of the exported mix: wav, flac, mp3
    "export_stems": "wav",   # separate tracks: wav, flac or "" for none
    "export_daw": [],        # projects for a studio program: "reaper", "ardour"
    "export_removed": False, # the deleted recordings too, only in an export to a folder
    "ai": False,             # let an AI app on this computer see the open jam (mcp.py)
    "voice": False,          # voice commands
    "voice_device": None,    # their microphone; null = system default
    "voice_channel": 1,
    "theme": "retro-system", # look, see gui/theme.py CHOICES; a saved choice of an earlier version stays as it was
    "language": "en",        # name of a file in lang/, without .conf
    "jams_dir": None,        # where new jams are created; null = "Jams" in the Music folder
    "last_jam": None,
    "recent": [],
}


def config_path() -> Path:
    """start.sh sets SKETCHPAD_CONFIG_DIR to the program's own settings/ folder (portable);
    without it the usual ~/.config/sketchpad is used."""
    own = os.environ.get("SKETCHPAD_CONFIG_DIR")
    if own:
        return Path(own) / "config.json"
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "sketchpad" / "config.json"


def load() -> dict:
    cfg = dict(DEFAULTS)
    p = config_path()
    if p.exists():
        try:
            cfg.update(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return cfg


def save(cfg: dict) -> None:
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
