"""Formats de sortie et options de qualité honnêtes."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Quality:
    id: str
    label: str
    args: tuple[str, ...]


@dataclass(frozen=True)
class FormatSpec:
    id: str
    ext: str
    label: str
    lossless: bool
    # Codecs source (noms ffprobe) recopiables tels quels dans ce conteneur.
    copy_codecs: frozenset[str] = field(default_factory=frozenset)
    qualities: tuple[Quality, ...] = ()
    default: str = ""


ORIGINAL = "original"

FORMATS: dict[str, FormatSpec] = {
    f.id: f
    for f in (
        FormatSpec(
            "mp3", "mp3", "MP3", False, frozenset({"mp3"}),
            (
                Quality("320", "320 kb/s", ("-c:a", "libmp3lame", "-b:a", "320k")),
                Quality("v0", "VBR V0 (~245 kb/s)", ("-c:a", "libmp3lame", "-q:a", "0")),
                Quality("256", "256 kb/s", ("-c:a", "libmp3lame", "-b:a", "256k")),
                Quality("192", "192 kb/s", ("-c:a", "libmp3lame", "-b:a", "192k")),
                Quality("128", "128 kb/s", ("-c:a", "libmp3lame", "-b:a", "128k")),
            ),
            default="v0",
        ),
        FormatSpec(
            "m4a", "m4a", "M4A (AAC)", False, frozenset({"aac"}),
            (
                Quality("256", "256 kb/s", ("-c:a", "aac", "-b:a", "256k")),
                Quality("192", "192 kb/s", ("-c:a", "aac", "-b:a", "192k")),
                Quality("128", "128 kb/s", ("-c:a", "aac", "-b:a", "128k")),
            ),
            default="256",
        ),
        FormatSpec(
            "opus", "opus", "Opus", False, frozenset({"opus"}),
            (
                Quality("160", "160 kb/s", ("-c:a", "libopus", "-b:a", "160k")),
                Quality("128", "128 kb/s", ("-c:a", "libopus", "-b:a", "128k")),
                Quality("96", "96 kb/s", ("-c:a", "libopus", "-b:a", "96k")),
            ),
            default="160",
        ),
        FormatSpec(
            "ogg", "ogg", "Ogg Vorbis", False, frozenset({"vorbis"}),
            (
                Quality("q6", "Qualité 6 (~192 kb/s)", ("-c:a", "libvorbis", "-q:a", "6")),
                Quality("q4", "Qualité 4 (~128 kb/s)", ("-c:a", "libvorbis", "-q:a", "4")),
            ),
            default="q6",
        ),
        FormatSpec(
            "flac", "flac", "FLAC", True, frozenset({"flac"}),
            (Quality("lossless", "Sans perte", ("-c:a", "flac", "-compression_level", "8", "-sample_fmt", "s16")),),
            default="lossless",
        ),
        FormatSpec(
            "wav", "wav", "WAV", True, frozenset(),
            (Quality("lossless", "Sans perte (PCM 16 bits)", ("-c:a", "pcm_s16le")),),
            default="lossless",
        ),
    )
}

LOSSY_SOURCE_NOTE = (
    "La source est déjà compressée : ce format n'apporte aucun gain de qualité, "
    "seulement un fichier plus lourd. Utile pour l'édition audio."
)


def can_copy(fmt: str, source_codec: str) -> bool:
    spec = FORMATS.get(fmt)
    return bool(spec) and source_codec in spec.copy_codecs


def quality_options(fmt: str, source_codec: str) -> list[Quality]:
    spec = FORMATS[fmt]
    options = list(spec.qualities)
    if can_copy(fmt, source_codec):
        options.insert(0, Quality(ORIGINAL, "Original, sans ré-encodage", ("-c:a", "copy")))
    return options


def default_quality(fmt: str, source_codec: str) -> str:
    return ORIGINAL if can_copy(fmt, source_codec) else FORMATS[fmt].default


def format_note(fmt: str, source_codec: str) -> str:
    lossless_sources = {"flac", "alac", "pcm_s16le", "pcm_s24le", "pcm_f32le", "wavpack"}
    if FORMATS[fmt].lossless and source_codec not in lossless_sources:
        return LOSSY_SOURCE_NOTE
    return ""


def find_quality(fmt: str, quality: str, source_codec: str) -> Quality | None:
    return next((q for q in quality_options(fmt, source_codec) if q.id == quality), None)
