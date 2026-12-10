"""Pochettes HD des correspondances (Apple Music, Deezer, Cover Art Archive), servies en local.

Passer par le serveur sert trois buts : l'aperçu et l'extraction de couleur restent sur la même
origine, l'export réutilise exactement l'image affichée, et seuls des hôtes connus sont contactés.
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .metadata import Http
from .tags import prepare_cover

ALLOWED_SUFFIXES = ("mzstatic.com", "dzcdn.net", "coverartarchive.org", "archive.org")
MAX_COVER_BYTES = 15 * 1024 * 1024


class CoverRefused(ValueError):
    """URL de pochette hors des sources autorisées."""


def is_allowed(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.username or parts.password or not host:
        return False
    return any(host == s or host.endswith("." + s) for s in ALLOWED_SUFFIXES)


class CoverStore:
    def __init__(self, root: Path, http: Http) -> None:
        self.root = root
        self.http = http
        self._lock = threading.Lock()

    def _path(self, url: str) -> Path:
        return self.root / f"{hashlib.sha256(url.encode()).hexdigest()[:32]}.jpg"

    def get(self, url: str) -> bytes | None:
        """JPEG ≤ 1200 px prêt à afficher et à intégrer, ou None si l'image est introuvable."""
        if not is_allowed(url):
            raise CoverRefused("Source de pochette non autorisée.")
        path = self._path(url)
        if path.exists():
            return path.read_bytes()
        try:
            # Chaque redirection doit rester sur un hôte autorisé (Cover Art Archive → archive.org).
            raw = self.http.get_bytes(url, MAX_COVER_BYTES, allow=is_allowed)
        except httpx.HTTPError:
            return None
        data = prepare_cover(raw or b"", square=False)
        if not data:
            return None
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return data
