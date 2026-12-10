"""Écriture des métadonnées et de la pochette dans le fichier exporté (mutagen)."""

from __future__ import annotations

import base64
import io
import warnings
from pathlib import Path

from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, ID3, SYLT, TALB, TCON, TDRC, TIT2, TPE1, TPOS, TRCK, TSRC, TXXX, USLT, ID3NoHeaderError
from mutagen.mp4 import MP4, AtomDataType, MP4Cover, MP4FreeForm
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE
from PIL import Image, UnidentifiedImageError

from . import loudness
from .lyrics import Lyrics, parse_lrc
from .titles import Meta

MAX_COVER_PX = 1200
# Images piégées (bombes de décompression) : refusées avant décodage au-delà de 40 Mpx.
MAX_SOURCE_PIXELS = 40_000_000
Image.MAX_IMAGE_PIXELS = MAX_SOURCE_PIXELS


def prepare_cover(image_bytes: bytes, square: bool) -> bytes | None:
    """Convertit n'importe quelle miniature en JPEG ≤ 1200 px, recadrée au centre si `square`."""
    if not image_bytes:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(image_bytes))  # lit seulement l'en-tête
            if img.width * img.height > MAX_SOURCE_PIXELS:
                return None
            img.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return None
    img = img.convert("RGB")
    if square:
        side = min(img.size)
        left = (img.width - side) // 2
        top = (img.height - side) // 2
        img = img.crop((left, top, left + side, top + side))
    if max(img.size) > MAX_COVER_PX:
        img.thumbnail((MAX_COVER_PX, MAX_COVER_PX), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=90, optimize=True)
    return out.getvalue()


def _track_text(n: int | None, total: int | None) -> str:
    if not n:
        return ""
    return f"{n}/{total}" if total else str(n)


def _id3_frames(tags: ID3, meta: Meta, cover: bytes | None, lyr: Lyrics | None = None) -> None:
    for key in ("TIT2", "TPE1", "TALB", "APIC", "TDRC", "TRCK", "TPOS", "TCON", "TSRC", "USLT", "SYLT"):
        tags.delall(key)
    for frame, value in (
        (TDRC, meta.year),
        (TRCK, _track_text(meta.track, meta.track_total)),
        (TPOS, str(meta.disc) if meta.disc else ""),
        (TCON, meta.genre),
        (TSRC, meta.isrc),
    ):
        if value:
            tags.add(frame(encoding=3, text=value))
    if lyr and lyr.plain:
        # USLT : texte propre, jamais d'horodatage (affiché tel quel par la plupart des lecteurs).
        tags.add(USLT(encoding=3, lang="und", desc="", text=lyr.plain))
    if lyr and lyr.synced:
        entries = [(text, ms) for ms, text in parse_lrc(lyr.synced)]
        if entries:
            tags.add(SYLT(encoding=3, lang="und", format=2, type=1, desc="", text=entries))
    if meta.title:
        tags.add(TIT2(encoding=3, text=meta.title))
    if meta.artist:
        tags.add(TPE1(encoding=3, text=meta.artist))
    if meta.album:
        tags.add(TALB(encoding=3, text=meta.album))
    if cover:
        tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover))


def _flac_picture(cover: bytes) -> Picture:
    img = Image.open(io.BytesIO(cover))
    pic = Picture()
    pic.type = 3
    pic.mime = "image/jpeg"
    pic.desc = "Cover"
    pic.width, pic.height = img.size
    pic.depth = 24
    pic.data = cover
    return pic


def _vorbis_comments(f: FLAC | OggOpus | OggVorbis, meta: Meta, lyr: Lyrics | None = None) -> None:
    values = {
        "title": meta.title,
        "artist": meta.artist,
        "album": meta.album,
        "date": meta.year,
        "tracknumber": str(meta.track) if meta.track else "",
        "tracktotal": str(meta.track_total) if meta.track_total else "",
        "discnumber": str(meta.disc) if meta.disc else "",
        "genre": meta.genre,
        "isrc": meta.isrc,
        # LYRICS : LRC synchronisé quand il correspond, sinon texte ; UNSYNCEDLYRICS : toujours le texte.
        "lyrics": (lyr.synced or lyr.plain) if lyr else "",
        "unsyncedlyrics": lyr.plain if lyr else "",
    }
    for key, value in values.items():
        if value:
            f[key] = value
        elif key in f:
            del f[key]


def write_tags(path: Path, fmt: str, meta: Meta, cover: bytes | None, lyrics: Lyrics | None = None) -> None:
    if fmt == "mp3":
        try:
            id3 = ID3(path)
        except ID3NoHeaderError:
            id3 = ID3()
        _id3_frames(id3, meta, cover, lyrics)
        id3.save(path, v2_version=3)
    elif fmt == "wav":
        wav = WAVE(path)
        if wav.tags is None:
            wav.add_tags()
        _id3_frames(wav.tags, meta, cover, lyrics)
        wav.save()
    elif fmt == "m4a":
        mp4 = MP4(path)
        if mp4.tags is None:
            mp4.add_tags()
        for key, value in (
            ("\xa9nam", meta.title),
            ("\xa9ART", meta.artist),
            ("\xa9alb", meta.album),
            ("\xa9day", meta.year),
            ("\xa9gen", meta.genre),
            # ©lyr : texte propre uniquement (Apple Music afficherait les [mm:ss.xx] en clair).
            ("\xa9lyr", lyrics.plain if lyrics else ""),
        ):
            if value:
                mp4.tags[key] = [value]
            else:
                mp4.tags.pop(key, None)
        if meta.track:
            mp4.tags["trkn"] = [(meta.track, meta.track_total or 0)]
        else:
            mp4.tags.pop("trkn", None)
        if meta.disc:
            mp4.tags["disk"] = [(meta.disc, 0)]
        else:
            mp4.tags.pop("disk", None)
        isrc_key = "----:com.apple.iTunes:ISRC"
        if meta.isrc:
            mp4.tags[isrc_key] = [MP4FreeForm(meta.isrc.encode())]
        else:
            mp4.tags.pop(isrc_key, None)
        if cover:
            mp4.tags["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
        else:
            mp4.tags.pop("covr", None)
        mp4.save()
    elif fmt == "flac":
        flac = FLAC(path)
        _vorbis_comments(flac, meta, lyrics)
        flac.clear_pictures()
        if cover:
            flac.add_picture(_flac_picture(cover))
        flac.save()
    elif fmt in ("opus", "ogg"):
        ogg = OggOpus(path) if fmt == "opus" else OggVorbis(path)
        _vorbis_comments(ogg, meta, lyrics)
        if cover:
            ogg["metadata_block_picture"] = [base64.b64encode(_flac_picture(cover).write()).decode("ascii")]
        elif "metadata_block_picture" in ogg:
            del ogg["metadata_block_picture"]
        ogg.save()
    else:
        raise ValueError(f"format inconnu : {fmt}")


def write_loudness(path: Path, fmt: str, measure: "loudness.Measure") -> bool:
    """Tags de volume homogène, sans toucher à l'audio. Renvoie False si le format n'en porte pas (WAV)."""
    gain = loudness.replaygain_gain(measure.integrated)
    rg_gain, rg_peak = loudness.format_gain(gain), loudness.format_peak(measure.true_peak)
    if fmt == "mp3":
        id3 = ID3(path)
        for desc in ("REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_TRACK_PEAK"):
            id3.delall(f"TXXX:{desc}")
        id3.delall("COMM:iTunNORM:eng")
        id3.add(TXXX(encoding=3, desc="REPLAYGAIN_TRACK_GAIN", text=rg_gain))
        id3.add(TXXX(encoding=3, desc="REPLAYGAIN_TRACK_PEAK", text=rg_peak))
        # Sound Check (Apple Music, iPhone) : COMM « iTunNORM », langue « eng », texte latin-1.
        id3.add(COMM(encoding=0, lang="eng", desc="iTunNORM", text=loudness.itunnorm(gain, measure.true_peak)))
        id3.save(path, v2_version=3)
        return True
    if fmt == "m4a":
        mp4 = MP4(path)
        if mp4.tags is None:
            mp4.add_tags()
        for key, value in (
            ("iTunNORM", loudness.itunnorm(gain, measure.true_peak)),
            ("replaygain_track_gain", rg_gain),
            ("replaygain_track_peak", rg_peak),
        ):
            mp4.tags[f"----:com.apple.iTunes:{key}"] = [MP4FreeForm(value.encode(), dataformat=AtomDataType.UTF8)]
        mp4.save()
        return True
    if fmt == "opus":
        ogg = OggOpus(path)
        # RFC 7845 : R128_TRACK_GAIN (référence -23 LUFS) ; les REPLAYGAIN_* n'ont pas cours en Opus.
        for key in ("REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_TRACK_PEAK"):
            if key in ogg:
                del ogg[key]
        ogg["R128_TRACK_GAIN"] = str(loudness.r128_gain(measure.integrated))
        ogg.save()
        return True
    if fmt in ("flac", "ogg"):
        f = FLAC(path) if fmt == "flac" else OggVorbis(path)
        f["REPLAYGAIN_TRACK_GAIN"] = rg_gain
        f["REPLAYGAIN_TRACK_PEAK"] = rg_peak
        f.save()
        return True
    return False  # WAV : presque aucun lecteur ne lit ces tags dans un WAV
