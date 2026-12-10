"""Où trouver ffmpeg, ffprobe et le runtime JavaScript de yt-dlp.

Mode développement : le PATH de la machine. Application installée (`SONA_BUNDLED_BIN`, posé par l'enveloppe de
bureau) : uniquement les copies embarquées, jamais le PATH, pour qu'un programme du même nom ailleurs sur la
machine ne soit jamais utilisé à leur place.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

BUNDLE_ENV = "SONA_BUNDLED_BIN"
# (nom attendu par yt-dlp, exécutable), par ordre de préférence
JS_RUNTIMES = (("deno", "deno"), ("node", "node"), ("quickjs", "qjs"))


def bundled_dir() -> Path | None:
    value = os.environ.get(BUNDLE_ENV)
    return Path(value) if value else None


def is_bundled() -> bool:
    return bundled_dir() is not None


def find(name: str) -> str | None:
    """Chemin de l'exécutable `name` (un chemin absolu est rendu tel quel), ou None."""
    if os.path.isabs(name):
        return name
    root = bundled_dir()
    if root is None:
        return shutil.which(name)
    exe = root / (name + (".exe" if sys.platform == "win32" else ""))
    return str(exe) if exe.is_file() else None


def js_runtime() -> tuple[str, str] | None:
    """(nom yt-dlp, chemin) du runtime JavaScript disponible, ou None."""
    for runtime, exe in JS_RUNTIMES:
        path = find(exe)
        if path:
            return runtime, path
    return None
