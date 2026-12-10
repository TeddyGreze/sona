"""Réglages de l'application (surchargeables par variables d'environnement SONA_*)."""

from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


_POSIX = os.name != "nt"


def _env(name: str, default: str) -> str:
    return os.environ.get(f"SONA_{name}", default)


def default_cache_dir() -> Path:
    """Cache des pistes. Windows : %TEMP% (propre à l'utilisateur). macOS : ~/Library/Caches. Linux : ~/.cache.
    Jamais un /tmp partagé."""
    override = os.environ.get("SONA_CACHE_DIR")
    if override:
        return Path(override)
    if _POSIX and sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "Sona"
    if _POSIX:
        return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "sona"
    return Path(tempfile.gettempdir()) / "sona-cache"


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = field(default_factory=lambda: int(_env("PORT", "8765")))
    cache_dir: Path = field(default_factory=lambda: default_cache_dir())
    ttl_s: int = 2 * 3600
    max_cache_bytes: int = 2 * 1024**3
    purge_interval_s: int = 600
    max_duration_s: int = 4 * 3600
    peaks_buckets: int = 1600
    # Analyses/téléchargements simultanés (au-delà, YouTube finit par répondre 429).
    workers: int = field(default_factory=lambda: int(_env("WORKERS", "3")))
    # Conversions ffmpeg simultanées (CPU).
    encoders: int = field(default_factory=lambda: int(_env("ENCODERS", "2")))
    # Mode développement (Vite sur :5173) : autorise cette origine en écriture. Jamais par défaut.
    dev: bool = field(default_factory=lambda: _env("DEV", "0") == "1")
    # Jeton secret posé par l'application de bureau ; vide = routes d'enregistrement natif absentes.
    desktop_token: str = field(default_factory=lambda: _env("DESKTOP_TOKEN", ""), repr=False)
    sponsorblock: bool = field(default_factory=lambda: _env("SPONSORBLOCK", "1") != "0")


settings = Settings()
