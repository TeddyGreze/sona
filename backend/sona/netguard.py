"""Garde réseau : aucune connexion sortante vers une adresse locale, privée ou réservée (anti-SSRF).

Deux niveaux :
- yt-dlp : la vérification porte sur l'adresse réellement connectée (socket.getpeername), à chaque
  connexion, redirections comprises ; pas de fenêtre de DNS rebinding.
- httpx (miniatures, pochettes, API de métadonnées) : chaque requête de la chaîne de redirection est
  vérifiée par résolution DNS avant envoi. Fenêtre théorique restante entre résolution et connexion.

Limite connue : le moteur libcurl (curl_cffi), utilisé par yt-dlp pour quelques sites en
« impersonation », résout lui-même ses adresses et échappe à cette garde.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx

BLOCKED_MESSAGE = "Ce lien mène vers une adresse locale ou privée : accès refusé."


class BlockedAddress(OSError):
    """Connexion refusée vers une adresse non publique."""

    def __init__(self, detail: str = "") -> None:
        super().__init__(f"{BLOCKED_MESSAGE} {detail}".strip())


def is_public_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def check_host(host: str, port: int | None = None) -> None:
    """Lève BlockedAddress si `host` est (ou résout vers) une adresse non publique."""
    host = host.strip("[]")
    try:
        ipaddress.ip_address(host.split("%", 1)[0])
        literal = True
    except ValueError:
        literal = False
    if literal:
        if not is_public_ip(host):
            raise BlockedAddress(host)
        return
    infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    for info in infos:
        if not is_public_ip(info[4][0]):
            raise BlockedAddress(host)


def check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BlockedAddress(parts.scheme or "")
    check_host(parts.hostname, parts.port)


def guard_socket(sock: socket.socket) -> socket.socket:
    peer = sock.getpeername()[0]
    if not is_public_ip(peer):
        sock.close()
        raise BlockedAddress(peer)
    return sock


def install_ytdlp_guard() -> None:
    """Enveloppe la création des connexions des deux moteurs HTTP de yt-dlp.

    - moteur « urllib » : yt-dlp/networking/_urllib.create_connection (assigné à chaque connexion) ;
    - moteur « requests » (préféré) : urllib3.util.connection.create_connection.

    Appliquée au module réellement chargé (copie embarquée ou mise à jour), sans jamais envelopper deux fois.
    """
    for module in _ytdlp_connection_modules():
        original = module.create_connection
        if getattr(original, "_sona_guard", False):
            continue

        def guarded(*args: Any, _original: Callable[..., socket.socket] = original, **kwargs: Any) -> socket.socket:
            return guard_socket(_original(*args, **kwargs))

        guarded._sona_guard = True  # type: ignore[attr-defined]
        guarded.__wrapped__ = original  # type: ignore[attr-defined]
        module.create_connection = guarded


def _ytdlp_connection_modules() -> list[Any]:
    from yt_dlp.networking import _urllib

    modules: list[Any] = [_urllib]
    try:
        import urllib3.util.connection

        modules.append(urllib3.util.connection)
    except ImportError:  # pragma: no cover - requests/urllib3 absents
        pass
    return modules


def ytdlp_guard_active() -> bool:
    """La garde est-elle en place sur les moteurs de la copie de yt-dlp chargée ?"""
    try:
        return all(getattr(m.create_connection, "_sona_guard", False) for m in _ytdlp_connection_modules())
    except (ImportError, AttributeError):
        return False


def _default_transport() -> httpx.BaseTransport | None:
    """Transport httpx par défaut (remplaçable dans les tests)."""
    return None


def client(allow: Callable[[str], bool] | None = None, **kwargs: Any) -> httpx.Client:
    """Client httpx qui vérifie chaque requête, redirections comprises.

    `allow` : filtre supplémentaire sur l'URL de chaque étape (ex. hôtes de pochettes autorisés).
    """

    def hook(request: httpx.Request) -> None:
        url = str(request.url)
        if allow is not None and not allow(url):
            raise httpx.ConnectError("Redirection vers une source non autorisée.", request=request)
        try:
            check_url(url)
        except BlockedAddress as exc:
            raise httpx.ConnectError(str(exc), request=request) from exc
        except OSError as exc:  # résolution impossible : la requête échouerait de toute façon
            raise httpx.ConnectError(str(exc), request=request) from exc

    if "transport" not in kwargs or kwargs["transport"] is None:
        kwargs["transport"] = _default_transport()
    hooks = kwargs.pop("event_hooks", {}) or {}
    hooks = {**hooks, "request": [hook, *hooks.get("request", [])]}
    return httpx.Client(event_hooks=hooks, **kwargs)


def get(url: str, **kwargs: Any) -> httpx.Response:
    timeout = kwargs.pop("timeout", 8.0)
    follow = kwargs.pop("follow_redirects", True)
    with client(timeout=timeout, follow_redirects=follow) as c:
        return c.get(url, **kwargs)


def fetch_bytes(c: httpx.Client, url: str, max_bytes: int) -> tuple[bytes, str] | None:
    """Télécharge au plus `max_bytes` ; None si la réponse est absente, en erreur ou trop grosse."""
    with c.stream("GET", url) as res:
        if res.status_code != 200:
            return None
        declared = res.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            return None
        data = bytearray()
        for chunk in res.iter_bytes():
            data += chunk
            if len(data) > max_bytes:
                return None
        return bytes(data), res.headers.get("content-type", "")
