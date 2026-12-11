"""Analyse de liens et téléchargement de la meilleure piste audio via yt-dlp (en bibliothèque)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

import httpx
import yt_dlp
from yt_dlp.utils import DownloadCancelled, DownloadError, ExtractorError

from . import binaries, netguard
from .cancel import CancelToken, Cancelled
from .config import settings
from .validation import InvalidInput, normalize_url

MAX_PLAYLIST_ENTRIES = 200
MAX_THUMBNAIL_BYTES = 15 * 1024 * 1024
# Plafond de téléchargement : un flux sans fin (radio en lien direct) ne remplit jamais le disque.
MAX_DOWNLOAD_BYTES = 2 * 1024**3
TOO_LARGE_MESSAGE = "Ce contenu est trop volumineux (plus de 2 Go) : s'agit-il d'un flux en direct ?"


class TooLarge(DownloadCancelled):
    """Téléchargement interrompu : plafond de taille dépassé.

    Hérite de DownloadCancelled, que yt-dlp laisse toujours remonter sans l'envelopper.
    """

# Toute connexion de yt-dlp vers une adresse locale ou privée est refusée (anti-SSRF).
netguard.install_ytdlp_guard()
# Les Mix YouTube sont sans fin : yt-dlp paginerait jusqu'à la limite (≈13 s pour 200).
MIX_MAX_ENTRIES = 25


class SourceError(Exception):
    """Erreur côté source, avec un message lisible par l'utilisateur.

    `auth` : le contenu demande une session (limite d'âge, connexion, membres…) ; des cookies peuvent aider.
    """

    def __init__(self, message: str, auth: bool = False) -> None:
        super().__init__(message)
        self.auth = auth


_AUTH_HINTS = (
    "confirm your age", "age-restricted", "inappropriate for some users", "not a bot", "login required",
    "logged-in", "logged in", "log in", "sign in", "members-only", "join this channel", "use --cookies",
)


def needs_auth(exc: BaseException) -> bool:
    text = str(exc).lower()
    return any(h in text for h in _AUTH_HINTS)


def _source_error(exc: BaseException) -> SourceError:
    return SourceError(friendly_error(exc), auth=needs_auth(exc))


def cookie_options(store: Any) -> dict[str, Any] | None:
    """Options yt-dlp pour les cookies configurés, ou None s'il n'y en a pas."""
    cfg = store.config()
    if cfg.cookies_mode == "firefox":
        return {"cookiesfrombrowser": ("firefox",)}
    if cfg.cookies_mode == "file":
        stream = store.cookie_stream()
        return {"cookiefile": stream} if stream else None
    return None


@dataclass
class AnalyzeResult:
    kind: str                       # "track" | "playlist"
    info: dict[str, Any]
    entries: list[dict[str, Any]] = field(default_factory=list)
    playlist_url: str | None = None
    is_mix: bool = False


class _SilentLogger:
    def debug(self, msg: str) -> None: ...
    def info(self, msg: str) -> None: ...
    def warning(self, msg: str) -> None: ...
    def error(self, msg: str) -> None: ...


def _options(**extra: Any) -> dict[str, Any]:
    runtime = binaries.js_runtime()
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": _SilentLogger(),
        "socket_timeout": 20,
        "retries": 3,
        "fragment_retries": 3,
        "concurrent_fragment_downloads": 4,
        "noplaylist": True,
        "extract_flat": "in_playlist",
        "playlistend": MAX_PLAYLIST_ENTRIES,
        # Jamais de vidéo si une piste audio seule existe.
        "format": "bestaudio/best",
        # Les manifestes HLS ne servent à rien pour l'audio : on gagne ~0,5 s par analyse.
        "extractor_args": {"youtube": {"skip": ["hls", "translated_subs"]}},
    }
    if runtime:
        name, path = runtime
        opts["js_runtimes"] = {name: {"path": path}}
    ffmpeg = binaries.find("ffmpeg")
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    opts.update(extra)
    return opts


_ERROR_RULES: list[tuple[tuple[str, ...], str]] = [
    (("adresse locale ou privée",), netguard.BLOCKED_MESSAGE),
    (("could not find firefox", "firefox cookies database", "failed to decrypt", "could not copy chrome cookie"),
     "Impossible de lire les cookies de Firefox : vérifiez qu'il est installé et connecté, ou importez un cookies.txt."),
    (("private video", "is private", "this video is private"), "Cette vidéo est privée."),
    (("confirm you’re not a bot", "confirm you're not a bot"),
     "YouTube demande une vérification anti-robot. Réessayez dans un moment ou mettez yt-dlp à jour."),
    (("confirm your age", "age-restricted", "inappropriate for some users"),
     "Ce contenu est soumis à une limite d'âge et nécessite une connexion."),
    (("members-only", "join this channel"), "Ce contenu est réservé aux membres de la chaîne."),
    (("available in your country", "geo restricted", "geo-restricted", "blocked it in your country"),
     "Ce contenu n'est pas disponible dans votre pays."),
    (("video unavailable", "video is unavailable", "has been removed", "no longer available", "does not exist", "http error 404",
      "not found", "account associated with this video has been terminated"),
     "Ce contenu n'existe plus ou a été supprimé."),
    (("unsupported url",), "Ce site n'est pas pris en charge."),
    # Avant les règles « connexion » : le site répond, mais refuse (le réseau de l'utilisateur n'y est pour rien).
    (("http error 429", "too many requests"), "Le site reçoit trop de demandes de votre part : réessayez dans un moment."),
    (("http error 403", "403: forbidden"),
     "Le site a refusé l'accès à ce lien. Réessayez plus tard, ou importez vos cookies s'il demande une connexion."),
    (("live event will begin", "premieres in", "is_upcoming"), "Ce direct n'a pas encore commencé."),
    (("requested format is not available", "no video formats found", "no formats"),
     "Aucune piste audio n'est disponible pour ce lien."),
    (("login required", "logged-in", "logged in", "log in", "sign in", "cookies", "rate-limit", "rate limit", "requested content is not available"),
     "Ce contenu nécessite une connexion au site."),
    (("unable to download webpage", "getaddrinfo", "timed out", "connection", "network is unreachable",
      "temporary failure in name resolution", "ssl"),
     "Impossible de joindre le site. Vérifiez votre connexion Internet."),
]


def friendly_error(exc: BaseException) -> str:
    text = str(exc).lower()
    for needles, message in _ERROR_RULES:
        if any(n in text for n in needles):
            return message
    return "Impossible de récupérer ce lien. Vérifiez qu'il est public, ou mettez yt-dlp à jour."


def is_mix(list_id: str | None) -> bool:
    """Mix automatique YouTube (« RD… »), à l'exception des albums YouTube Music (« RDCLAK… »)."""
    return bool(list_id) and list_id.startswith("RD") and not list_id.startswith("RDCLAK")


def _list_id(url: str) -> str | None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if "youtube.com" in host or "youtu.be" in host:
        return parse_qs(parts.query).get("list", [None])[0]
    return None


def _playlist_hint(url: str) -> str | None:
    """Lien à analyser pour voir la playlist d'une vidéo ouverte depuis une playlist."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    list_id = _list_id(url)
    if not list_id or not ("v" in parse_qs(parts.query) or "youtu.be" in host):
        return None
    # YouTube refuse /playlist?list=RD… (« unviewable ») : un Mix se lit depuis l'URL watch.
    return url if is_mix(list_id) else f"https://www.youtube.com/playlist?list={list_id}"


def _small_thumbnail(thumbs: list[dict[str, Any]]) -> str | None:
    """Miniature d'environ 320-480 px : assez nette pour une liste, bien plus légère que la plus grande."""
    sized = sorted((t for t in thumbs if t.get("url") and t.get("width")), key=lambda t: t["width"])
    for t in sized:
        if t["width"] >= 320:
            return t["url"]
    return (thumbs[-1].get("url") if thumbs else None) or None


def _entry(e: dict[str, Any]) -> dict[str, Any]:
    thumbs = e.get("thumbnails") or []
    url = e.get("url") or e.get("webpage_url") or ""
    if url and not url.startswith("http") and e.get("ie_key") == "Youtube":
        url = f"https://www.youtube.com/watch?v={e.get('id')}"
    return {
        "id": e.get("id"),
        "title": e.get("title") or "Sans titre",
        "url": url,
        "duration": e.get("duration"),
        "uploader": e.get("channel") or e.get("uploader") or "",
        "thumbnail": _small_thumbnail(thumbs) or e.get("thumbnail") or None,
    }


_OEMBED = {
    ("youtube.com", "youtu.be"): "https://www.youtube.com/oembed?format=json&url={url}",
    ("soundcloud.com",): "https://soundcloud.com/oembed?format=json&url={url}",
    ("vimeo.com",): "https://vimeo.com/api/oembed.json?url={url}",
    ("tiktok.com",): "https://www.tiktok.com/oembed?url={url}",
}


def oembed_endpoint(url: str) -> str | None:
    host = (urlsplit(url).hostname or "").lower()
    for domains, template in _OEMBED.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            if host.startswith("music.youtube.com"):
                url = url.replace("music.youtube.com", "www.youtube.com", 1)
            return template.format(url=quote(url, safe=""))
    return None


def quick_preview(url: str, timeout: float = 3.0) -> dict[str, Any] | None:
    """Titre, auteur et miniature en quelques centaines de ms (oEmbed), avant l'analyse complète."""
    endpoint = oembed_endpoint(url)
    if not endpoint:
        return None
    try:
        data = netguard.get(endpoint, timeout=timeout).json()
    except (httpx.HTTPError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("title"):
        return None
    return {
        "title": data.get("title"),
        "uploader": data.get("author_name") or "",
        "thumbnail": data.get("thumbnail_url"),
    }


def analyze(raw_url: str, as_playlist: bool = False, cookies: dict[str, Any] | None = None) -> AnalyzeResult:
    url = normalize_url(raw_url)
    mix = is_mix(_list_id(url))
    extra: dict[str, Any] = dict(cookies or {})
    if as_playlist:
        extra["noplaylist"] = False
        if mix:
            extra["playlistend"] = MIX_MAX_ENTRIES
    try:
        with yt_dlp.YoutubeDL(_options(**extra)) as ydl:
            info = ydl.extract_info(url, download=False)
    except (DownloadError, ExtractorError) as exc:
        raise _source_error(exc) from exc
    if not info:
        raise SourceError("Ce lien ne contient rien à télécharger.")

    if info.get("_type") == "playlist":
        entries = [_entry(e) for e in (info.get("entries") or []) if e]
        entries = [e for e in entries if e["url"]]
        if not entries:
            raise SourceError("Cette playlist est vide ou privée.")
        return AnalyzeResult("playlist", info, entries, is_mix=mix)

    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise SourceError("Les directs ne sont pas pris en charge : attendez la fin de la diffusion.")
    duration = info.get("duration") or 0
    if duration > settings.max_duration_s:
        raise SourceError("Ce contenu dépasse 4 heures : trop long pour être traité ici.")
    return AnalyzeResult("track", info, playlist_url=_playlist_hint(url))


def _progress_hook(
    on_progress: Callable[[float], None] | None, token: CancelToken | None, max_bytes: int = MAX_DOWNLOAD_BYTES
) -> Callable[[dict[str, Any]], None]:
    def hook(d: dict[str, Any]) -> None:
        if token and token.cancelled:
            raise DownloadCancelled("annulé par l'utilisateur")
        if (d.get("downloaded_bytes") or 0) > max_bytes:
            raise TooLarge()
        if d.get("status") != "downloading" or on_progress is None:
            return
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if total:
            on_progress(min(d.get("downloaded_bytes", 0) / total, 1.0))
        elif d.get("fragment_count"):
            on_progress(min((d.get("fragment_index") or 0) / d["fragment_count"], 1.0))

    return hook


def download(
    info: dict[str, Any],
    dest_dir: Path,
    on_progress: Callable[[float], None] | None = None,
    token: CancelToken | None = None,
    cookies: dict[str, Any] | None = None,
) -> Path:
    """Télécharge la meilleure piste audio dans `dest_dir/source.<ext>`."""
    opts = _options(
        **(cookies or {}),
        outtmpl={"default": str(dest_dir / "source.%(ext)s")},
        progress_hooks=[_progress_hook(on_progress, token)],
        max_filesize=MAX_DOWNLOAD_BYTES,
        paths={"home": str(dest_dir), "temp": str(dest_dir)},
        overwrites=True,
    )
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.process_ie_result(copy.deepcopy(info), download=True)
    except TooLarge as exc:
        for partial in dest_dir.glob("source.*"):
            partial.unlink(missing_ok=True)
        raise SourceError(TOO_LARGE_MESSAGE) from exc
    except DownloadCancelled as exc:
        raise Cancelled() from exc
    except (DownloadError, ExtractorError) as exc:
        if token and token.cancelled:
            raise Cancelled() from exc
        raise _source_error(exc) from exc

    files = [p for p in dest_dir.glob("source.*") if not p.name.endswith((".part", ".ytdl"))]
    if not files:
        raise SourceError("Le téléchargement n'a produit aucun fichier.")
    return max(files, key=lambda p: p.stat().st_size)


def search(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Meilleurs résultats YouTube pour une recherche texte (métadonnées seules, rien n'est téléchargé)."""
    try:
        with yt_dlp.YoutubeDL(_options(noplaylist=False, playlistend=limit)) as ydl:
            info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
    except (DownloadError, ExtractorError) as exc:
        raise _source_error(exc) from exc
    entries = [_entry(e) for e in (info or {}).get("entries") or [] if e]
    return [e for e in entries if e["url"]][:limit]


def fetch_cover(info: dict[str, Any], timeout: float = 8.0) -> bytes | None:
    """Meilleure miniature disponible (les plus grandes d'abord)."""
    thumbs = [t.get("url") for t in reversed(info.get("thumbnails") or []) if t.get("url")]
    candidates = [info.get("thumbnail"), *thumbs]
    seen: set[str] = set()
    # Les URL de miniatures viennent de la page analysée : garde réseau et taille plafonnée.
    with netguard.client(timeout=timeout, follow_redirects=True) as client:
        for url in candidates:
            if not url or url in seen:
                continue
            seen.add(url)
            try:
                normalize_url(url)
                got = netguard.fetch_bytes(client, url, MAX_THUMBNAIL_BYTES)
            except (InvalidInput, httpx.HTTPError):
                continue
            if got and got[1].startswith("image/"):
                return got[0]
    return None
