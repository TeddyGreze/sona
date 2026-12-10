"""Données de l'utilisateur hors du dépôt : `%LOCALAPPDATA%\\Sona` (config.json, cookies.txt).

Le contenu des cookies ne quitte jamais ce module : l'API n'en expose qu'un résumé
(nombre, domaines, expiration), et yt-dlp en reçoit une copie en mémoire.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import threading
import time
from collections import Counter
from dataclasses import asdict, dataclass, fields, replace
from http.cookiejar import LoadError, MozillaCookieJar
from pathlib import Path
from typing import Any

from .validation import InvalidInput

MAX_COOKIES_BYTES = 1024 * 1024
COOKIE_MODES = ("none", "firefox", "file")
COOKIE_USAGES = ("needed", "always")
_POSIX = os.name != "nt"


def _private(path: Path, mode: int) -> None:
    """macOS/Linux : réservé au propriétaire. Windows : %LOCALAPPDATA% l'est déjà (ACL du profil)."""
    if _POSIX:
        os.chmod(path, mode)


def _local_appdata() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")


def prepare_data_dir() -> Path:
    """Dossier de données à utiliser. Au premier lancement sous Windows, l'ancien `%LOCALAPPDATA%\\Musique`
    (nom d'avant Sona) est renommé en `Sona` : un déplacement, pour ne pas laisser de seconde copie des cookies.
    Si le renommage échoue (fichier ouvert ailleurs…), l'ancien dossier reste utilisé tel quel."""
    root = default_data_dir()
    if os.environ.get("SONA_DATA_DIR") or sys.platform != "win32":
        return root
    old = _local_appdata() / "Musique"
    if root.exists() or not old.is_dir():
        return root
    try:
        old.rename(root)
    except OSError:
        return old
    return root


def default_data_dir() -> Path:
    override = os.environ.get("SONA_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return _local_appdata() / "Sona"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Sona"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "sona"


@dataclass(frozen=True)
class ServerConfig:
    cookies_mode: str = "none"      # none | firefox | file
    cookies_usage: str = "needed"   # needed (second essai si restreint) | always
    itunes: bool = True
    deezer: bool = True
    lrclib: bool = True
    acoustid_key: str = ""


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _private(path.parent, 0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)
    _private(path, 0o600)


class UserData:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or prepare_data_dir()
        self._lock = threading.Lock()

    @property
    def config_path(self) -> Path:
        return self.root / "config.json"

    @property
    def cookies_path(self) -> Path:
        return self.root / "cookies.txt"

    # ── Config ──
    def config(self) -> ServerConfig:
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            known = {f.name for f in fields(ServerConfig)}
            cfg = ServerConfig(**{k: v for k, v in raw.items() if k in known})
            _validate(cfg)
            return cfg
        except (OSError, ValueError, TypeError, InvalidInput):
            return ServerConfig()

    def update(self, **changes: Any) -> ServerConfig:
        with self._lock:
            cfg = replace(self.config(), **changes)
            _validate(cfg)
            _write_atomic(self.config_path, json.dumps(asdict(cfg), indent=2, ensure_ascii=False))
            return cfg

    # ── Cookies ──
    def import_cookies(self, content: str) -> dict[str, Any]:
        if not content or len(content.encode("utf-8", errors="ignore")) > MAX_COOKIES_BYTES:
            raise InvalidInput("Ce fichier n'est pas un cookies.txt valide (vide ou trop volumineux).")
        jar = _parse(content)
        if not len(jar):
            raise InvalidInput("Aucun cookie trouvé : exportez-les au format Netscape (cookies.txt).")
        with self._lock:
            _write_atomic(self.cookies_path, content)
        return _summary(jar)

    def cookies_summary(self) -> dict[str, Any] | None:
        try:
            return _summary(_parse(self.cookies_path.read_text(encoding="utf-8")))
        except (OSError, InvalidInput):
            return None

    def cookie_stream(self) -> io.StringIO | None:
        """Copie en mémoire pour yt-dlp, qui réécrit sa source de cookies en fin de session."""
        try:
            return io.StringIO(self.cookies_path.read_text(encoding="utf-8"))
        except OSError:
            return None

    def delete_cookies(self) -> None:
        with self._lock:
            self.cookies_path.unlink(missing_ok=True)


def _validate(cfg: ServerConfig) -> None:
    if cfg.cookies_mode not in COOKIE_MODES or cfg.cookies_usage not in COOKIE_USAGES:
        raise InvalidInput("Réglage inconnu.")
    if cfg.acoustid_key and not re.fullmatch(r"[A-Za-z0-9]{6,64}", cfg.acoustid_key):
        raise InvalidInput("Clé AcoustID invalide : elle ne contient que des lettres et des chiffres.")
    if not all(isinstance(v, bool) for v in (cfg.itunes, cfg.deezer, cfg.lrclib)):
        raise InvalidInput("Réglage inconnu.")


def _parse(content: str) -> MozillaCookieJar:
    first = next((line for line in content.splitlines() if line.strip()), "")
    if not first.startswith(("# Netscape HTTP Cookie File", "# HTTP Cookie File")):
        raise InvalidInput("Ce fichier n'est pas au format cookies.txt (Netscape).")
    fd, tmp = tempfile.mkstemp(suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        jar = MozillaCookieJar(tmp)
        jar.load(ignore_discard=True, ignore_expires=True)
        return jar
    except (LoadError, OSError) as exc:
        raise InvalidInput("Ce fichier cookies.txt est illisible.") from exc
    finally:
        os.unlink(tmp)


def _summary(jar: MozillaCookieJar) -> dict[str, Any]:
    domains = Counter(c.domain.lstrip(".").removeprefix("www.") for c in jar)
    expiries = [c.expires for c in jar if c.expires]
    latest = max(expiries) if expiries else None
    return {
        "count": len(jar),
        "domains": [d for d, _ in domains.most_common()],
        "expires": latest,
        "expired": latest is not None and latest < time.time(),
    }
