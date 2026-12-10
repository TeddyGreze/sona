"""Vraies métadonnées : iTunes et Deezer (rapides, sans clé), AcoustID/MusicBrainz (empreinte, avec clé).

Toutes les requêtes portent un User-Agent explicite et générique (aucune donnée personnelle), sont
espacées par hôte (MusicBrainz : 1 req/s) et mises en cache : une file de 20 pistes ne déclenche ni
blocage ni limite de débit.
"""

from __future__ import annotations

import difflib
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, replace
from importlib.metadata import PackageNotFoundError, version
from typing import Any
from urllib.parse import urlsplit

import httpx

from . import netguard

try:
    _VERSION = version("music")
except PackageNotFoundError:  # pragma: no cover
    _VERSION = "0"
USER_AGENT = f"Musique/{_VERSION} (application locale de bureau)"

# Intervalle minimal entre deux appels, par hôte (secondes).
DEFAULT_INTERVALS = {
    "musicbrainz.org": 1.1,
    "api.acoustid.org": 0.35,
    "lrclib.net": 0.25,
    "itunes.apple.com": 1.0,
    "api.deezer.com": 0.15,
    "coverartarchive.org": 0.5,
}
COVER_SIZE = 1200
SOURCE_LABELS = {"itunes": "Apple Music", "deezer": "Deezer", "musicbrainz": "MusicBrainz"}
_SOURCE_PRIORITY = {"itunes": 0, "deezer": 1, "musicbrainz": 2}


class RateLimiter:
    def __init__(self, interval: float) -> None:
        self.interval = interval
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self._next - now
            self._next = max(now, self._next) + self.interval
        if delay > 0:
            time.sleep(delay)


class Http:
    """Client partagé : User-Agent, espacement par hôte, cache LRU des réponses JSON."""

    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        min_intervals: dict[str, float] | None = None,
        cache_size: int = 256,
        timeout: float = 8.0,
    ) -> None:
        self.client = netguard.client(
            transport=transport, timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
        self._transport = transport
        self._timeout = timeout
        intervals = DEFAULT_INTERVALS if min_intervals is None else min_intervals
        self._limiters = {host: RateLimiter(v) for host, v in intervals.items()}
        self._cache: OrderedDict[str, Any] = OrderedDict()
        self._cache_size = cache_size
        self._lock = threading.Lock()

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        key = str(httpx.URL(url, params=params))
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        limiter = self._limiters.get(urlsplit(url).hostname or "")
        if limiter:
            limiter.wait()
        res = self.client.get(url, params=params)
        if res.status_code == 404:
            data = None
        else:
            res.raise_for_status()
            data = res.json()
        with self._lock:
            self._cache[key] = data
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        return data

    def post_json(self, url: str, data: dict[str, Any]) -> Any:
        limiter = self._limiters.get(urlsplit(url).hostname or "")
        if limiter:
            limiter.wait()
        res = self.client.post(url, data=data)
        try:
            return res.json()
        except ValueError:
            res.raise_for_status()
            raise

    def get_bytes(self, url: str, max_bytes: int, allow=None) -> bytes | None:
        """Image ou fichier plafonné à `max_bytes` ; `allow` filtre chaque étape de redirection."""
        limiter = self._limiters.get(urlsplit(url).hostname or "")
        if limiter:
            limiter.wait()
        with netguard.client(
            allow=allow, transport=self._transport, timeout=self._timeout, follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        ) as c:
            got = netguard.fetch_bytes(c, url, max_bytes)
        return got[0] if got else None


class LookupFailed(Exception):
    """Recherche impossible, avec un message lisible."""


@dataclass(frozen=True)
class Candidate:
    source: str
    id: str
    title: str
    artist: str
    album: str = ""
    year: str = ""
    track: int | None = None
    track_total: int | None = None
    disc: int | None = None
    genre: str = ""
    isrc: str = ""
    duration: float | None = None
    cover: str | None = None
    score: float = 0.0
    confidence: str = "weak"   # sure | likely | weak

    def public(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "sourceLabel": SOURCE_LABELS.get(self.source, self.source),
            "id": self.id,
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "year": self.year,
            "track": self.track,
            "trackTotal": self.track_total,
            "disc": self.disc,
            "genre": self.genre,
            "isrc": self.isrc,
            "duration": self.duration,
            "cover": self.cover,
            "score": round(self.score, 3),
            "confidence": self.confidence,
        }


# ───────────────────────────── Score ─────────────────────────────

_BRACKETS = re.compile(r"[\(\[][^\)\]]*[\)\]]")
_FEAT = re.compile(r"\b(feat\.?|ft\.?|featuring|with)\b.*$", re.IGNORECASE)
_ARTIST_SPLIT = re.compile(r"\s*(?:,|&|/|\bx\b|\band\b|\bet\b|\bfeat\.?|\bft\.?|\bfeaturing\b|\bwith\b)\s*", re.IGNORECASE)


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^\w]+", " ", text).strip()


def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def title_similarity(a: str, b: str) -> float:
    full = _ratio(_fold(a), _fold(b))
    core_a = _fold(_FEAT.sub("", _BRACKETS.sub("", a)))
    core_b = _fold(_FEAT.sub("", _BRACKETS.sub("", b)))
    return max(full, _ratio(core_a, core_b))


def artist_similarity(a: str, b: str) -> float:
    names_a = {_fold(x) for x in _ARTIST_SPLIT.split(a or "") if x.strip()}
    names_b = {_fold(x) for x in _ARTIST_SPLIT.split(b or "") if x.strip()}
    if not names_a or not names_b:
        return 0.0
    if names_a & names_b:
        return 1.0
    return max(_ratio(x, y) for x in names_a for y in names_b)


def score_candidate(c: Candidate, title: str, artist: str, duration: float | None) -> Candidate:
    t = title_similarity(c.title, title)
    a = artist_similarity(c.artist, artist) if artist else 0.5
    if duration and c.duration:
        diff = abs(c.duration - duration)
        d = 1.0 if diff <= 2 else max(0.0, 1 - (diff - 2) / 18)
        score = 0.5 * t + 0.3 * a + 0.2 * d
    else:
        diff = None
        score = 0.625 * t + 0.375 * a
    if t >= 0.9 and a >= 0.8 and (diff is None or diff <= 4) and score >= 0.85:
        confidence = "sure"
    elif score >= 0.65 and t >= 0.7 and a >= 0.6:
        confidence = "likely"
    else:
        confidence = "weak"
    return replace(c, score=score, confidence=confidence)


# ───────────────────────────── Sources ─────────────────────────────


def _int(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def itunes_search(http: Http, term: str, country: str = "FR", limit: int = 10) -> list[Candidate]:
    data = http.get_json(
        "https://itunes.apple.com/search",
        {"term": term, "entity": "song", "media": "music", "limit": limit, "country": country},
    ) or {}
    out = []
    for r in data.get("results", []):
        art = r.get("artworkUrl100") or ""
        out.append(Candidate(
            source="itunes",
            id=str(r.get("trackId", "")),
            title=r.get("trackName", ""),
            artist=r.get("artistName", ""),
            album=r.get("collectionName", ""),
            year=(r.get("releaseDate") or "")[:4],
            track=_int(r.get("trackNumber")),
            track_total=_int(r.get("trackCount")),
            disc=_int(r.get("discNumber")),
            genre=r.get("primaryGenreName", ""),
            duration=(r["trackTimeMillis"] / 1000) if r.get("trackTimeMillis") else None,
            cover=re.sub(r"/\d+x\d+bb\.(jpg|png)$", f"/{COVER_SIZE}x{COVER_SIZE}bb.jpg", art) if art else None,
        ))
    return out


def deezer_search(http: Http, term: str, limit: int = 8) -> list[Candidate]:
    data = http.get_json("https://api.deezer.com/search", {"q": term, "limit": limit}) or {}
    out = []
    for r in data.get("data", []) or []:
        album = r.get("album") or {}
        out.append(Candidate(
            source="deezer",
            id=str(r.get("id", "")),
            title=r.get("title", ""),
            artist=(r.get("artist") or {}).get("name", ""),
            album=album.get("title", ""),
            duration=float(r["duration"]) if r.get("duration") else None,
            cover=album.get("cover_xl") or album.get("cover_big"),
        ))
    return out


def deezer_details(http: Http, c: Candidate) -> Candidate:
    """Numéro de piste, disque, ISRC et date (un appel de plus, seulement pour le candidat retenu)."""
    try:
        t = http.get_json(f"https://api.deezer.com/track/{c.id}") or {}
    except httpx.HTTPError:
        return c
    return replace(
        c,
        isrc=t.get("isrc") or c.isrc,
        track=_int(t.get("track_position")) or c.track,
        disc=_int(t.get("disk_number")) or c.disc,
        year=(t.get("release_date") or "")[:4] or c.year,
    )


def build_term(title: str, artist: str) -> str:
    return re.sub(r"\s+", " ", f"{artist} {_FEAT.sub('', _BRACKETS.sub('', title))}").strip()


def find_matches(
    http: Http,
    title: str,
    artist: str,
    duration: float | None,
    sources: tuple[str, ...] = ("itunes", "deezer"),
    query: str | None = None,
    limit: int = 5,
) -> list[Candidate]:
    term = query or build_term(title, artist)
    if not term:
        return []
    found: list[Candidate] = []
    for source, fn in (("itunes", itunes_search), ("deezer", deezer_search)):
        if source not in sources:
            continue
        try:
            found += fn(http, term)
        except (httpx.HTTPError, ValueError):
            continue  # une source en panne n'empêche pas l'autre
    # Recherche libre : on compare au texte saisi plutôt qu'aux métadonnées d'origine.
    ref_title, ref_artist = (title, artist) if not query else (query, "")
    scored = [score_candidate(c, ref_title, ref_artist, duration) for c in found]
    scored.sort(key=lambda c: (-round(c.score, 2), _SOURCE_PRIORITY.get(c.source, 9)))
    unique: list[Candidate] = []
    seen: set[tuple[str, str, str]] = set()
    for c in scored:
        key = (_fold(c.title), _fold(c.artist), _fold(c.album))
        if key in seen:
            continue
        seen.add(key)
        unique.append(c)
    top = unique[:limit]
    return [deezer_details(http, c) if c.source == "deezer" and i == 0 else c for i, c in enumerate(top)]


# ───────────────────────────── Empreinte audio ─────────────────────────────


def acoustid_matches(
    http: Http,
    fingerprint: str,
    duration: float,
    key: str,
    title: str = "",
    artist: str = "",
    limit: int = 5,
) -> list[Candidate]:
    """Identifie un enregistrement par son empreinte (AcoustID), puis complète l'année (MusicBrainz)."""
    try:
        data = http.post_json(
            "https://api.acoustid.org/v2/lookup",
            {"client": key, "meta": "recordings releasegroups", "duration": int(duration), "fingerprint": fingerprint},
        )
    except (httpx.HTTPError, ValueError) as exc:
        raise LookupFailed("AcoustID ne répond pas. Réessayez plus tard.") from exc
    if not isinstance(data, dict) or data.get("status") != "ok":
        message = ((data or {}).get("error") or {}).get("message", "") if isinstance(data, dict) else ""
        if "key" in message.lower():
            raise LookupFailed("La clé AcoustID est refusée : vérifiez-la dans les réglages.")
        raise LookupFailed("AcoustID n'a pas pu identifier ce morceau.")

    found: list[Candidate] = []
    for result in data.get("results", []):
        match = float(result.get("score") or 0)
        for rec in result.get("recordings") or []:
            groups = rec.get("releasegroups") or []
            group = next((g for g in groups if g.get("type") == "Album"), groups[0] if groups else {})
            c = Candidate(
                source="musicbrainz",
                id=rec.get("id", ""),
                title=rec.get("title", ""),
                artist=", ".join(a.get("name", "") for a in rec.get("artists") or []),
                album=group.get("title", ""),
                duration=float(rec["duration"]) if rec.get("duration") else None,
                cover=f"https://coverartarchive.org/release-group/{group['id']}/front-{COVER_SIZE}" if group.get("id") else None,
            )
            if title or artist:
                c = score_candidate(c, title or c.title, artist or c.artist, duration)
            # L'empreinte prime : une correspondance acoustique forte est sûre même si les tags diffèrent.
            confidence = "sure" if match >= 0.9 else ("likely" if match >= 0.6 else "weak")
            found.append(replace(c, score=max(c.score, match), confidence=confidence, id=f"{c.id}|{group.get('id', '')}"))
    found.sort(key=lambda c: -c.score)
    top = found[:limit]
    if top:
        top[0] = _musicbrainz_year(http, top[0])
    return top


def _musicbrainz_year(http: Http, c: Candidate) -> Candidate:
    group_id = c.id.split("|", 1)[1] if "|" in c.id else ""
    if not group_id:
        return c
    try:
        rg = http.get_json(f"https://musicbrainz.org/ws/2/release-group/{group_id}", {"fmt": "json"}) or {}
    except httpx.HTTPError:
        return c
    return replace(c, year=(rg.get("first-release-date") or "")[:4] or c.year)
