"""Paroles via LRCLIB : synchronisées seulement si la durée exportée correspond (±3 s), sinon texte simple."""

from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

from .metadata import Http, title_similarity

SYNC_TOLERANCE_S = 3.0
_TIME = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_META = re.compile(r"^\[[a-z]+:.*\]$", re.IGNORECASE)


@dataclass(frozen=True)
class Lyrics:
    plain: str
    synced: str | None
    duration: float | None = None
    instrumental: bool = False


def _clean(text: str | None) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def parse_lrc(text: str) -> list[tuple[int, str]]:
    """Lignes LRC → [(millisecondes, texte)], triées ; les balises d'en-tête ([ar:…]) sont ignorées."""
    entries: list[tuple[int, str]] = []
    for line in _clean(text).split("\n"):
        stamps = list(_TIME.finditer(line))
        if not stamps:
            continue
        lyric = _TIME.sub("", line).strip()
        for m in stamps:
            minutes, seconds, frac = int(m.group(1)), int(m.group(2)), m.group(3) or "0"
            ms = int(frac.ljust(3, "0")[:3])
            entries.append(((minutes * 60 + seconds) * 1000 + ms, lyric))
    entries.sort(key=lambda e: e[0])
    return entries


def strip_timestamps(text: str) -> str:
    lines = []
    for line in _clean(text).split("\n"):
        if _META.match(line.strip()) and not _TIME.match(line.strip()):
            continue
        lines.append(_TIME.sub("", line).strip())
    # Une seule occurrence par ligne répétée via plusieurs horodatages.
    return "\n".join(lines).strip()


def choose(lyr: Lyrics, export_duration: float) -> Lyrics:
    """Garde la synchro seulement si le fichier exporté correspond à la version des paroles."""
    plain = _clean(lyr.plain) or (strip_timestamps(lyr.synced) if lyr.synced else "")
    synced = lyr.synced
    if synced and (lyr.duration is None or abs(lyr.duration - export_duration) > SYNC_TOLERANCE_S):
        synced = None
    return Lyrics(plain=plain, synced=_clean(synced) or None, duration=lyr.duration, instrumental=lyr.instrumental)


def _stamp(ms: int) -> str:
    return f"[{ms // 60000:02d}:{ms // 1000 % 60:02d}.{ms % 1000 // 10:02d}]"


def lrc_document(synced: str, title: str, artist: str, album: str, duration: float | None) -> str:
    header = [f"[ti:{title}]", f"[ar:{artist}]"]
    if album:
        header.append(f"[al:{album}]")
    if duration:
        total = int(round(duration))
        header.append(f"[length:{total // 60:02d}:{total % 60:02d}]")
    body = [f"{_stamp(ms)}{text}" for ms, text in parse_lrc(synced)]
    return "\n".join(header + body) + "\n"


def _from_record(r: dict) -> Lyrics:
    return Lyrics(
        plain=r.get("plainLyrics") or "",
        synced=r.get("syncedLyrics") or None,
        duration=float(r["duration"]) if r.get("duration") else None,
        instrumental=bool(r.get("instrumental")),
    )


def fetch(http: Http, artist: str, title: str, album: str, duration: float) -> Lyrics | None:
    if not title or not artist:
        return None
    params = {"artist_name": artist, "track_name": title, "duration": int(round(duration))}
    if album:
        params["album_name"] = album
    try:
        exact = http.get_json("https://lrclib.net/api/get", params)
        if isinstance(exact, dict) and (exact.get("plainLyrics") or exact.get("syncedLyrics") or exact.get("instrumental")):
            return _from_record(exact)
        results = http.get_json("https://lrclib.net/api/search", {"artist_name": artist, "track_name": title}) or []
    except (httpx.HTTPError, ValueError):
        return None
    candidates = [r for r in results if isinstance(r, dict) and (r.get("plainLyrics") or r.get("syncedLyrics"))]
    candidates = [r for r in candidates if title_similarity(r.get("trackName", ""), title) >= 0.8]
    if not candidates:
        return None
    best = min(candidates, key=lambda r: abs(float(r.get("duration") or 0) - duration))
    return _from_record(best)
