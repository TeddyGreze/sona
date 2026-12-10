"""Vérifie les dépendances système et explique comment les installer."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from datetime import date

STALE_AFTER_DAYS = 60

_INSTALL_HINTS = {
    "ffmpeg": "Installez-le avec : winget install Gyan.FFmpeg  (macOS : brew install ffmpeg)",
    "ffprobe": "Il est fourni avec ffmpeg : winget install Gyan.FFmpeg",
    "node": "Installez Node.js (winget install OpenJS.NodeJS.LTS) ou Deno (winget install DenoLand.Deno)",
}
YTDLP_UPDATE_HINT = "Mettez-le à jour avec : uv sync --upgrade-package yt-dlp"


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    version: str = ""
    hint: str = ""
    warning: bool = False


def _version_of(path: str, flag: str = "-version") -> str:
    try:
        out = subprocess.run(
            [path, flag], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    first = out.strip().splitlines()[0] if out.strip() else ""
    # « ffmpeg version 8.0.1-full_build-www.gyan.dev Copyright… » → « 8.0.1-full_build-www.gyan.dev »
    parts = first.split()
    if len(parts) >= 3 and parts[1] == "version":
        return parts[2]
    return first


def check_binary(name: str) -> Check:
    path = shutil.which(name)
    if not path:
        return Check(name, False, hint=_INSTALL_HINTS.get(name, ""))
    return Check(name, True, version=_version_of(path))


def check_ytdlp(version: str | None = None, today: date | None = None) -> Check:
    if version is None:
        try:
            from yt_dlp.version import __version__ as version
        except ImportError:
            return Check("yt-dlp", False, hint="Lancez : uv sync")
    today = today or date.today()
    try:
        y, m, d = (int(x) for x in version.split(".")[:3])
        age = (today - date(y, m, d)).days
    except ValueError:
        age = 0
    if age > STALE_AFTER_DAYS:
        return Check(
            "yt-dlp", True, version,
            hint=f"Version vieille de {age} jours : les plateformes changent souvent. {YTDLP_UPDATE_HINT}",
            warning=True,
        )
    return Check("yt-dlp", True, version, hint=YTDLP_UPDATE_HINT)


def js_runtime() -> str | None:
    """Runtime JS utilisable par yt-dlp pour YouTube (deno préféré, sinon node)."""
    for name in ("deno", "node"):
        if shutil.which(name):
            return name
    return None


def check_js_runtime() -> Check:
    name = js_runtime()
    if not name:
        return Check(
            "runtime JS", False,
            hint="YouTube exige un runtime JavaScript. " + _INSTALL_HINTS["node"],
        )
    return Check("runtime JS", True, version=f"{name} {_version_of(shutil.which(name) or name, '--version')}")


def versions() -> dict[str, str]:
    """Versions affichées dans le diagnostic."""
    import platform
    from importlib.metadata import PackageNotFoundError, version

    def pkg(name: str) -> str:
        try:
            return version(name)
        except PackageNotFoundError:
            return ""

    ffmpeg = shutil.which("ffmpeg")
    runtime = js_runtime()
    return {
        "app": pkg("music"),
        "python": platform.python_version(),
        "ytdlp": pkg("yt-dlp"),
        "ytdlpEjs": pkg("yt-dlp-ejs"),
        "ffmpeg": _version_of(ffmpeg) if ffmpeg else "",
        "jsRuntime": f"{runtime} {_version_of(shutil.which(runtime) or runtime, '--version')}" if runtime else "",
    }


def run() -> list[Check]:
    return [check_binary("ffmpeg"), check_binary("ffprobe"), check_ytdlp(), check_js_runtime()]


def blocking_failures(checks: list[Check]) -> list[Check]:
    """ffmpeg et ffprobe sont indispensables ; le runtime JS ne bloque que YouTube."""
    return [c for c in checks if not c.ok and c.name in ("ffmpeg", "ffprobe", "yt-dlp")]
