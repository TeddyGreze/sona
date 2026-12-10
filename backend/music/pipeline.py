"""Orchestration : d'une URL à une piste prête à éditer, puis d'une sélection à un fichier tagué.

Chaque étape publie l'état complet de la tâche : un abonné qui arrive en retard
reçoit tout de suite un instantané cohérent.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import audio, extract, formats, smart, tags
from .config import Settings
from .jobs import Job
from .titles import Meta, suggest_meta
from .validation import InvalidInput, sanitize_filename, validate_range

PROGRESS_MIN_INTERVAL_S = 0.1


@dataclass
class Track:
    url: str
    dir: Path
    status: str = "resolving"   # resolving → downloading → processing → ready | playlist | error
    preview: dict[str, Any] | None = None
    info: dict[str, Any] | None = None
    meta: Meta = field(default_factory=Meta)
    progress: float = 0.0
    source: Path | None = None
    probe: audio.Probe | None = None
    peaks: list[float] = field(default_factory=list)
    suggestions: list[smart.Suggestion] = field(default_factory=list)
    entries: list[dict[str, Any]] = field(default_factory=list)
    playlist_url: str | None = None
    error: str | None = None

    @property
    def cover_path(self) -> Path:
        return self.dir / "cover.jpg"

    @property
    def cover_source_path(self) -> Path:
        return self.dir / "cover.src"

    def public(self) -> dict[str, Any]:
        info = self.info or {}
        state: dict[str, Any] = {
            "status": self.status,
            "progress": round(self.progress, 3),
            "error": self.error,
            "preview": self.preview,
        }
        if self.status == "playlist":
            state.update(title=info.get("title") or "Playlist", entries=self.entries)
            return state
        if self.info:
            state.update(
                title=info.get("title") or "",
                uploader=info.get("uploader") or info.get("channel") or "",
                webpageUrl=info.get("webpage_url") or self.url,
                extractor=info.get("extractor_key") or "",
                thumbnail=info.get("thumbnail"),
                duration=info.get("duration"),
                meta={"title": self.meta.title, "artist": self.meta.artist, "album": self.meta.album},
                playlistUrl=self.playlist_url,
                # YouTube impose parfois d'attendre la durée de sa publicité avant de servir le flux.
                waitUntil=info.get("available_at") if self.status == "downloading" else None,
            )
        if self.status == "ready" and self.probe:
            codec = self.probe.codec
            state.update(
                duration=self.probe.duration,
                source={"codec": codec, "bitrate": self.probe.bitrate, "sampleRate": self.probe.sample_rate},
                peaks=self.peaks,
                suggestions=[s.__dict__ for s in self.suggestions],
                hasCover=self.cover_path.exists(),
                formats=[
                    {
                        "id": f.id,
                        "label": f.label,
                        "ext": f.ext,
                        "lossless": f.lossless,
                        "note": formats.format_note(f.id, codec),
                        "default": formats.default_quality(f.id, codec),
                        "qualities": [{"id": q.id, "label": q.label} for q in formats.quality_options(f.id, codec)],
                    }
                    for f in formats.FORMATS.values()
                ],
            )
        return state


class _Throttle:
    def __init__(self, fn) -> None:
        self.fn, self.last = fn, 0.0

    def __call__(self, value: float) -> None:
        now = time.monotonic()
        if value >= 1.0 or now - self.last >= PROGRESS_MIN_INTERVAL_S:
            self.last = now
            self.fn(value)


def prepare_track(job: Job, settings: Settings) -> None:
    track: Track = job.payload
    publish = lambda final=False: job.publish(track.public(), final=final)  # noqa: E731
    pool = ThreadPoolExecutor(max_workers=3)
    try:
        preview_future = pool.submit(extract.quick_preview, track.url)
        analyze_future = pool.submit(extract.analyze, track.url)
        try:
            track.preview = preview_future.result(timeout=4)
            if track.preview and not analyze_future.done():
                publish()
        except Exception:  # l'aperçu est un bonus : jamais bloquant
            pass

        result = analyze_future.result()
        track.info = result.info
        if result.kind == "playlist":
            track.status, track.entries = "playlist", result.entries
            publish(final=True)
            return
        track.playlist_url = result.playlist_url
        track.meta = suggest_meta(result.info)
        track.status = "downloading"
        publish()

        cover_future = pool.submit(_store_cover, track)
        is_youtube = (result.info.get("extractor_key") or "").lower().startswith("youtube")
        sb_future = pool.submit(smart.fetch_sponsorblock, result.info["id"]) if (
            is_youtube and settings.sponsorblock and result.info.get("id")
        ) else None

        def on_progress(value: float) -> None:
            track.progress = value
            publish()

        source = extract.download(result.info, track.dir, _Throttle(on_progress))
        track.status, track.progress = "processing", 1.0
        publish()

        track.source = audio.ensure_audio_only(source)
        track.probe = audio.probe(track.source)
        peaks_future = pool.submit(audio.compute_peaks, track.source, settings.peaks_buckets, track.probe.duration)
        silences = audio.detect_silences(track.source)
        track.peaks = peaks_future.result()
        offtopic = sb_future.result() if sb_future else []
        track.suggestions = smart.build_suggestions(
            track.probe.duration, silences, result.info.get("chapters") or [], offtopic
        )
        cover_future.result()
        track.status = "ready"
        publish(final=True)
    except extract.SourceError as exc:
        _fail(job, track, str(exc))
    except InvalidInput as exc:
        _fail(job, track, str(exc))
    except audio.AudioError as exc:
        _fail(job, track, str(exc))
    except Exception as exc:  # dernier filet : jamais de trace brute côté utilisateur
        _fail(job, track, extract.friendly_error(exc))
    finally:
        pool.shutdown(wait=False)


def _fail(job: Job, track: Track, message: str) -> None:
    track.status, track.error = "error", message
    job.publish(track.public(), final=True)


def _store_cover(track: Track) -> None:
    raw = extract.fetch_cover(track.info or {})
    if not raw:
        return
    preview = tags.prepare_cover(raw, square=False)
    if preview:
        track.cover_source_path.write_bytes(raw)
        track.cover_path.write_bytes(preview)


@dataclass
class ExportRequest:
    start: float
    end: float
    fmt: str
    quality: str
    meta: Meta
    fade_in: float = 0.0
    fade_out: float = 0.0
    include_cover: bool = True
    square_cover: bool = True


@dataclass
class Export:
    track: Track
    request: ExportRequest
    dir: Path
    status: str = "encoding"   # encoding → done | error
    progress: float = 0.0
    file: Path | None = None
    error: str | None = None

    def public(self) -> dict[str, Any]:
        state: dict[str, Any] = {"status": self.status, "progress": round(self.progress, 3), "error": self.error}
        if self.file and self.status == "done":
            state.update(filename=self.file.name, size=self.file.stat().st_size)
        return state


def validate_export(track: Track, req: ExportRequest) -> ExportRequest:
    if track.status != "ready" or not track.probe or not track.source:
        raise InvalidInput("La piste n'est pas encore prête.")
    req.start, req.end = validate_range(req.start, req.end, track.probe.duration)
    if req.fmt not in formats.FORMATS:
        raise InvalidInput("Format de sortie inconnu.")
    if not formats.find_quality(req.fmt, req.quality, track.probe.codec):
        raise InvalidInput("Qualité indisponible pour ce format.")
    audio.build_export_args(track.source, Path("x"), _spec(req), track.probe.codec)  # valide les fondus
    return req


def _spec(req: ExportRequest) -> audio.ExportSpec:
    return audio.ExportSpec(req.start, req.end, req.fmt, req.quality, req.fade_in, req.fade_out)


def output_name(meta: Meta, ext: str) -> str:
    base = " - ".join(p for p in (meta.artist.strip(), meta.title.strip()) if p) or "audio"
    return f"{sanitize_filename(base)}.{ext}"


def run_export(job: Job) -> None:
    export: Export = job.payload
    req, track = export.request, export.track
    assert track.source is not None
    try:
        export.dir.mkdir(parents=True, exist_ok=True)
        dst = export.dir / output_name(req.meta, formats.FORMATS[req.fmt].ext)

        def on_progress(value: float) -> None:
            export.progress = value * 0.95
            job.publish(export.public())

        audio.export(track.source, dst, _spec(req), _Throttle(on_progress))
        cover = None
        if req.include_cover and track.cover_source_path.exists():
            cover = tags.prepare_cover(track.cover_source_path.read_bytes(), square=req.square_cover)
        tags.write_tags(dst, req.fmt, req.meta, cover)
        export.file, export.status, export.progress = dst, "done", 1.0
        job.publish(export.public(), final=True)
    except (audio.AudioError, InvalidInput) as exc:
        export.status, export.error = "error", str(exc)
        job.publish(export.public(), final=True)
    except Exception:
        export.status, export.error = "error", "L'export a échoué de façon inattendue."
        job.publish(export.public(), final=True)
