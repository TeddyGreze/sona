"""Auto-contrôle hors ligne de l'application installée (tests de fumée du CI, et diagnostic au besoin).

Sans réseau : binaires embarqués, diagnostic, encodage réel dans chaque format depuis un son généré par ffmpeg,
copie de pré-écoute de repli, runtime JavaScript et garde anti-SSRF de la copie de yt-dlp chargée.
"""

from __future__ import annotations

import http.server
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from . import audio, binaries, doctor, netguard, procs

EXPORTS = (("mp3", "192"), ("m4a", "192"), ("opus", "128"), ("flac", "lossless"))


def _check(checks: list[dict[str, Any]], name: str, fn) -> Any:
    started = time.perf_counter()
    try:
        detail = fn()
        checks.append({"name": name, "ok": True, "detail": str(detail or ""), "seconds": round(time.perf_counter() - started, 2)})
        return detail
    except Exception as exc:  # noqa: BLE001 - chaque échec est rapporté, les suivants continuent
        checks.append({"name": name, "ok": False, "detail": f"{type(exc).__name__}: {exc}"[:300],
                       "seconds": round(time.perf_counter() - started, 2)})
        return None


def _embedded() -> str:
    root = binaries.bundled_dir()
    if root is None:
        raise RuntimeError("SONA_BUNDLED_BIN absent : binaires du système utilisés")
    for name in ("ffmpeg", "ffprobe"):
        path = binaries.find(name)
        if not path or not Path(path).resolve().is_relative_to(root.resolve()):
            raise RuntimeError(f"{name} introuvable dans {root}")
    runtime = binaries.js_runtime()
    if not runtime or not Path(runtime[1]).resolve().is_relative_to(root.resolve()):
        raise RuntimeError("runtime JS introuvable dans les binaires embarqués")
    return str(root)


def _js_runtime() -> str:
    runtime = binaries.js_runtime()
    if not runtime:
        raise RuntimeError("aucun runtime JS")
    name, path = runtime
    args = [path, "eval", "console.log(6 * 7)"] if name == "deno" else [path, "-e", "console.log(6 * 7)"]
    out = procs.run(args, capture_output=True, text=True, timeout=60, check=False)
    if out.stdout.strip() != "42":
        raise RuntimeError(f"réponse inattendue : {out.stdout.strip()[:80]!r} {out.stderr.strip()[:120]!r}")
    return name


def _guard() -> str:
    import yt_dlp

    netguard.install_ytdlp_guard()
    if not netguard.ytdlp_guard_active():
        raise RuntimeError("garde non appliquée")
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as ydl:
            try:
                ydl.urlopen(f"http://127.0.0.1:{server.server_address[1]}/").read()
            except Exception:  # noqa: BLE001 - refus attendu
                pass
    finally:
        server.shutdown()
    if hits:
        raise RuntimeError("yt-dlp a pu joindre un service local")
    return f"yt-dlp {yt_dlp.version.__version__}"


def run(work: Path, require_bundled: bool = True) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    checks: list[dict[str, Any]] = []
    if require_bundled:
        _check(checks, "binaires embarqués", _embedded)
    for c in doctor.run():
        checks.append({"name": c.name, "ok": c.ok, "detail": c.version or c.hint, "seconds": 0})

    source = work / "source.webm"

    def generate() -> str:
        procs.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "lavfi", "-i",
                   "sine=frequency=440:sample_rate=48000:duration=8", "-ac", "2", "-c:a", "libopus", "-b:a", "128k", str(source)],
                  capture_output=True, timeout=120, check=True)
        return f"{audio.probe(source).duration:.1f} s"

    if _check(checks, "son de test", generate):
        for fmt, quality in EXPORTS:
            dst = work / f"export.{fmt}"

            def export(dst: Path = dst, fmt: str = fmt, quality: str = quality) -> str:
                audio.export(source, dst, audio.ExportSpec(1.0, 6.0, fmt, quality, fade_out=1.0))
                probe = audio.probe(dst)
                if abs(probe.duration - 5.0) > 0.3:
                    raise RuntimeError(f"durée {probe.duration:.2f} s au lieu de 5 s")
                return f"{probe.codec}, {probe.duration:.2f} s, {dst.stat().st_size} octets"

            _check(checks, f"export {fmt}", export)
        _check(checks, "pré-écoute ogg", lambda: audio.make_preview(source, work / "preview.ogg", "ogg") and audio.probe(work / "preview.ogg").codec)
    _check(checks, "exécution JS", _js_runtime)
    _check(checks, "garde anti-SSRF", _guard)
    shutil.rmtree(work, ignore_errors=True)
    # Le diagnostic compte aussi : ffmpeg, ffprobe et le runtime JS doivent y être au vert.
    return {"ok": all(c["ok"] for c in checks), "checks": checks}
