"""Réglages de l'application (surchargeables par variables d'environnement MUSIC_*)."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(f"MUSIC_{name}", default)


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = field(default_factory=lambda: int(_env("PORT", "8765")))
    cache_dir: Path = field(
        default_factory=lambda: Path(_env("CACHE_DIR", str(Path(tempfile.gettempdir()) / "music-cache")))
    )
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
    sponsorblock: bool = field(default_factory=lambda: _env("SPONSORBLOCK", "1") != "0")


settings = Settings()
