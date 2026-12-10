"""Routes HTTP. Fine couche au-dessus de `pipeline` ; le travail lourd tourne dans des threads."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import shutil
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.background import BackgroundTask
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import doctor, extract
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
    prepare_track,
    resolve_quality,
    run_batch,
    run_export,
    validate_export,
)
from .search import SearchService
from .titles import Meta
from .validation import InvalidInput, normalize_url

STATIC_DIR = Path(__file__).parent / "static"
_MEDIA_TYPES = {
    ".webm": "audio/webm", ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".mp3": "audio/mpeg",
    ".opus": "audio/ogg", ".ogg": "audio/ogg", ".flac": "audio/flac", ".wav": "audio/wav",
}
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}


class TrackBody(BaseModel):
    url: str = Field(max_length=4096)
    playlist: bool = False


class ExportBody(BaseModel):
    start: float
    end: float
    fadeIn: float = Field(0.0, ge=0, le=15)
    fadeOut: float = Field(0.0, ge=0, le=15)
    format: Literal["mp3", "m4a", "opus", "ogg", "flac", "wav"]
    quality: str = Field(pattern=r"^[a-z0-9]{1,16}$")
    title: str = Field("", max_length=300)
    artist: str = Field("", max_length=300)
    album: str = Field("", max_length=300)
    squareCover: bool = True
    includeCover: bool = True


FormatId = Literal["mp3", "m4a", "opus", "ogg", "flac", "wav"]


class BatchItemBody(BaseModel):
    trackId: str = Field(max_length=64)
    start: float
    end: float
    fadeIn: float = Field(0.0, ge=0, le=15)
    fadeOut: float = Field(0.0, ge=0, le=15)
    title: str = Field("", max_length=300)
    artist: str = Field("", max_length=300)
    album: str = Field("", max_length=300)


class BatchBody(BaseModel):
    items: list[BatchItemBody] = Field(min_length=1, max_length=500)
    format: FormatId
    quality: str = Field(pattern=r"^[a-z0-9]{1,16}$")
    squareCover: bool = True
    includeCover: bool = True
    numbered: bool = False


def _clean_text(value: str) -> str:
    return _CONTROL_RE.sub("", value).strip()


def create_app(settings: Settings) -> FastAPI:
    store = JobStore()
    rt = Runtime.create(settings)
    searcher = SearchService()
    cache = Cache(settings.cache_dir, settings.ttl_s, settings.max_cache_bytes)
    allowed_hosts = {f"{h}:{settings.port}" for h in ("127.0.0.1", "localhost")} | {"127.0.0.1", "localhost"}
    allowed_origins = {f"http://{h}" for h in allowed_hosts} | DEV_ORIGINS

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

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # Protège contre le DNS rebinding et les requêtes envoyées par d'autres sites.
        if request.headers.get("host", "") not in allowed_hosts:
            return JSONResponse({"detail": "Hôte non autorisé."}, status_code=400)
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
        checks = await asyncio.to_thread(doctor.run)
        return {"checks": [c.__dict__ for c in checks]}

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

    @app.get("/api/tracks/{track_id}/audio")
    async def track_audio(track_id: str) -> FileResponse:
        track = get_track(track_id)
        if not track.source or not track.source.exists():
            raise HTTPException(409, "L'audio n'est pas encore prêt.")
        return FileResponse(track.source, media_type=_MEDIA_TYPES.get(track.source.suffix, "application/octet-stream"))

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
            fade_in=body.fadeIn, fade_out=body.fadeOut,
            meta=Meta(_clean_text(body.title), _clean_text(body.artist), _clean_text(body.album)),
            include_cover=body.includeCover, square_cover=body.squareCover,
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
            meta = Meta(_clean_text(item.title), _clean_text(item.artist), _clean_text(item.album))
            label = meta.title or "sans titre"
            if track.status != "ready" or not track.probe:
                raise InvalidInput(f"« {label} » n'est pas encore prête.")
            quality = resolve_quality(body.format, body.quality, track.probe.codec, item.fadeIn > 0 or item.fadeOut > 0)
            req = ExportRequest(
                start=item.start, end=item.end, fmt=body.format, quality=quality, meta=meta,
                fade_in=item.fadeIn, fade_out=item.fadeOut,
                include_cover=body.includeCover, square_cover=body.squareCover,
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
        job = store.create("batch")
        job.payload = Batch(
            items=[
                BatchItem(track_id=i.trackId, track=t, request=r, name=n)
                for i, t, r, n in zip(body.items, tracks, requests, names, strict=True)
            ],
            dir=cache.new_dir(job.id),
        )
        threading.Thread(target=run_batch, args=(job, rt), daemon=True).start()
        return {"id": job.id}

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

    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

    return app
