"""Validation stricte de tout ce qui vient du navigateur."""

from __future__ import annotations

import ipaddress
import math
import re
import unicodedata
from urllib.parse import urlsplit

MAX_URL_LENGTH = 2048
MAX_FILENAME_LENGTH = 150
MIN_SELECTION_S = 0.1
# Tolérance d'arrondi entre la durée affichée par le lecteur et celle du fichier.
END_TOLERANCE_S = 0.25

_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_FORBIDDEN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_HOST_RE = re.compile(r"^[a-z0-9.-]+$", re.IGNORECASE)


class InvalidInput(ValueError):
    """Entrée utilisateur refusée ; le message est affichable tel quel."""


def normalize_url(raw: str) -> str:
    """Nettoie une URL collée et refuse tout ce qui n'est pas un lien web public."""
    url = (raw or "").strip()
    if not url:
        raise InvalidInput("Collez un lien pour commencer.")
    if len(url) > MAX_URL_LENGTH:
        raise InvalidInput("Ce lien est anormalement long.")
    if any(c.isspace() for c in url):
        raise InvalidInput("Ce texte ne ressemble pas à un lien.")
    if "://" not in url:
        if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.IGNORECASE) and not re.match(
            r"^[^/:]+:\d+", url
        ):
            raise InvalidInput("Seuls les liens web (http ou https) sont acceptés.")
        url = "https://" + url

    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https"):
        raise InvalidInput("Seuls les liens web (http ou https) sont acceptés.")

    host = (parts.hostname or "").lower()
    if not host:
        raise InvalidInput("Ce texte ne ressemble pas à un lien.")
    if _is_private_host(host):
        raise InvalidInput("Les adresses locales ou privées ne sont pas autorisées.")
    if not _is_ip(host) and ("." not in host or not _HOST_RE.match(host)):
        raise InvalidInput("Ce texte ne ressemble pas à un lien.")
    return url


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _is_private_host(host: str) -> bool:
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return not ip.is_global


def sanitize_filename(name: str) -> str:
    """Produit un nom de fichier valide sous Windows, macOS et Linux."""
    text = unicodedata.normalize("NFC", name or "")
    # Caractères invisibles ou de direction (U+202E, largeur nulle, BOM…) : ils permettent de faire
    # passer « gpj.exe » pour « exe.jpg » à l'affichage.
    text = "".join(c for c in text if unicodedata.category(c) not in ("Cf", "Cc", "Co", "Cs"))
    text = _FORBIDDEN_CHARS.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    if len(text) > MAX_FILENAME_LENGTH:
        text = text[:MAX_FILENAME_LENGTH].rstrip(" .")
    if not text or not any(c.isalnum() for c in text):
        return "audio"
    if text.split(".")[0].upper() in _RESERVED_NAMES:
        text = f"{text}_"
    return text


def validate_range(start: float, end: float, duration: float) -> tuple[float, float]:
    """Vérifie une sélection [start, end] dans une piste de `duration` secondes."""
    values = (start, end, duration)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
        raise InvalidInput("Les points de coupe sont invalides.")
    if start < 0:
        raise InvalidInput("Le début ne peut pas être négatif.")
    if end > duration + END_TOLERANCE_S:
        raise InvalidInput("La fin dépasse la durée du morceau.")
    end = min(end, duration)
    if end - start < MIN_SELECTION_S:
        raise InvalidInput("La fin doit être après le début.")
    return start, end
