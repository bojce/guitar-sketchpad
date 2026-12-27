# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""Downloading with progress. Only the standard library, so it works before anything else is there."""
from __future__ import annotations

import hashlib
import ssl
import urllib.request
import zipfile
from pathlib import Path

# parts of the libraries that the program never uses
SKIP = ("/tests/", "/mpl-data/sample_data/", ".dist-info/RECORD")


def context() -> ssl.SSLContext:
    """The certificates of this computer; Linux distributions keep them in different places."""
    c = ssl.create_default_context()
    for f in ("/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/ca-bundle.pem"):
        if not c.cert_store_stats()["x509_ca"] and Path(f).exists():
            c.load_verify_locations(f)
    return c


class Stopped(Exception):
    pass


def get(url: str, to: Path, progress, stop, sha256: str = "") -> None:
    """Download with progress(done bytes, all bytes); stop() returns True to give up."""
    part = to.with_name(to.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=30, context=context()) as r, open(part, "wb") as f:
            size, done, seen = int(r.headers.get("Content-Length") or 0), 0, hashlib.sha256()
            while block := r.read(1 << 16):
                if stop():
                    raise Stopped()
                f.write(block)
                seen.update(block)
                done += len(block)
                progress(done, size)
        if size and done != size:
            raise OSError("the download was cut off")
        if sha256 and seen.hexdigest() != sha256:
            raise OSError("the downloaded file is damaged")
        part.replace(to)
    finally:
        part.unlink(missing_ok=True)


def unpack_wheel(whl: Path, into: Path) -> None:
    with zipfile.ZipFile(whl) as z:
        for n in z.namelist():
            if not any(s in "/" + n for s in SKIP):
                z.extract(n, into)
