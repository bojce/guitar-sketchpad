# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Guitar SketchPad - a lightweight multitrack idea recorder."""
import sys

__version__ = "1.0.0"
VERSION_NAME = __version__ + (" experimental" if sys.platform == "darwin" else "")          # as people see it
