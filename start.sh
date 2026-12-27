#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
# Guitar SketchPad launcher. Unpack the folder anywhere and run ./start.sh
#
#   ./start.sh                     open the program
#   ./start.sh --terminal          open the Guitar SketchPad terminal for typed commands (sp help)
#   ./start.sh record ...          run one command directly (same as: sp record ...)
#   ./start.sh --remove-shortcut   remove the menu shortcut (do this before deleting the folder)
#   ./start.sh --no-shortcut       start without creating/updating the menu shortcut
#
# A finished package brings its own Python (python/) and shows a window on the first run.
# With the source code only, this script does the rest:
#
# First run: checks what is missing, installs the Python libraries INSIDE this folder
# (.venv/), keeps settings inside this folder (settings/), and adds a menu shortcut.
# Nothing outside this folder is changed, except the shortcut and, only if you say yes,
# missing system packages (needs your password).
set -euo pipefail

APP_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
VENV="$APP_DIR/.venv"
SETTINGS="$APP_DIR/settings"
APP_ID="guitar-sketchpad"
APP_NAME="Guitar SketchPad"
WINDOW=1
if [[ ! -d "$APP_DIR/sketchpad/gui" ]]; then      # the package with typed commands only
    WINDOW=""; APP_ID="guitar-sketchpad-cli"; APP_NAME="Guitar SketchPad CLI"
fi
DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP_FILE="$DESKTOP_DIR/$APP_ID.desktop"

say()  { printf '%s\n' "$*"; }
fail() { printf 'Guitar SketchPad: %s\n' "$*" >&2; pause_if_menu; exit 1; }
pause_if_menu() { [[ "${SKETCHPAD_FROM_MENU:-}" == 1 && -t 0 ]] && read -rp "Press Enter to close." _ || true; }

# ---- shortcut ----------------------------------------------------------
remove_shortcut() {
    rm -f "$DESKTOP_FILE"
    command -v update-desktop-database >/dev/null && update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
    say "Menu shortcut removed. You can now delete the folder $APP_DIR"
}

make_shortcut() {
    # A per-user .desktop file works for classic menus (Audio / Sound & Video folder,
    # from Categories) and for newer launchers (GNOME dash, KDE, etc.). It is rewritten
    # whenever the folder has moved, so the shortcut follows the program.
    [[ "$(uname -s)" == Linux ]] || return 0
    local want
    want="[Desktop Entry]
Type=Application
Name=$APP_NAME
GenericName=Idea recorder
Comment=Record a guitar idea, get drums that follow it
Exec=env SKETCHPAD_FROM_MENU=1 \"$APP_DIR/start.sh\"
Path=$HOME
Icon=$APP_DIR/icons/hicolor/256x256/apps/guitar-sketchpad.png
Terminal=$([[ -n "$WINDOW" ]] && echo false || echo true)
StartupWMClass=$APP_ID
Categories=AudioVideo;Audio;Recorder;
Keywords=guitar;record;drums;sketch;
StartupNotify=true"
    if [[ ! -f "$DESKTOP_FILE" ]] || [[ "$(cat "$DESKTOP_FILE")" != "$want" ]]; then
        mkdir -p "$DESKTOP_DIR"
        printf '%s\n' "$want" > "$DESKTOP_FILE"
        chmod +x "$DESKTOP_FILE"
        command -v update-desktop-database >/dev/null && update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
        say "Menu shortcut added: $APP_NAME (Audio / Sound & Video). Remove it with: $APP_DIR/start.sh --remove-shortcut"
    fi
}

# ---- system checks -----------------------------------------------------
find_python() {
    local p
    for p in python3 python; do
        if command -v "$p" >/dev/null && "$p" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
            echo "$p"; return 0
        fi
    done
    return 1
}

has_lib() {
    local lc
    lc="$(command -v ldconfig || echo /sbin/ldconfig)"
    "$lc" -p 2>/dev/null | grep "$1" >/dev/null      # not -q: it would break the pipe and count as "missing"
}

missing_system_packages() {
    local miss=() py="$1"
    "$py" -c 'import ensurepip, venv' 2>/dev/null || miss+=(python3-venv)
    has_lib libportaudio.so || miss+=(libportaudio2)
    has_lib libsndfile.so || miss+=(libsndfile1)
    [[ -n "$WINDOW" ]] || { echo "${miss[@]:-}"; return; }
    has_lib libEGL.so || miss+=(libegl1)
    # only needed for the window on X11, not on Wayland
    [[ "${XDG_SESSION_TYPE:-}" == wayland ]] || has_lib libxcb-cursor.so || miss+=(libxcb-cursor0)
    echo "${miss[@]:-}"
}

offer_install() {
    local pkgs="$1"
    say "These system packages are missing: $pkgs"
    if ! command -v apt-get >/dev/null; then
        fail "Install them with your distribution's package manager, then run start.sh again."
    fi
    say "Install them now with: sudo apt-get install $pkgs"
    read -rp "Install? It asks for your password. [y/N] " ans
    if [[ "$ans" =~ ^[YyDd] ]]; then
        sudo apt-get install -y $pkgs \
            || { sudo apt-get update && sudo apt-get install -y $pkgs; } \
            || fail "Installation failed."
    else
        fail "Not installed. Run start.sh again when they are installed."
    fi
}

# ---- python environment inside the folder ------------------------------
# What the installed libraries belong to: the list itself and the Python version, so a
# system upgrade to a newer Python is noticed too.
req_hash() { { cat "$APP_DIR/requirements.txt"; "$VENV/bin/python" -V; } 2>&1 | sha256sum | cut -d' ' -f1; }

env_ready() {
    local stamp="$VENV/.sketchpad-installed"
    [[ -x "$VENV/bin/python" && -f "$stamp" && "$(cat "$stamp")" == "$(req_hash)" ]]
}

ensure_env() {
    local stamp="$VENV/.sketchpad-installed"
    env_ready && return 0                          # ready: start right away
    local py
    py="$(find_python)" || fail "Python 3.10 or newer is needed (sudo apt-get install python3)."
    local miss
    miss="$(missing_system_packages "$py")"
    [[ -n "$miss" ]] && offer_install "$miss"
    say "First start: installing the Python libraries into $VENV (needs internet, a few minutes)..."
    "$py" -m venv --clear "$VENV" || fail "Could not create $VENV"
    "$VENV/bin/python" -m pip install --disable-pip-version-check -q --upgrade pip >/dev/null 2>&1 || true
    "$VENV/bin/python" -m pip install --disable-pip-version-check -q -r "$APP_DIR/requirements.txt" \
        || fail "Installing the Python libraries failed (no internet?). Run start.sh again."
    req_hash > "$stamp"
    say "Done."
}

ensure_settings() {
    mkdir -p "$SETTINGS"
    [[ -f "$SETTINGS/config.json" ]] && return 0
    # take over the audio device etc. from an earlier version: the folder the menu
    # shortcut points to, or the old place in ~/.config
    local old dir=""
    [[ -f "$DESKTOP_FILE" ]] && dir="$(sed -n 's/^Exec=.*"\(.*\)\/start\.sh".*/\1/p' "$DESKTOP_FILE" | head -1)"
    for old in "$dir/settings/config.json" "${XDG_CONFIG_HOME:-$HOME/.config}/sketchpad/config.json"; do
        if [[ -f "$old" ]]; then
            cp "$old" "$SETTINGS/config.json"
            say "Copied your earlier settings from $old"
            return 0
        fi
    done
}

# Started from the menu (no terminal) while something still has to be installed:
# continue in a terminal window, so questions and progress are visible.
reopen_in_terminal() {
    local t
    export SKETCHPAD_FROM_MENU=1
    for t in ptyxis gnome-terminal kgx; do
        command -v "$t" >/dev/null && exec "$t" -- "$APP_DIR/start.sh" "$@"
    done
    for t in konsole xfce4-terminal x-terminal-emulator xterm; do
        command -v "$t" >/dev/null && exec "$t" -e "$APP_DIR/start.sh" "$@"
    done
    command -v notify-send >/dev/null && notify-send "Guitar SketchPad" "Run $APP_DIR/start.sh once in a terminal to finish the installation."
    exit 1
}

# ---- run ----------------------------------------------------------------
run_shell() {
    local rc
    rc="$(mktemp)"
    cat > "$rc" <<EOF
[ -f ~/.bashrc ] && . ~/.bashrc
sp() { if [ \$# -eq 0 ]; then set -- help; fi; "$APP_DIR/start.sh" --no-shortcut "\$@"; }
export -f sp 2>/dev/null
PS1='\[\e[1;34m\]Guitar SketchPad\[\e[0m\] \w \$ '
rm -f "$rc"
echo "Guitar SketchPad terminal. Type 'sp' and a command, for example:"
echo "  sp devices          list audio devices"
echo "  sp new ~/Ideas/riff1 && cd ~/Ideas/riff1"
echo "  sp record           (inside a project folder)"
echo "  sp help             all commands      exit   close"
EOF
    exec bash --rcfile "$rc" -i
}

if [[ -x "$APP_DIR/python/bin/python3" ]]; then     # a finished package with its own Python: nothing to install
    case "${1:-}" in
        --remove-shortcut) remove_shortcut; exit 0 ;;
        --no-shortcut) shift ;;
        --terminal) run_shell ;;
    esac
    exec "$APP_DIR/python/bin/python3" -I "$APP_DIR/run.py" "$@"
fi

if [[ "${1:-}" == mcp ]]; then                  # started by an AI app: only the protocol may be written out
    env_ready || { echo "Start Guitar SketchPad once by hand first; it installs what it needs." >&2; exit 1; }
    export SKETCHPAD_CONFIG_DIR="$SETTINGS" PYTHONPATH="$APP_DIR"
    exec "$VENV/bin/python" -m sketchpad.mcp
fi

MODE=window
case "${1:-}" in
    --remove-shortcut) remove_shortcut; exit 0 ;;
    --no-shortcut) shift; NO_SHORTCUT=1 ;;
esac
if [[ "${1:-}" == --terminal ]]; then
    MODE=terminal; shift
elif [[ $# -eq 0 && -z "$WINDOW" ]]; then
    MODE=terminal
elif [[ $# -gt 0 ]]; then
    MODE="command"
fi

if [[ ! -t 0 && "$MODE" != command ]] && ! env_ready; then
    reopen_in_terminal "$@"
fi
ensure_env
ensure_settings
[[ -z "${NO_SHORTCUT:-}" ]] && make_shortcut

export SKETCHPAD_CONFIG_DIR="$SETTINGS"
export PYTHONPATH="$APP_DIR${PYTHONPATH:+:$PYTHONPATH}"

case "$MODE" in
    terminal) run_shell ;;
    command)
        [[ "$1" == help ]] && set -- --help
        exec "$VENV/bin/python" -m sketchpad "$@" ;;
    window)
        # Messages (mostly harmless notes from the desktop's own libraries) go to a file;
        # they are shown only when the program could not run.
        LOG="$SETTINGS/last-run.log"
        [[ -t 0 ]] || exec "$VENV/bin/python" -m sketchpad.gui >"$LOG" 2>&1
        say "Opening Guitar SketchPad. You can close this terminal after you close the program."
        code=0
        "$VENV/bin/python" -m sketchpad.gui >"$LOG" 2>&1 || code=$?
        if [[ "$code" != 0 && "$code" != 130 ]]; then
            tail -n 20 "$LOG" >&2
            fail "The program stopped with an error (messages above, all of them in $LOG)."
        fi ;;
esac
