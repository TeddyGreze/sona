"""Orchestration : d'une URL à une piste prête à éditer, puis d'une sélection (ou d'un lot) à des fichiers tagués.

Chaque étape publie l'état complet de la tâche : un abonné qui arrive en retard
reçoit tout de suite un instantané cohérent.

Concurrence : `Runtime.download_slots` borne les analyses/téléchargements simultanés
(ménage YouTube, évite les 429), `Runtime.encode_slots` borne les ffmpeg lourds (CPU).
"""

from __future__ import annotations

import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from . import audio, extract, formats, loudness, lyrics, metadata, smart, tags
from .cancel import CancelToken, Cancelled
from .covers import CoverStore
from .config import Settings
from .events import recent_errors
from .jobs import Job
from .titles import Meta, suggest_meta
from .userdata import UserData
from .validation import InvalidInput, sanitize_filename, validate_range

PROGRESS_MIN_INTERVAL_S = 0.1


@dataclass
class Runtime:
    settings: Settings
    download_slots: threading.BoundedSemaphore
    encode_slots: threading.BoundedSemaphore
    userdata: UserData
    http: metadata.Http
    covers: CoverStore

    @classmethod
    def create(cls, settings: Settings, userdata: UserData | None = None) -> Runtime:
        http = metadata.Http()
        return cls(
            settings,
            threading.BoundedSemaphore(max(1, settings.workers)),
            threading.BoundedSemaphore(max(1, settings.encoders)),
            userdata or UserData(),
            http,
            CoverStore(settings.cache_dir / "covers", http),
        )


NO_COOKIES_HINT = " Ajoutez des cookies dans les réglages (roue dentée en haut à droite) pour y accéder."


class _Access:
    """Règle des cookies pour une piste : jamais, d'emblée (« toujours ») ou en second essai (« si nécessaire »)."""

    def __init__(self, rt: Runtime) -> None:
        self.rt = rt
        self.usage = rt.userdata.config().cookies_usage
        self.using = self.usage == "always" and self.options() is not None

    def options(self) -> dict[str, Any] | None:
        return extract.cookie_options(self.rt.userdata)

    def call(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs, cookies=self.options() if self.using else None)
        except extract.SourceError as exc:
            if not exc.auth or self.using:
                raise
            opts = self.options()
            if opts is None:
                raise extract.SourceError(str(exc) + NO_COOKIES_HINT, auth=True) from exc
            self.using = True
            return fn(*args, **kwargs, cookies=opts)


@dataclass
class Track:
    url: str
    dir: Path
    as_playlist: bool = False
    # queued → resolving → downloading → processing → ready | playlist | error | cancelled
    status: str = "queued"
    preview: dict[str, Any] | None = None
    info: dict[str, Any] | None = None
    meta: Meta = field(default_factory=Meta)
    progress: float = 0.0
    source: Path | None = None
    probe: audio.Probe | None = None
    peaks: list[float] = field(default_factory=list)
    suggestions: list[smart.Suggestion] = field(default_factory=list)
    entries: list[dict[str, Any]] = field(default_factory=list)
    is_mix: bool = False
    playlist_url: str | None = None
    error: str | None = None
    token: CancelToken = field(default_factory=CancelToken, repr=False)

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
            state.update(title=info.get("title") or "Playlist", entries=self.entries, isMix=self.is_mix)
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
    """Limite la fréquence des publications de progression (thread-safe)."""

    def __init__(self, fn) -> None:
        self.fn, self.last = fn, 0.0
        self.lock = threading.Lock()

    def __call__(self, value: float) -> None:
        now = time.monotonic()
        with self.lock:
            if value < 1.0 and now - self.last < PROGRESS_MIN_INTERVAL_S:
                return
            self.last = now
        self.fn(value)


def prepare_track(job: Job, rt: Runtime) -> None:
    track: Track = job.payload
    token = track.token
    publish = lambda final=False: job.publish(track.public(), final=final)  # noqa: E731
    pool = ThreadPoolExecutor(max_workers=3)
    try:
        # L'aperçu oEmbed est léger : hors file d'attente, il s'affiche même si la piste attend son tour.
        if not track.as_playlist:
            def on_preview(future) -> None:
                try:
                    track.preview = future.result()
                except Exception:  # l'aperçu est un bonus : jamais bloquant
                    return
                if track.preview and track.status in ("queued", "resolving"):
                    publish()

            pool.submit(extract.quick_preview, track.url).add_done_callback(on_preview)

        publish()
        token.wait_slot(rt.download_slots)
        try:
            track.status = "resolving"
            publish()
            access = _Access(rt)
            result = access.call(extract.analyze, track.url, as_playlist=track.as_playlist)
            token.check()
            track.info = result.info
            if result.kind == "playlist":
                track.status, track.entries, track.is_mix = "playlist", result.entries, result.is_mix
                publish(final=True)
                return
            track.playlist_url = result.playlist_url
            track.meta = suggest_meta(result.info)
            track.status = "downloading"
            publish()

            cover_future = pool.submit(_store_cover, track)
            is_youtube = (result.info.get("extractor_key") or "").lower().startswith("youtube")
            sb_future = pool.submit(smart.fetch_sponsorblock, result.info["id"]) if (
                is_youtube and rt.settings.sponsorblock and result.info.get("id")
            ) else None

            def on_progress(value: float) -> None:
                track.progress = value
                publish()

            source = access.call(extract.download, result.info, track.dir, _Throttle(on_progress), token=token)
        finally:
            rt.download_slots.release()

        track.status, track.progress = "processing", 1.0
        publish()
        token.wait_slot(rt.encode_slots)
        try:
            track.source = audio.ensure_audio_only(source, token=token)
            track.probe = audio.probe(track.source)
            peaks_future = pool.submit(
                audio.compute_peaks, track.source, rt.settings.peaks_buckets, track.probe.duration, token
            )
            silences = audio.detect_silences(track.source, token=token)
            track.peaks = peaks_future.result()
        finally:
            rt.encode_slots.release()
        offtopic = sb_future.result() if sb_future else []
        track.suggestions = smart.build_suggestions(
            track.probe.duration, silences, result.info.get("chapters") or [], offtopic
        )
        cover_future.result()
        token.check()
        track.status = "ready"
        publish(final=True)
    except Cancelled:
        track.status, track.error = "cancelled", None
        publish(final=True)
    except (extract.SourceError, InvalidInput, audio.AudioError) as exc:
        _fail(job, track, str(exc))
    except Exception as exc:  # dernier filet : jamais de trace brute côté utilisateur
        if token.cancelled:
            track.status = "cancelled"
            publish(final=True)
        else:
            _fail(job, track, extract.friendly_error(exc))
    finally:
        pool.shutdown(wait=False)


def _fail(job: Job, track: Track, message: str) -> None:
    track.status, track.error = "error", message
    recent_errors.record(track.url, message)
    job.publish(track.public(), final=True)


def _store_cover(track: Track) -> None:
    raw = extract.fetch_cover(track.info or {})
    if not raw:
        return
    preview = tags.prepare_cover(raw, square=False)
    if preview:
        track.cover_source_path.write_bytes(raw)
        track.cover_path.write_bytes(preview)


# ───────────────────────────── Export d'une piste ─────────────────────────────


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
    cover_url: str | None = None   # pochette HD d'une correspondance appliquée
    lyrics_mode: str = "off"       # off | embed | lrc
    loudness: str = "off"          # off | replaygain | normalize


@dataclass
class Export:
    track: Track
    request: ExportRequest
    dir: Path
    status: str = "encoding"   # encoding → done | error | cancelled
    progress: float = 0.0
    file: Path | None = None
    error: str | None = None
    lyrics: str = "none"           # synced | plain | none
    lrc: Path | None = None
    loudness: dict[str, Any] | None = None
    token: CancelToken = field(default_factory=CancelToken, repr=False)

    def public(self) -> dict[str, Any]:
        state: dict[str, Any] = {"status": self.status, "progress": round(self.progress, 3), "error": self.error}
        if self.file and self.status == "done":
            state.update(
                filename=self.file.name, size=self.file.stat().st_size, lyrics=self.lyrics, lrc=bool(self.lrc),
                loudness=self.loudness,
            )
        return state


def resolve_quality(fmt: str, requested: str, codec: str, fades: bool) -> str:
    """Qualité applicable à une piste : « original » seulement si le codec le permet et sans ré-encodage imposé
    (fondus, normalisation : passez `fades=True`)."""
    if formats.find_quality(fmt, requested, codec) and not (requested == formats.ORIGINAL and fades):
        return requested
    return formats.FORMATS[fmt].default


def validate_export(track: Track, req: ExportRequest) -> ExportRequest:
    if track.status != "ready" or not track.probe or not track.source:
        raise InvalidInput("La piste n'est pas encore prête.")
    req.start, req.end = validate_range(req.start, req.end, track.probe.duration)
    if req.fmt not in formats.FORMATS:
        raise InvalidInput("Format de sortie inconnu.")
    if not formats.find_quality(req.fmt, req.quality, track.probe.codec):
        raise InvalidInput("Qualité indisponible pour ce format.")
    if req.loudness == "normalize" and req.quality == formats.ORIGINAL:
        raise InvalidInput("La normalisation nécessite un ré-encodage : choisissez une autre qualité que « Original ».")
    audio.build_export_args(track.source, Path("x"), _spec(req), track.probe.codec)  # valide les fondus
    return req


def _spec(req: ExportRequest) -> audio.ExportSpec:
    return audio.ExportSpec(req.start, req.end, req.fmt, req.quality, req.fade_in, req.fade_out)


def output_name(meta: Meta, ext: str) -> str:
    base = " - ".join(p for p in (meta.artist.strip(), meta.title.strip()) if p) or "audio"
    return f"{sanitize_filename(base)}.{ext}"


def assign_names(metas: list[Meta], ext: str, numbered: bool) -> list[str]:
    """Noms de fichiers d'un lot : « Artiste - Titre.ext », doublons suffixés « (2) », ou numérotés dans l'ordre."""
    if numbered:
        width = max(2, len(str(len(metas))))
        return [f"{i:0{width}d} - {output_name(m, ext)}" for i, m in enumerate(metas, 1)]
    names: list[str] = []
    taken: set[str] = set()
    for meta in metas:
        name = output_name(meta, ext)
        stem = name[: -len(ext) - 1]
        n = 1
        while name.lower() in taken:  # Windows et macOS ignorent la casse
            n += 1
            name = f"{stem} ({n}).{ext}"
        taken.add(name.lower())
        names.append(name)
    return names


def _cover_for(track: Track, req: ExportRequest, rt: Runtime) -> bytes | None:
    if not req.include_cover:
        return None
    if req.cover_url:
        hd = rt.covers.get(req.cover_url)
        if hd:
            return hd
    if track.cover_source_path.exists():
        return tags.prepare_cover(track.cover_source_path.read_bytes(), square=req.square_cover)
    return None


def _lyrics_for(req: ExportRequest, rt: Runtime) -> lyrics.Lyrics | None:
    if req.lyrics_mode == "off" or not rt.userdata.config().lrclib or not (req.meta.title and req.meta.artist):
        return None
    found = lyrics.fetch(rt.http, req.meta.artist, req.meta.title, req.meta.album, req.end - req.start)
    if not found:
        return None
    chosen = lyrics.choose(found, req.end - req.start)
    return chosen if (chosen.plain or chosen.synced) else None


SILENT_NOTE = "Extrait silencieux : rien à mesurer, volume laissé tel quel."
SHORT_NOTE = "Extrait trop court (moins de 3 s) pour une mesure fiable : volume laissé tel quel."


def _normalized_spec(
    track: Track, spec: audio.ExportSpec, token: CancelToken
) -> tuple[audio.ExportSpec, dict[str, Any]]:
    """Passe 1 de loudnorm sur la sélection (fondus compris) ; repli sans normalisation si la mesure est invalide."""
    assert track.source is not None and track.probe is not None
    length = spec.end - spec.start
    if length < loudness.MIN_MEASURE_S:
        return spec, {"mode": "normalize", "applied": False, "note": SHORT_NOTE}
    measured = loudness.measure(track.source, spec.start, length, tuple(audio.fade_filters(spec)), token)
    if not measured or not measured.valid:
        return spec, {"mode": "normalize", "applied": False, "note": SILENT_NOTE}
    gain, limited = loudness.linear_gain(measured, loudness.true_peak_target(spec.fmt))
    # Gain purement linéaire : la dynamique du morceau est intacte (pas de compression).
    spec = replace(spec, extra_filters=(f"volume={gain:.2f}dB",))
    info: dict[str, Any] = {"mode": "normalize", "applied": True, "before": round(measured.integrated, 1), "gainDb": gain}
    if limited:
        info["limited"] = True
        info["note"] = "Crêtes préservées : le morceau reste un peu sous -14 LUFS plutôt que de voir sa dynamique compressée."
    return spec, info


def _replaygain(dst: Path, fmt: str, token: CancelToken) -> dict[str, Any]:
    if fmt == "wav":
        return {"mode": "replaygain", "applied": False, "note": "Non disponible en WAV : presque aucun lecteur ne lit ces tags."}
    if audio.probe(dst).duration < loudness.MIN_MEASURE_S:
        return {"mode": "replaygain", "applied": False, "note": SHORT_NOTE}
    measured = loudness.measure(dst, token=token)
    if not measured or not measured.valid:
        return {"mode": "replaygain", "applied": False, "note": SILENT_NOTE}
    tags.write_loudness(dst, fmt, measured)
    return {
        "mode": "replaygain",
        "applied": True,
        "lufs": round(measured.integrated, 1),
        "gainDb": round(loudness.replaygain_gain(measured.integrated), 2),
    }


def _encode(
    track: Track, req: ExportRequest, dst: Path, on_progress, token: CancelToken, rt: Runtime
) -> tuple[str, Path | None, dict[str, Any] | None]:
    """Encode, puis tague (pochette, paroles, volume). Renvoie (paroles, .lrc éventuel, info de volume)."""
    assert track.source is not None
    token.wait_slot(rt.encode_slots)
    loud: dict[str, Any] | None = None
    try:
        spec = _spec(req)
        if req.loudness == "normalize":
            spec, loud = _normalized_spec(track, spec, token)
        audio.export(track.source, dst, spec, on_progress, token)
        if loud and loud.get("applied"):
            check = loudness.measure(dst, token=token)
            if check and check.valid:
                loud["lufs"] = round(check.integrated, 1)
    finally:
        rt.encode_slots.release()
    lyr = _lyrics_for(req, rt)
    tags.write_tags(dst, req.fmt, req.meta, _cover_for(track, req, rt), lyr)
    if req.loudness == "replaygain":
        loud = _replaygain(dst, req.fmt, token)
    lrc = None
    if lyr and lyr.synced and req.lyrics_mode == "lrc":
        lrc = dst.with_suffix(".lrc")
        lrc.write_text(
            lyrics.lrc_document(lyr.synced, req.meta.title, req.meta.artist, req.meta.album, req.end - req.start),
            encoding="utf-8",
        )
    kind = "synced" if lyr and lyr.synced else ("plain" if lyr else "none")
    return kind, lrc, loud


def run_export(job: Job, rt: Runtime) -> None:
    export: Export = job.payload
    req, track = export.request, export.track
    try:
        export.dir.mkdir(parents=True, exist_ok=True)
        dst = export.dir / output_name(req.meta, formats.FORMATS[req.fmt].ext)

        def on_progress(value: float) -> None:
            export.progress = value * 0.95
            job.publish(export.public())

        export.lyrics, export.lrc, export.loudness = _encode(track, req, dst, _Throttle(on_progress), export.token, rt)
        export.file, export.status, export.progress = dst, "done", 1.0
        job.publish(export.public(), final=True)
    except Cancelled:
        export.status = "cancelled"
        job.publish(export.public(), final=True)
    except (audio.AudioError, InvalidInput) as exc:
        export.status, export.error = "error", str(exc)
        recent_errors.record(export.request.meta.title or "export", f"{exc} {getattr(exc, 'detail', '')}".strip())
        job.publish(export.public(), final=True)
    except Exception:
        export.status, export.error = "error", "L'export a échoué de façon inattendue."
        job.publish(export.public(), final=True)


# ───────────────────────────── Export d'un lot ─────────────────────────────


@dataclass
class BatchItem:
    track_id: str
    track: Track
    request: ExportRequest
    name: str
    status: str = "queued"   # queued → encoding → done | error | cancelled
    progress: float = 0.0
    error: str | None = None
    file: Path | None = None
    lrc: Path | None = None
    loudness: dict[str, Any] | None = None

    def public(self) -> dict[str, Any]:
        state: dict[str, Any] = {
            "trackId": self.track_id,
            "status": self.status,
            "progress": round(self.progress, 3),
            "error": self.error,
            "filename": self.name,
        }
        if self.file and self.status == "done":
            state["size"] = self.file.stat().st_size
            state["lrcName"] = self.lrc.name if self.lrc else None
            state["loudness"] = self.loudness
        return state


@dataclass
class Batch:
    items: list[BatchItem]
    dir: Path
    status: str = "running"  # running → done | cancelled
    token: CancelToken = field(default_factory=CancelToken, repr=False)

    def public(self) -> dict[str, Any]:
        items = [i.public() for i in self.items]
        finished = [i for i in self.items if i.status in ("done", "error", "cancelled")]
        progress = sum(1.0 if i in finished else i.progress for i in self.items) / max(1, len(self.items))
        return {
            "status": self.status,
            "progress": round(progress, 3),
            "done": sum(1 for i in self.items if i.status == "done"),
            "failed": sum(1 for i in self.items if i.status == "error"),
            "total": len(self.items),
            "items": items,
        }


def run_batch(job: Job, rt: Runtime) -> None:
    batch: Batch = job.payload
    batch.dir.mkdir(parents=True, exist_ok=True)
    publish = _Throttle(lambda _v: job.publish(batch.public()))

    def work(item: BatchItem) -> None:
        if batch.token.cancelled:
            item.status = "cancelled"
            return
        dst = batch.dir / item.name

        def on_progress(value: float) -> None:
            item.status, item.progress = "encoding", value * 0.95
            publish(0.0)

        try:
            _, item.lrc, item.loudness = _encode(item.track, item.request, dst, on_progress, batch.token, rt)
            item.file, item.status, item.progress = dst, "done", 1.0
        except Cancelled:
            item.status = "cancelled"
        except (audio.AudioError, InvalidInput) as exc:
            item.status, item.error = "error", str(exc)
            recent_errors.record(item.name, f"{exc} {getattr(exc, 'detail', '')}".strip())
        except Exception as exc:
            item.status, item.error = "error", "La conversion a échoué de façon inattendue."
            recent_errors.record(item.name, f"{type(exc).__name__}: {exc}")
        publish(1.0)

    job.publish(batch.public())
    with ThreadPoolExecutor(max_workers=max(1, rt.settings.encoders)) as pool:
        list(pool.map(work, batch.items))
    batch.status = "cancelled" if batch.token.cancelled else "done"
    job.publish(batch.public(), final=True)


def build_zip(batch: Batch) -> Path:
    """Archive des fichiers réussis, sans recompression (l'audio l'est déjà)."""
    done = [i for i in batch.items if i.status == "done" and i.file and i.file.exists()]
    if not done:
        raise InvalidInput("Aucun fichier à archiver.")
    path = batch.dir / f"Musique ({len(done)} piste{'s' if len(done) > 1 else ''}).zip"
    tmp = path.with_suffix(".zip.part")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as zf:
        for item in done:
            zf.write(item.file, arcname=item.name)
            if item.lrc and item.lrc.exists():
                zf.write(item.lrc, arcname=item.lrc.name)
    tmp.replace(path)
    return path
