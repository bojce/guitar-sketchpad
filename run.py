# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Starts Guitar SketchPad from a finished package (with its own python/ and libs/ folders).

    run.py                    the window            run.py record ...     a typed command (see: run.py --help)
    run.py mcp                for an AI app         run.py --uninstall    remove an installed copy
"""
import os
import sys

APP = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [APP, os.path.join(APP, "libs")]


def folder_for_settings() -> str:
    if sys.platform == "darwin":                   # an .app must not change itself
        return os.path.expanduser("~/Library/Application Support/Guitar SketchPad")
    return os.path.join(APP, "settings")


def main() -> int:
    settings = os.environ.setdefault("SKETCHPAD_CONFIG_DIR", folder_for_settings())
    args = sys.argv[1:]
    if args[:1] == ["mcp"]:
        from sketchpad.mcp import serve
        serve()
        return 0
    if args and args[0] != "--uninstall" and not os.path.isdir(args[0]):
        from sketchpad.cli import main as cli
        for out in (sys.stdout, sys.stderr):
            out.reconfigure(encoding="utf-8", errors="replace")
        return cli(["--help"] if args[0] == "help" else args)
    # messages of the desktop's own libraries go to a file, for when something does not work
    where = settings if os.path.isdir(settings) else None
    log = open(os.path.join(where, "last-run.log") if where else os.devnull, "w", encoding="utf-8", errors="replace", buffering=1)
    try:
        os.dup2(log.fileno(), 1), os.dup2(log.fileno(), 2)
    except OSError:
        pass
    sys.stdout = sys.stderr = log
    os.chdir(os.path.expanduser("~"))              # the program's folder must not stay in use when it is replaced
    from sketchpad.gui.app import main as window
    return window(args)


if __name__ == "__main__":
    sys.exit(main())
