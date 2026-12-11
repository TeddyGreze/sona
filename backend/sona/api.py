"""Routes HTTP. Fine couche au-dessus de `pipeline` ; le travail lourd tourne dans des threads."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import os
import time
import json
import re
import shutil
import sys
import threading
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.background import BackgroundTask
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import audio, covers, desktop, doctor, extract, metadata, netguard, updater, ytdlp_runtime
from .cache import Cache
from .config import Settings
from .jobs import JobStore
from .pipeline import (
    Batch,
    BatchItem,
    Export,
    ExportRequest,
    Runtime,
    Track,
    assign_names,
    build_zip,
    output_name,
    prepare_track,
    resolve_quality,
    run_batch,
    run_export,
    validate_export,
)
from .events import recent_errors
from .search import SearchService
from .titles import Meta
from .userdata import UserData
from .validation import InvalidInput, normalize_url, validate_range

STATIC_DIR = Path(__file__).parent / "static"
_MEDIA_TYPES = {
    ".webm": "audio/webm", ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".mp3": "audio/mpeg",
    ".opus": "audio/ogg", ".ogg": "audio/ogg", ".flac": "audio/flac", ".wav": "audio/wav",
}
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}

# Politique de contenu : scripts uniquement depuis l'appli ; styles inline permis (animations de
# motion, positions calculées de la forme d'onde) ; images https (miniatures des plateformes) ;
# audio local ou blob (pré-écoute) ; aucun cadre, aucun plugin.
# Dans l'application de bureau, la page parle aussi à l'enveloppe Tauri par son canal IPC.
TAURI_IPC = "ipc: http://ipc.localhost"


def content_policy(desktop: bool = False) -> str:
    return CSP.replace("connect-src 'self'", f"connect-src 'self' {TAURI_IPC}") if desktop else CSP


CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https:",
    "media-src 'self' blob:",
    "connect-src 'self'",
    "font-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}


class TrackBody(BaseModel):
    url: str = Field(max_length=4096)
    playlist: bool = False


class MetaFields(BaseModel):
    title: str = Field("", max_length=300)
    artist: str = Field("", max_length=300)
    album: str = Field("", max_length=300)
    year: str = Field("", pattern=r"^(\d{4})?$")
    track: int | None = Field(None, ge=1, le=999)
    trackTotal: int | None = Field(None, ge=1, le=999)
    disc: int | None = Field(None, ge=1, le=99)
    genre: str = Field("", max_length=100)
    isrc: str = Field("", pattern=r"^([A-Za-z0-9]{12})?$")
    coverUrl: str | None = Field(None, max_length=1000)


class ExportBody(MetaFields):
    start: float
    end: float
    fadeIn: float = Field(0.0, ge=0, le=15)
    fadeOut: float = Field(0.0, ge=0, le=15)
    format: Literal["mp3", "m4a", "opus", "ogg", "flac", "wav"]
    quality: str = Field(pattern=r"^[a-z0-9]{1,16}$")
    squareCover: bool = True
    includeCover: bool = True
    lyrics: Literal["off", "embed", "lrc"] = "off"
    loudness: Literal["off", "replaygain", "normalize"] = "off"


FormatId = Literal["mp3", "m4a", "opus", "ogg", "flac", "wav"]


class BatchItemBody(MetaFields):
    trackId: str = Field(max_length=64)
    start: float
    end: float
    fadeIn: float = Field(0.0, ge=0, le=15)
    fadeOut: float = Field(0.0, ge=0, le=15)


class BatchBody(BaseModel):
    items: list[BatchItemBody] = Field(min_length=1, max_length=500)
    format: FormatId
    quality: str = Field(pattern=r"^[a-z0-9]{1,16}$")
    squareCover: bool = True
    includeCover: bool = True
    numbered: bool = False
    lyrics: Literal["off", "embed", "lrc"] = "off"
    loudness: Literal["off", "replaygain", "normalize"] = "off"


class MetadataSettingsBody(BaseModel):
    itunes: bool | None = None
    deezer: bool | None = None
    lrclib: bool | None = None
    acoustidKey: str | None = Field(None, max_length=64)


class FingerprintBody(BaseModel):
    start: float
    end: float
    title: str = Field("", max_length=300)
    artist: str = Field("", max_length=300)


class CookieSettingsBody(BaseModel):
    mode: Literal["none", "firefox", "file"] | None = None
    usage: Literal["needed", "always"] | None = None


class SettingsBody(BaseModel):
    cookies: CookieSettingsBody | None = None
    metadata: MetadataSettingsBody | None = None


class CspReportBody(BaseModel):
    directive: str = Field(min_length=1, max_length=100)
    blocked: str = Field(default="", max_length=300)


PlayAnswer = Literal["", "maybe", "probably"]


class ClientReportBody(BaseModel):
    """Ce que la page constate dans sa WebView (diagnostic, tests de fumée)."""

    userAgent: str = Field(max_length=500)
    desktop: bool
    sourceMime: str = Field(max_length=100)
    previewChoice: Literal["m4a", "ogg", "wav"] | None
    canPlay: dict[Literal["webm", "m4a", "ogg", "wav"], PlayAnswer]


class DesktopSaveBody(BaseModel):
    kind: Literal["export", "exportLrc", "batchFile", "batchLrc", "zip"]
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    index: int | None = Field(default=None, ge=0)
    path: str = Field(min_length=1, max_length=4096)


class DesktopFolderBody(BaseModel):
    batchId: str = Field(pattern=r"^[0-9a-f]{32}$")
    dir: str = Field(min_length=1, max_length=4096)
    index: int | None = Field(default=None, ge=0)  # un seul fichier (écriture au fil de l'eau), sinon tout le lot


class CookieFileBody(BaseModel):
    content: str = Field(max_length=2 * 1024 * 1024)


def _clean_text(value: str) -> str:
    return _CONTROL_RE.sub("", value).strip()


def _meta(body: MetaFields) -> Meta:
    return Meta(
        _clean_text(body.title), _clean_text(body.artist), _clean_text(body.album),
        year=body.year, track=body.track, track_total=body.trackTotal, disc=body.disc,
        genre=_clean_text(body.genre), isrc=body.isrc.upper(),
    )


def _cover_url(body: MetaFields) -> str | None:
    if body.coverUrl and not covers.is_allowed(body.coverUrl):
        raise InvalidInput("Source de pochette non autorisée.")
    return body.coverUrl or None


def _safe_update(updates: updater.Updater) -> None:
    try:
        updates.update()
    except Exception as exc:  # message lisible, jamais de trace brute
        recent_errors.record("mise à jour de yt-dlp", str(exc))
        updates.state = {"state": "failed", "message": str(exc), "newVersion": None, "restartRequired": False}


def _test_cookies(userdata: UserData) -> dict:
    """Vérifie que les cookies configurés se chargent (sans jamais les renvoyer)."""
    cfg = userdata.config()
    if cfg.cookies_mode == "file":
        summary = userdata.cookies_summary()
        if not summary:
            return {"ok": False, "message": "Aucun fichier cookies.txt importé."}
        if summary["expired"]:
            return {"ok": False, "message": "Ces cookies ont expiré : exportez-les à nouveau."}
        return {"ok": True, "message": f"{summary['count']} cookies prêts."}
    if cfg.cookies_mode == "firefox":
        try:
            from yt_dlp.cookies import extract_cookies_from_browser

            jar = extract_cookies_from_browser("firefox")
        except Exception as exc:  # profil introuvable, base verrouillée…
            return {"ok": False, "message": extract.friendly_error(exc)}
        youtube = sum(1 for c in jar if "youtube" in c.domain)
        if not len(jar):
            return {"ok": False, "message": "Firefox ne contient aucun cookie : connectez-vous d'abord aux sites voulus."}
        return {"ok": True, "message": f"{len(jar)} cookies lus dans Firefox, dont {youtube} pour YouTube."}
    return {"ok": False, "message": "Aucune source de cookies choisie."}


RESTART_UNAVAILABLE = (
    "Redémarrage automatique indisponible dans ce mode de lancement : arrêtez le serveur (Ctrl+C) "
    "puis relancez « uv run sona »."
)


def create_app(
    settings: Settings,
    userdata: UserData | None = None,
    restart: Callable[[], None] | None = None,
    updates: updater.Updater | ytdlp_runtime.RuntimeUpdater | None = None,
    stop: Callable[[], None] | None = None,
) -> FastAPI:
    store = JobStore()
    userdata = userdata or UserData()
    started_at = time.time()
    if updates is None:
        if getattr(sys, "frozen", False):  # application installée : pas de uv, mise à jour autonome
            updates = ytdlp_runtime.RuntimeUpdater(ytdlp_runtime.RuntimeStore(userdata.root / "runtime" / "yt-dlp"))
        else:
            updates = updater.Updater(updater.find_project_root(), userdata.root)
    rt = Runtime.create(settings, userdata)
    searcher = SearchService()
    cache = Cache(settings.cache_dir, settings.ttl_s, settings.max_cache_bytes)
    allowed_hosts = {f"{h}:{settings.port}" for h in ("127.0.0.1", "localhost")} | {"127.0.0.1", "localhost"}
    allowed_origins = {f"http://{h}" for h in allowed_hosts} | (DEV_ORIGINS if settings.dev else set())

    def purge() -> None:
        removed = cache.purge(protected=store.active_ids())
        store.forget(removed)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await asyncio.to_thread(purge)

        async def periodic() -> None:
            while True:
                await asyncio.sleep(settings.purge_interval_s)
                await asyncio.to_thread(purge)

        task = asyncio.create_task(periodic())
        yield
        task.cancel()

    app = FastAPI(title="Music", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.jobs = store
    headers = {**SECURITY_HEADERS, "Content-Security-Policy": content_policy(bool(settings.desktop_token))}
    csp_violations = [0]
    client_report: list[dict | None] = [None]

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        response = await _guard(request, call_next)
        response.headers.update(headers)
        return response

    async def _guard(request: Request, call_next):
        # Protège contre le DNS rebinding et les requêtes envoyées par d'autres sites.
        if request.headers.get("host", "") not in allowed_hosts:
            return JSONResponse({"detail": "Hôte non autorisé."}, status_code=400)
        # Le navigateur indique d'où vient la requête : l'API ne répond qu'à l'appli elle-même
        # (« same-site » couvre les autres ports de 127.0.0.1, ex. un autre serveur local).
        fetch_site = request.headers.get("sec-fetch-site")
        if request.url.path.startswith("/api/") and fetch_site in ("cross-site", "same-site") and not settings.dev:
            return JSONResponse({"detail": "Requête d'un autre site refusée."}, status_code=403)
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin not in allowed_origins:
            return JSONResponse({"detail": "Origine non autorisée."}, status_code=403)
        return await call_next(request)

    @app.exception_handler(InvalidInput)
    async def invalid_input(_request: Request, exc: InvalidInput) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(RequestValidationError)
    async def invalid_body(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "Requête invalide."}, status_code=422)

    def get_track(track_id: str) -> Track:
        job = store.get(track_id)
        if job is None or job.kind != "track":
            raise HTTPException(404, "Cette piste a expiré : collez à nouveau le lien.")
        cache.touch(track_id)
        return job.payload

    def get_export(export_id: str) -> Export:
        job = store.get(export_id)
        if job is None or job.kind != "export":
            raise HTTPException(404, "Cet export a expiré.")
        return job.payload

    def sse(job_id: str) -> StreamingResponse:
        async def stream() -> AsyncIterator[str]:
            async for event in store.subscribe(job_id):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        return StreamingResponse(
            stream(), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/health")
    async def health() -> dict:
        return {"ok": True, "pid": os.getpid(), "startedAt": started_at, "supervised": restart is not None}

    @app.post("/api/system/restart", status_code=202)
    async def restart_server() -> JSONResponse:
        if restart is None:
            raise HTTPException(409, RESTART_UNAVAILABLE)

        def go() -> None:
            store.cancel_all()  # tue les ffmpeg en cours : aucun processus orphelin
            restart()

        # Laisse partir la réponse avant de couper le serveur.
        asyncio.get_running_loop().call_later(0.3, go)
        return JSONResponse({"restarting": True}, status_code=202)

    @app.get("/api/system/ytdlp")
    async def ytdlp_status(refresh: bool = False) -> dict:
        return await asyncio.to_thread(updates.status, refresh)

    @app.post("/api/system/ytdlp/update", status_code=202)
    async def ytdlp_update() -> dict:
        ok, reason = updates.supported()
        if not ok:
            raise HTTPException(409, reason)
        if updates.state.get("state") == "running":
            raise HTTPException(409, "Une mise à jour est déjà en cours.")
        updates.state = {**updates.state, "state": "running", "message": "Mise à jour en cours…"}
        threading.Thread(target=_safe_update, args=(updates,), daemon=True).start()
        return await asyncio.to_thread(updates.status)

    def settings_view() -> dict:
        cfg = userdata.config()
        return {
            "cookies": {"mode": cfg.cookies_mode, "usage": cfg.cookies_usage, "file": userdata.cookies_summary()},
            "metadata": {
                "itunes": cfg.itunes,
                "deezer": cfg.deezer,
                "lrclib": cfg.lrclib,
                # La clé n'est jamais renvoyée : seulement ses 4 derniers caractères.
                "acoustid": {"configured": bool(cfg.acoustid_key), "hint": f"…{cfg.acoustid_key[-4:]}" if cfg.acoustid_key else ""},
            },
        }

    @app.get("/api/settings")
    async def get_settings() -> dict:
        return settings_view()

    @app.put("/api/settings")
    async def put_settings(body: SettingsBody) -> dict:
        if body.cookies:
            changes = {}
            if body.cookies.mode:
                changes["cookies_mode"] = body.cookies.mode
            if body.cookies.usage:
                changes["cookies_usage"] = body.cookies.usage
            if changes:
                userdata.update(**changes)
        if body.metadata:
            m = body.metadata
            changes = {k: v for k, v in (("itunes", m.itunes), ("deezer", m.deezer), ("lrclib", m.lrclib)) if v is not None}
            if m.acoustidKey is not None:
                changes["acoustid_key"] = m.acoustidKey.strip()
            if changes:
                userdata.update(**changes)
        return settings_view()

    @app.post("/api/settings/cookies")
    async def import_cookies(body: CookieFileBody) -> dict:
        summary = userdata.import_cookies(body.content)
        userdata.update(cookies_mode="file")
        return summary

    @app.delete("/api/settings/cookies", status_code=204)
    async def delete_cookies() -> Response:
        userdata.delete_cookies()
        if userdata.config().cookies_mode == "file":
            userdata.update(cookies_mode="none")
        return Response(status_code=204)

    @app.post("/api/settings/cookies/test")
    async def test_cookies() -> dict:
        return await asyncio.to_thread(_test_cookies, userdata)

    @app.get("/api/system")
    async def system() -> dict:
        checks, versions = await asyncio.gather(asyncio.to_thread(doctor.run), asyncio.to_thread(doctor.versions))
        return {
            "versions": versions,
            "checks": [c.__dict__ for c in checks],
            "cache": {"bytes": await asyncio.to_thread(cache.size), "path": str(settings.cache_dir)},
            "dataDir": str(userdata.root),
            "errors": recent_errors.list(),
            "cspViolations": csp_violations[0],
            "client": client_report[0],
        }

    @app.post("/api/diagnostics/client", status_code=204)
    async def client_diagnostics(body: ClientReportBody) -> Response:
        client_report[0] = body.model_dump()
        return Response(status_code=204)

    @app.post("/api/diagnostics/csp", status_code=204)
    async def csp_report(body: CspReportBody) -> Response:
        """Violation de CSP vue par la page : comptée (tests de fumée sur chaque WebView) et journalisée."""
        csp_violations[0] += 1
        recent_errors.record("CSP", f"{body.directive} {body.blocked}".strip())
        return Response(status_code=204)

    @app.post("/api/system/cache/clear")
    async def clear_cache() -> dict:
        removed, freed = await asyncio.to_thread(cache.clear, store.active_ids())
        store.forget(removed)
        return {"freed": freed, "removed": len(removed)}

    @app.get("/api/search")
    async def search(q: str = "") -> dict:
        try:
            results = await asyncio.to_thread(searcher.search, q)
        except extract.SourceError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"results": results}

    @app.post("/api/tracks")
    async def create_track(body: TrackBody) -> dict:
        url = normalize_url(body.url)
        try:
            # Un nom de domaine qui pointe vers le réseau local est refusé d'emblée, avec un message clair.
            await asyncio.to_thread(netguard.check_url, url)
        except netguard.BlockedAddress as exc:
            raise InvalidInput(netguard.BLOCKED_MESSAGE) from exc
        except OSError:
            pass  # résolution impossible (hors ligne) : l'analyse dira ce qu'il en est
        job = store.create("track")
        job.payload = Track(url=url, dir=cache.new_dir(job.id), as_playlist=body.playlist)
        job.publish(job.payload.public())
        threading.Thread(target=prepare_track, args=(job, rt), daemon=True).start()
        return {"id": job.id}

    def discard(job_id: str, token) -> None:
        token.cancel()
        store.forget({job_id})
        path = settings.cache_dir / job_id
        # Laisse aux sous-processus tués le temps de relâcher leurs fichiers (Windows), puis supprime.
        threading.Timer(1.0, shutil.rmtree, args=(path,), kwargs={"ignore_errors": True}).start()

    @app.delete("/api/tracks/{track_id}", status_code=204)
    async def delete_track(track_id: str) -> Response:
        job = store.get(track_id)
        if job is not None and job.kind == "track":
            discard(track_id, job.payload.token)
        return Response(status_code=204)

    @app.get("/api/tracks/{track_id}/events")
    async def track_events(track_id: str) -> StreamingResponse:
        get_track(track_id)
        return sse(track_id)

    preview_locks: dict[str, threading.Lock] = {}

    @app.get("/api/tracks/{track_id}/audio")
    async def track_audio(track_id: str, format: str | None = None) -> FileResponse:  # noqa: A002
        """La source telle quelle ; avec `format`, une copie transcodée pour une WebView qui ne la lit pas."""
        track = get_track(track_id)
        if not track.source or not track.source.exists():
            raise HTTPException(409, "L'audio n'est pas encore prêt.")
        if format is None:
            return FileResponse(track.source, media_type=_MEDIA_TYPES.get(track.source.suffix, "application/octet-stream"))
        if format not in audio.PREVIEW_FORMATS:
            raise InvalidInput("Format de pré-écoute inconnu.")
        path = track.dir / f"preview.{format}"
        source = track.source

        def ensure() -> None:
            with preview_locks.setdefault(f"{track_id}:{format}", threading.Lock()):
                if not path.exists():
                    audio.make_preview(source, path, format)

        await asyncio.to_thread(ensure)
        return FileResponse(path, media_type=_MEDIA_TYPES[path.suffix])

    peaks_locks: dict[str, threading.Lock] = {}

    @app.get("/api/tracks/{track_id}/peaks")
    async def track_hires_peaks(track_id: str) -> FileResponse:
        """Pics fins (100/s, 1 octet), calculés au premier zoom puis gardés : l'ouverture n'attend jamais."""
        track = get_track(track_id)
        if track.status != "ready" or not track.source or not track.probe:
            raise HTTPException(409, "La piste n'est pas encore prête.")
        path = track.dir / "peaks-hires.bin"

        def ensure() -> None:
            lock = peaks_locks.setdefault(track_id, threading.Lock())
            with lock:  # deux zooms simultanés ne lancent qu'un seul calcul
                if path.exists():
                    return
                data = audio.compute_hires_peaks(track.source, track.probe.duration, token=track.token)
                tmp = path.with_suffix(".part")
                tmp.write_bytes(data)
                tmp.replace(path)

        if not path.exists():
            await asyncio.to_thread(ensure)
        return FileResponse(
            path, media_type="application/octet-stream",
            headers={"X-Peaks-Rate": str(audio.HIRES_PER_SECOND), "Cache-Control": "private, max-age=3600"},
        )

    @app.get("/api/tracks/{track_id}/cover")
    async def track_cover(track_id: str) -> FileResponse:
        track = get_track(track_id)
        if not track.cover_path.exists():
            raise HTTPException(404, "Pas de pochette.")
        return FileResponse(track.cover_path, media_type="image/jpeg")

    @app.post("/api/tracks/{track_id}/export")
    async def create_export(track_id: str, body: ExportBody) -> dict:
        track = get_track(track_id)
        req = validate_export(track, ExportRequest(
            start=body.start, end=body.end, fmt=body.format, quality=body.quality,
            fade_in=body.fadeIn, fade_out=body.fadeOut, meta=_meta(body),
            include_cover=body.includeCover, square_cover=body.squareCover,
            cover_url=_cover_url(body), lyrics_mode=body.lyrics, loudness=body.loudness,
        ))
        job = store.create("export")
        job.payload = Export(track=track, request=req, dir=track.dir / "exports" / job.id)
        job.publish(job.payload.public())
        threading.Thread(target=run_export, args=(job, rt), daemon=True).start()
        return {"id": job.id}

    @app.get("/api/exports/{export_id}/events")
    async def export_events(export_id: str) -> StreamingResponse:
        get_export(export_id)
        return sse(export_id)

    @app.get("/api/exports/{export_id}/file")
    async def export_file(export_id: str) -> FileResponse:
        export = get_export(export_id)
        if export.status != "done" or not export.file or not export.file.exists():
            raise HTTPException(409, "Le fichier n'est pas prêt.")
        return FileResponse(
            export.file,
            filename=export.file.name,
            media_type=_MEDIA_TYPES.get(export.file.suffix, "application/octet-stream"),
            content_disposition_type="attachment",
        )

    def get_batch(batch_id: str) -> Batch:
        job = store.get(batch_id)
        if job is None or job.kind != "batch":
            raise HTTPException(404, "Ce lot a expiré.")
        return job.payload

    @app.post("/api/batches")
    async def create_batch(body: BatchBody) -> dict:
        tracks: list[Track] = []
        requests: list[ExportRequest] = []
        for item in body.items:
            job = store.get(item.trackId)
            if job is None or job.kind != "track":
                raise InvalidInput("Une piste du lot a expiré : retirez-la ou réessayez-la.")
            track: Track = job.payload
            meta = _meta(item)
            label = meta.title or "sans titre"
            if track.status != "ready" or not track.probe:
                raise InvalidInput(f"« {label} » n'est pas encore prête.")
            reencode = item.fadeIn > 0 or item.fadeOut > 0 or body.loudness == "normalize"
            quality = resolve_quality(body.format, body.quality, track.probe.codec, reencode)
            req = ExportRequest(
                start=item.start, end=item.end, fmt=body.format, quality=quality, meta=meta,
                fade_in=item.fadeIn, fade_out=item.fadeOut,
                include_cover=body.includeCover, square_cover=body.squareCover,
                cover_url=_cover_url(item), lyrics_mode=body.lyrics, loudness=body.loudness,
            )
            try:
                validate_export(track, req)
            except InvalidInput as exc:
                raise InvalidInput(f"« {label} » : {exc}") from exc
            cache.touch(item.trackId)
            tracks.append(track)
            requests.append(req)
        ext = requests[0].fmt
        names = assign_names([r.meta for r in requests], ext, body.numbered)
        bases = names if body.numbered else [output_name(r.meta, ext) for r in requests]
        job = store.create("batch")
        job.payload = Batch(
            items=[
                BatchItem(track_id=i.trackId, track=t, request=r, name=n, base_name=b)
                for i, t, r, n, b in zip(body.items, tracks, requests, names, bases, strict=True)
            ],
            dir=cache.new_dir(job.id),
        )
        threading.Thread(target=run_batch, args=(job, rt), daemon=True).start()
        return {"id": job.id}

    def lrc_response(path: Path | None) -> FileResponse:
        if not path or not path.exists():
            raise HTTPException(404, "Pas de paroles synchronisées pour ce fichier.")
        return FileResponse(path, filename=path.name, media_type="text/plain; charset=utf-8", content_disposition_type="attachment")

    @app.get("/api/exports/{export_id}/lrc")
    async def export_lrc(export_id: str) -> FileResponse:
        return lrc_response(get_export(export_id).lrc)

    @app.get("/api/batches/{batch_id}/files/{index}/lrc")
    async def batch_lrc(batch_id: str, index: int) -> FileResponse:
        batch = get_batch(batch_id)
        if not 0 <= index < len(batch.items):
            raise HTTPException(404, "Fichier inconnu.")
        return lrc_response(batch.items[index].lrc)

    @app.get("/api/tracks/{track_id}/matches")
    async def track_matches(
        track_id: str, title: str = "", artist: str = "", q: str = "", start: float = 0, end: float = 0
    ) -> dict:
        track = get_track(track_id)
        cfg = userdata.config()
        sources = tuple(s for s, on in (("itunes", cfg.itunes), ("deezer", cfg.deezer)) if on)
        duration = (end - start) if end > start else (track.probe.duration if track.probe else None)
        query = _clean_text(q)[:200] or None
        found = await asyncio.to_thread(
            metadata.find_matches, rt.http, _clean_text(title)[:300], _clean_text(artist)[:300], duration, sources, query
        )
        return {"candidates": [c.public() for c in found]}

    @app.post("/api/tracks/{track_id}/fingerprint")
    async def track_fingerprint(track_id: str, body: FingerprintBody) -> dict:
        track = get_track(track_id)
        key = userdata.config().acoustid_key
        if not key:
            raise HTTPException(409, "Ajoutez une clé AcoustID dans les réglages (Métadonnées) pour utiliser l'empreinte audio.")
        if not track.source or not track.probe:
            raise HTTPException(409, "La piste n'est pas encore prête.")
        start, end = validate_range(body.start, body.end, track.probe.duration)
        fp, used = await asyncio.to_thread(audio.fingerprint, track.source, start, end)
        try:
            found = await asyncio.to_thread(
                metadata.acoustid_matches, rt.http, fp, used, key, _clean_text(body.title), _clean_text(body.artist)
            )
        except metadata.LookupFailed as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"candidates": [c.public() for c in found]}

    @app.get("/api/covers")
    async def cover_proxy(url: str) -> Response:
        try:
            data = await asyncio.to_thread(rt.covers.get, url)
        except covers.CoverRefused as exc:
            raise InvalidInput(str(exc)) from exc
        if not data:
            raise HTTPException(404, "Pochette introuvable.")
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/api/batches/{batch_id}/events")
    async def batch_events(batch_id: str) -> StreamingResponse:
        get_batch(batch_id)
        return sse(batch_id)

    @app.delete("/api/batches/{batch_id}", status_code=204)
    async def cancel_batch(batch_id: str) -> Response:
        job = store.get(batch_id)
        if job is not None and job.kind == "batch":
            job.payload.token.cancel()
        return Response(status_code=204)

    @app.get("/api/batches/{batch_id}/files/{index}")
    async def batch_file(batch_id: str, index: int) -> FileResponse:
        batch = get_batch(batch_id)
        if not 0 <= index < len(batch.items):
            raise HTTPException(404, "Fichier inconnu.")
        item = batch.items[index]
        if item.status != "done" or not item.file or not item.file.exists():
            raise HTTPException(409, "Le fichier n'est pas prêt.")
        cache.touch(batch_id)
        return FileResponse(
            item.file, filename=item.name, content_disposition_type="attachment",
            media_type=_MEDIA_TYPES.get(item.file.suffix, "application/octet-stream"),
        )

    @app.get("/api/batches/{batch_id}/zip")
    async def batch_zip(batch_id: str) -> FileResponse:
        batch = get_batch(batch_id)
        if batch.status == "running":
            raise HTTPException(409, "Le lot n'est pas terminé.")
        path = await asyncio.to_thread(build_zip, batch)
        # L'archive ne sert qu'une fois : elle est supprimée dès l'envoi terminé.
        return FileResponse(
            path, filename=path.name, media_type="application/zip", content_disposition_type="attachment",
            background=BackgroundTask(path.unlink, missing_ok=True),
        )

    # Enregistrement natif (application de bureau uniquement) : voir desktop.py.
    def require_desktop(request: Request) -> None:
        if not settings.desktop_token:
            raise HTTPException(404, "Not Found")
        given = request.headers.get(desktop.TOKEN_HEADER, "")
        if not hmac.compare_digest(given.encode(), settings.desktop_token.encode()):
            raise HTTPException(403, "Réservé à l'application de bureau.")

    def ready_file(path: Path | None, missing: str) -> Path:
        if not path or not path.exists():
            raise HTTPException(404, missing)
        return path

    def batch_item(batch: Batch, index: int | None):
        if index is None or not 0 <= index < len(batch.items):
            raise HTTPException(404, "Fichier inconnu.")
        return batch.items[index]

    # Le contrôle passe avant la lecture du corps : sans jeton, rien ne trahit l'existence de ces routes.
    @app.post("/api/desktop/save", dependencies=[Depends(require_desktop)])
    async def desktop_save(body: DesktopSaveBody) -> dict[str, str]:
        dest = desktop.target_file(body.path)
        not_ready, no_lyrics = "Le fichier n'est pas prêt.", "Pas de paroles synchronisées pour ce fichier."
        temporary = False
        if body.kind in ("export", "exportLrc"):
            export = get_export(body.id)
            if export.status != "done":
                raise HTTPException(409, not_ready)
            src = ready_file(export.file, not_ready) if body.kind == "export" else ready_file(export.lrc, no_lyrics)
        else:
            batch = get_batch(body.id)
            cache.touch(body.id)
            if body.kind == "zip":
                if batch.status == "running":
                    raise HTTPException(409, "Le lot n'est pas terminé.")
                src, temporary = await asyncio.to_thread(build_zip, batch), True
            else:
                item = batch_item(batch, body.index)
                if item.status != "done":
                    raise HTTPException(409, not_ready)
                src = ready_file(item.file, not_ready) if body.kind == "batchFile" else ready_file(item.lrc, no_lyrics)
        try:
            await asyncio.to_thread(desktop.copy_atomic, src, dest)
        except OSError as exc:
            raise InvalidInput("Impossible d'écrire à cet emplacement.") from exc
        finally:
            if temporary:
                src.unlink(missing_ok=True)
        return {"path": str(dest), "name": dest.name}

    @app.post("/api/desktop/shutdown", status_code=202, dependencies=[Depends(require_desktop)])
    async def desktop_shutdown() -> JSONResponse:
        """Fermeture de la fenêtre : annule les tâches (ffmpeg compris) puis arrête le serveur."""
        if stop is None:
            raise HTTPException(409, "Arrêt indisponible.")

        def go() -> None:
            store.cancel_all()
            stop()

        asyncio.get_running_loop().call_later(0.1, go)
        return JSONResponse({"stopping": True}, status_code=202)

    @app.post("/api/desktop/save-folder", dependencies=[Depends(require_desktop)])
    async def desktop_save_folder(body: DesktopFolderBody) -> dict[str, object]:
        folder = desktop.target_dir(body.dir)
        batch = get_batch(body.batchId)
        cache.touch(body.batchId)
        items = batch.items if body.index is None else [batch_item(batch, body.index)]

        def write_all() -> list[str]:
            saved = []
            for item in items:
                if item.status != "done" or not item.file or not item.file.exists():
                    continue
                name = desktop.free_name(folder, item.base_name or item.name)
                desktop.copy_atomic(item.file, folder / name)
                saved.append(name)
                if item.lrc and item.lrc.exists():
                    lrc = desktop.free_name(folder, name.rsplit(".", 1)[0] + ".lrc")
                    desktop.copy_atomic(item.lrc, folder / lrc)
                    if body.index is not None:
                        saved.append(lrc)
            return saved

        try:
            saved = await asyncio.to_thread(write_all)
        except OSError as exc:
            raise InvalidInput("Impossible d'écrire dans ce dossier.") from exc
        return {"saved": saved, "dir": str(folder)}

    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

    return app
