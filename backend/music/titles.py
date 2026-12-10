"""Propose un titre et un artiste propres à partir des métadonnées brutes de yt-dlp."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Meta:
    title: str = ""
    artist: str = ""
    album: str = ""
    year: str = ""
    track: int | None = None
    track_total: int | None = None
    disc: int | None = None
    genre: str = ""
    isrc: str = ""


# Mots qui, seuls ou combinés dans des parenthèses/crochets, signalent du bruit.
_NOISE_WORDS = (
    r"official|officiel(?:le)?|music|musical|video|vid[ée]o|audio|clip|lyrics?|lyric|paroles|"
    r"visuali[sz]er|hd|hq|4k|8k|1080p|720p|mv|m/v|full|version|explicit|"
    r"color\s*coded|with|en|the"
)
_BRACKETS = r"\(([^()]*)\)|\[([^\[\]]*)\]|【([^【】]*)】"
_BRACKET_RE = re.compile(_BRACKETS)
_NOISE_ONLY_RE = re.compile(rf"^\s*(?:(?:{_NOISE_WORDS})[\s\-–/&]*)+$", re.IGNORECASE)
_TRAILING_NOISE_RE = re.compile(
    r"\s+(?:4k|8k|hd|hq|1080p|720p|official\s+(?:music\s+)?video)\s*$", re.IGNORECASE
)
# « | Lyrics », « | Universal », etc. : tout ce qui suit une barre verticale est du bruit.
_PIPE_RE = re.compile(r"\s*[|｜].*$")
_UPLOADER_SUFFIX_RE = re.compile(
    r"(?:\s*-\s*topic|vevo|\s+official(?:\s+channel)?|\s+officiel|\s+music|\s*tv)$", re.IGNORECASE
)
_DASH_SPLIT_RE = re.compile(r"\s+[-–—~]\s+")
_QUOTES = "\"'“”«»‘’"


def clean_title(raw: str) -> str:
    """Retire les mentions parasites (« Official Video », « [Clip Officiel] », « 4K »…)."""
    text = _PIPE_RE.sub("", raw or "").strip()

    def drop_noise(match: re.Match[str]) -> str:
        inner = next(g for g in match.groups() if g is not None)
        return "" if _NOISE_ONLY_RE.match(inner) else match.group(0)

    previous = None
    while previous != text:
        previous = text
        text = _BRACKET_RE.sub(drop_noise, text)
        text = _TRAILING_NOISE_RE.sub("", text)
    text = re.sub(r"\s{2,}", " ", text).strip(" -–—")
    return _unquote(text)


def _unquote(text: str) -> str:
    if len(text) >= 2 and text[0] in _QUOTES and text[-1] in _QUOTES:
        return text[1:-1].strip()
    return text


def clean_uploader(raw: str) -> str:
    text = (raw or "").strip()
    previous = None
    while previous != text:
        previous = text
        text = _UPLOADER_SUFFIX_RE.sub("", text).strip()
    return text


def suggest_meta(info: dict) -> Meta:
    """Titre/artiste/album suggérés, éditables ensuite par l'utilisateur."""
    album = (info.get("album") or "").strip()
    track = (info.get("track") or "").strip()
    artists = info.get("artists")
    artist = ", ".join(artists) if isinstance(artists, list) and artists else (info.get("artist") or "")
    artist = artist.strip()
    if track and artist:
        return Meta(clean_title(track), artist, album)

    title = clean_title(info.get("title") or "")
    uploader = clean_uploader(info.get("artist") or info.get("uploader") or info.get("channel") or "")

    parts = _DASH_SPLIT_RE.split(title, maxsplit=1)
    if len(parts) == 2 and parts[0] and parts[1]:
        return Meta(_unquote(parts[1].strip()), _unquote(parts[0].strip()), album)
    return Meta(track or title, artist or uploader, album)
