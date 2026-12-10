"""Suggestions de points de coupe : SponsorBlock, chapitres, silences."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import httpx

from . import netguard

SPONSORBLOCK_API = "https://sponsor.ajay.app/api/skipSegments/{prefix}"
EDGE_S = 1.0          # un segment qui commence/finit à moins d'1 s d'un bord « touche » ce bord
MIN_SILENCE_S = 0.3
MAX_CHAPTERS = 12
_NON_MUSIC_RE = re.compile(
    r"\b(intro|outro|g[ée]n[ée]rique|credits?|cr[ée]dits|ending|skit|prologue|epilogue|[ée]pilogue|teaser|dialogue)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Suggestion:
    kind: str    # sponsorblock | music | silence | chapter
    label: str
    start: float
    end: float


def fetch_sponsorblock(video_id: str, timeout: float = 4.0) -> list[tuple[float, float]]:
    """Segments « music_offtopic » d'une vidéo YouTube.

    Utilise la recherche par préfixe de hash : SponsorBlock ne reçoit jamais l'ID exact.
    """
    prefix = hashlib.sha256(video_id.encode()).hexdigest()[:4]
    try:
        res = netguard.get(
            SPONSORBLOCK_API.format(prefix=prefix),
            params={"categories": json.dumps(["music_offtopic"])},
            timeout=timeout,
        )
        if res.status_code != 200:
            return []
        for video in res.json():
            if video.get("videoID") == video_id:
                return sorted(
                    (float(s["segment"][0]), float(s["segment"][1]))
                    for s in video.get("segments", [])
                    if s.get("category") == "music_offtopic"
                )
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return []
    return []


def _trim_from_edges(duration: float, segments: Iterable[tuple[float, float]], edge: float) -> tuple[float, float] | None:
    start, end = 0.0, duration
    for s, e in segments:
        if s <= edge and e > start:
            start = e
        if e >= duration - edge and s < end:
            end = s
    if (start, end) == (0.0, duration) or end - start <= 1:
        return None
    return start, end


def build_suggestions(
    duration: float,
    silences: Sequence[tuple[float, float]] = (),
    chapters: Sequence[dict] = (),
    offtopic: Sequence[tuple[float, float]] = (),
) -> list[Suggestion]:
    out: list[Suggestion] = []

    sb = _trim_from_edges(duration, offtopic, EDGE_S)
    if sb:
        out.append(Suggestion("sponsorblock", "Musique seule · SponsorBlock", *sb))

    clean_chapters = [
        c for c in chapters
        if isinstance(c.get("start_time"), (int, float)) and isinstance(c.get("end_time"), (int, float))
    ]
    non_music = [(c["start_time"], c["end_time"]) for c in clean_chapters if _NON_MUSIC_RE.search(c.get("title", ""))]
    music = _trim_from_edges(duration, non_music, EDGE_S)
    if music:
        out.append(Suggestion("music", "Sans intro ni outro · chapitres", *music))

    long_silences = [(s, e) for s, e in silences if e - s >= MIN_SILENCE_S]
    sil = _trim_from_edges(duration, long_silences, 0.05)
    if sil:
        out.append(Suggestion("silence", "Sans les silences", *sil))

    for c in clean_chapters[:MAX_CHAPTERS]:
        out.append(Suggestion("chapter", c.get("title") or "Chapitre", float(c["start_time"]), float(c["end_time"])))
    return out
