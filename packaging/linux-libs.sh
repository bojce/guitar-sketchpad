#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
# The few system libraries a Linux package has to bring itself, because not every desktop has them:
# PortAudio (sound) and libxcb-cursor with its helpers (the window on X11).
#   packaging/linux-libs.sh OUTPUT_FOLDER
# Needs: gcc, make, libasound2-dev, libxcb-cursor0, curl
set -euo pipefail
OUT="$(mkdir -p "$1" && cd "$1" && pwd)"
VERSION=v19.7.0
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
curl -fsSL "https://codeload.github.com/PortAudio/portaudio/tar.gz/refs/tags/$VERSION" | tar xz -C "$WORK" --strip-components=1
cd "$WORK"
./configure --with-alsa --without-jack --without-oss --disable-static >/dev/null
make -j4 lib/libportaudio.la >/dev/null 2>&1
cp -L lib/.libs/libportaudio.so.2 "$OUT/"
strip "$OUT/libportaudio.so.2"
cp LICENSE.txt "$OUT/PortAudio.txt"
# from Ubuntu 22.04, so that the package also runs on systems older than the one it is made on
DEB=libxcb-cursor0_0.1.1-4ubuntu1_amd64.deb
curl -fsSL "http://archive.ubuntu.com/ubuntu/pool/universe/x/xcb-util-cursor/$DEB" -o "$DEB"
echo "c9b5d1ad4af57397b1bd77e0a92750e34419def134c0282a0836ae9efc07cf64  $DEB" | sha256sum -c --quiet
dpkg -x "$DEB" deb
cp -L deb/usr/lib/x86_64-linux-gnu/libxcb-cursor.so.0 "$OUT/"
for f in libxcb-render-util.so.0 libxcb-image.so.0 libxcb-util.so.1; do
    cp -L "$(ldconfig -p | awk -v f="$f" '$1 == f {print $NF; exit}')" "$OUT/"
done
cp deb/usr/share/doc/libxcb-cursor0/copyright "$OUT/xcb-util.txt"
ls "$OUT"
