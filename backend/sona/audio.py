"""Tout ce qui touche à ffmpeg/ffprobe : analyse, forme d'onde, silences, export.

Les commandes sont toujours passées en liste d'arguments (jamais de shell).
"""

from __future__ import annotations

import array
import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import formats, procs
from .cancel import CancelToken, Cancelled
from .validation import InvalidInput

PEAKS_RATE = 8000
PEAKS_MAX_SAMPLES = 8_000_000  # ~16 Mo de PCM, quelle que soit la durée


class AudioError(RuntimeError):
    """Erreur affichable telle quelle ; `detail` garde la sortie technique (déjà expurgée) pour le diagnostic."""

    def __init__(self, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.detail = detail


@dataclass(frozen=True)
class Probe:
    duration: float
    codec: str
    bitrate: int  # bits/s, 0 si inconnu
    sample_rate: int
    channels: int


@dataclass(frozen=True)
class ExportSpec:
    start: float
    end: float
    fmt: str
    quality: str
    fade_in: float = 0.0
    fade_out: float = 0.0
    # Filtres ajoutés après les fondus (normalisation loudnorm) et fréquence de sortie imposée.
    extra_filters: tuple[str, ...] = ()
    sample_rate: int | None = None


def fade_filters(spec: "ExportSpec") -> list[str]:
    length = spec.end - spec.start
    filters = []
    if spec.fade_in > 0:
        filters.append(f"afade=t=in:st=0:d={spec.fade_in:.3f}")
    if spec.fade_out > 0:
        filters.append(f"afade=t=out:st={length - spec.fade_out:.3f}:d={spec.fade_out:.3f}")
    return filters


def _missing(name: str) -> AudioError:
    from . import binaries

    if binaries.is_bundled():
        return AudioError(f"{name} est introuvable dans l'application : réinstallez Sona.")
    return AudioError(f"{name} est introuvable : installez ffmpeg.")


def _run(args: list[str], timeout: float = 120, token: CancelToken | None = None) -> subprocess.CompletedProcess[bytes]:
    """Lance une commande (liste d'arguments, jamais de shell), tuable via `token`."""
    if token:
        token.check()
    try:
        proc = procs.popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError as exc:
        raise _missing(args[0]) from exc
    if token:
        token.register(proc)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.communicate()
        raise AudioError("ffmpeg a mis trop de temps à répondre.") from exc
    finally:
        if token:
            token.unregister(proc)
    if token:
        token.check()
    return subprocess.CompletedProcess(args, proc.returncode, out, err)


def probe(path: Path) -> Probe:
    res = _run([
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=codec_name,sample_rate,channels,bit_rate,duration:format=duration,bit_rate",
        "-of", "json", str(path),
    ])
    if res.returncode != 0:
        raise AudioError("Fichier audio illisible.")
    data = json.loads(res.stdout or b"{}")
    streams = data.get("streams") or []
    if not streams:
        raise AudioError("Aucune piste audio trouvée.")
    s, fmt = streams[0], data.get("format", {})

    def num(*values: object) -> float:
        for v in values:
            try:
                return float(v)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
        return 0.0

    return Probe(
        duration=num(fmt.get("duration"), s.get("duration")),
        codec=s.get("codec_name", ""),
        bitrate=int(num(s.get("bit_rate"), fmt.get("bit_rate"))),
        sample_rate=int(num(s.get("sample_rate"))),
        channels=int(num(s.get("channels"))),
    )


def has_video(path: Path) -> bool:
    res = _run(["ffprobe", "-v", "error", "-select_streams", "V", "-show_entries", "stream=index", "-of", "csv=p=0", str(path)])
    return bool(res.stdout.strip())


# Conteneur lisible par les navigateurs pour chaque codec audio courant.
_AUDIO_CONTAINERS = {"aac": ".m4a", "alac": ".m4a", "opus": ".webm", "vorbis": ".webm", "mp3": ".mp3", "flac": ".flac"}


def ensure_audio_only(path: Path, token: CancelToken | None = None) -> Path:
    """Si la source contient de la vidéo (TikTok, Instagram…), n'en garde que l'audio, sans ré-encodage."""
    if not has_video(path):
        return path
    codec = probe(path).codec
    ext = _AUDIO_CONTAINERS.get(codec)
    dst = path.with_name(f"audio{ext or '.flac'}")
    codec_args = ["-c:a", "copy"] if ext else ["-c:a", "flac"]
    res = _run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(path),
         "-map", "0:a:0", "-vn", *codec_args, str(dst)],
        timeout=600,
        token=token,
    )
    if res.returncode != 0:
        raise AudioError("Impossible d'extraire la piste audio.")
    path.unlink(missing_ok=True)
    return dst


def peaks_rate(duration: float) -> int:
    """Fréquence de décodage pour la forme d'onde : 8 kHz, abaissée pour les très longs contenus."""
    if duration <= 0:
        return PEAKS_RATE
    return max(400, min(PEAKS_RATE, int(PEAKS_MAX_SAMPLES / duration)))


def compute_peaks(
    path: Path, buckets: int = 1600, duration: float | None = None, token: CancelToken | None = None
) -> list[float]:
    """Enveloppe (max absolu par tranche, 0..1) calculée sur un mixage mono basse fréquence."""
    rate = peaks_rate(duration if duration is not None else probe(path).duration)
    res = _run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(path),
         "-map", "0:a:0", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"],
        timeout=600,
        token=token,
    )
    if res.returncode != 0:
        raise AudioError("Impossible de décoder l'audio.")
    samples = array.array("h")
    samples.frombytes(res.stdout[: len(res.stdout) // 2 * 2])
    n = len(samples)
    if n == 0:
        return [0.0] * buckets
    peaks: list[float] = []
    for i in range(buckets):
        chunk = samples[i * n // buckets: max((i + 1) * n // buckets, i * n // buckets + 1)]
        peak = max(max(chunk), -min(chunk)) if chunk else 0
        peaks.append(round(min(peak / 32768, 1.0), 4))
    return peaks


HIRES_PER_SECOND = 100


def compute_hires_peaks(
    path: Path, duration: float, per_second: int = HIRES_PER_SECOND, token: CancelToken | None = None
) -> bytes:
    """Pics fins pour le zoom : `per_second` valeurs par seconde, un octet chacune (0-255).

    La sortie de ffmpeg est lue par blocs : la mémoire reste bornée même pour 4 h d'audio.
    """
    rate = max(per_second * 4, peaks_rate(duration) // per_second * per_second)
    bucket = rate // per_second
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(path),
            "-map", "0:a:0", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
    try:
        proc = procs.popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except FileNotFoundError as exc:
        raise _missing(args[0]) from exc
    if token:
        token.register(proc)
    out = bytearray()
    carry = array.array("h")
    chunk_bytes = bucket * 2 * 2048
    try:
        assert proc.stdout is not None
        while True:
            raw = proc.stdout.read(chunk_bytes)
            if not raw:
                break
            block = array.array("h")
            block.frombytes(raw[: len(raw) // 2 * 2])
            samples = carry + block
            full = len(samples) // bucket * bucket
            for i in range(0, full, bucket):
                part = samples[i:i + bucket]
                out.append(min(255, max(max(part), -min(part)) * 255 // 32767))
            carry = samples[full:]
        if len(carry):
            out.append(min(255, max(max(carry), -min(carry)) * 255 // 32767))
    finally:
        proc.wait()
        if token:
            token.unregister(proc)
    if token:
        token.check()
    if proc.returncode != 0:
        raise AudioError("Impossible de calculer la forme d'onde détaillée.")
    return bytes(out)


_SILENCE_RE = re.compile(rb"silence_(start|end): (-?[\d.]+)")


def detect_silences(
    path: Path, noise_db: int = -45, min_duration: float = 0.4, token: CancelToken | None = None
) -> list[tuple[float, float]]:
    res = _run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-map", "0:a:0",
         "-af", f"silencedetect=noise={noise_db}dB:d={min_duration}", "-f", "null", "-"],
        timeout=600,
        token=token,
    )
    silences: list[tuple[float, float]] = []
    start: float | None = None
    for kind, value in _SILENCE_RE.findall(res.stderr):
        t = max(0.0, float(value))
        if kind == b"start":
            start = t
        elif start is not None:
            silences.append((start, t))
            start = None
    if start is not None:
        silences.append((start, probe(path).duration))
    return silences


def fingerprint(
    path: Path, start: float, end: float, max_length: float = 120, token: CancelToken | None = None
) -> tuple[str, float]:
    """Empreinte Chromaprint (base64 compressé, format AcoustID) de la sélection, limitée à `max_length` s."""
    length = max(0.0, min(end - start, max_length))
    res = _run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{start:.3f}", "-t", f"{length:.3f}",
         "-i", str(path), "-map", "0:a:0", "-f", "chromaprint", "-fp_format", "base64", "-"],
        timeout=120,
        token=token,
    )
    fp = res.stdout.decode(errors="ignore").strip()
    if res.returncode != 0 or not fp:
        raise AudioError("Impossible de calculer l'empreinte audio.")
    return fp, length


def build_export_args(src: Path, dst: Path, spec: ExportSpec, source_codec: str) -> list[str]:
    if spec.fmt not in formats.FORMATS:
        raise InvalidInput("Format de sortie inconnu.")
    quality = formats.find_quality(spec.fmt, spec.quality, source_codec)
    if quality is None:
        raise InvalidInput("Qualité indisponible pour ce format.")
    length = spec.end - spec.start
    if spec.fade_in < 0 or spec.fade_out < 0 or spec.fade_in + spec.fade_out > length:
        raise InvalidInput("Les fondus sont plus longs que la sélection.")
    copying = quality.id == formats.ORIGINAL
    if copying and (spec.fade_in or spec.fade_out):
        raise InvalidInput("Les fondus nécessitent un ré-encodage : choisissez une autre qualité.")
    if copying and spec.extra_filters:
        raise InvalidInput("La normalisation nécessite un ré-encodage : choisissez une autre qualité.")

    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    seek = ["-ss", f"{spec.start:.3f}"] if spec.start > 0 else []
    if copying:
        # Copie de flux : -ss après -i. Placé avant, le muxer Ogg écrivait des horodatages décalés
        # et le fichier Opus obtenu n'avait plus aucun audio décodable.
        args += ["-i", str(src), *seek]
    else:
        # Ré-encodage : -ss avant -i, recherche rapide et précise à l'échantillon.
        args += [*seek, "-i", str(src)]
    args += ["-t", f"{length:.3f}", "-map", "0:a:0", "-vn", "-sn", "-dn", "-map_metadata", "-1"]

    filters = [*fade_filters(spec), *spec.extra_filters]
    if filters:
        args += ["-af", ",".join(filters)]
    if spec.sample_rate:
        args += ["-ar", str(spec.sample_rate)]
    args += list(quality.args)
    if spec.fmt == "m4a":
        args += ["-movflags", "+faststart"]
    args += ["-progress", "pipe:1", "-nostats", str(dst)]
    return args


# Copies de pré-écoute pour les WebViews qui ne lisent pas la source (souvent WebM/Opus) : rapides à produire.
PREVIEW_FORMATS: dict[str, list[str]] = {
    "m4a": ["-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"],
    "ogg": ["-c:a", "libopus", "-b:a", "128k"],
    "wav": ["-c:a", "pcm_s16le"],
}
_CONTAINER_MIME = {".webm": "audio/webm", ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".mp3": "audio/mpeg",
                   ".opus": "audio/ogg", ".ogg": "audio/ogg", ".flac": "audio/flac", ".wav": "audio/wav"}
_CODEC_PARAM = {"opus": "opus", "vorbis": "vorbis", "aac": "mp4a.40.2", "flac": "flac"}


def source_mime(path: Path, codec: str) -> str:
    """Type MIME complet de la source, pour `canPlayType` côté interface (« audio/webm; codecs="opus" »)."""
    container = _CONTAINER_MIME.get(path.suffix.lower())
    if not container:
        return ""
    param = _CODEC_PARAM.get(codec)
    return f'{container}; codecs="{param}"' if param else container


def make_preview(src: Path, dst: Path, fmt: str, token: CancelToken | None = None) -> Path:
    """Copie de pré-écoute (atomique : fichier temporaire puis renommage)."""
    if fmt not in PREVIEW_FORMATS:
        raise InvalidInput("Format de pré-écoute inconnu.")
    tmp = dst.with_name(dst.stem + ".part" + dst.suffix)
    _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(src),
          "-map", "0:a:0", "-vn", *PREVIEW_FORMATS[fmt], str(tmp)], timeout=900, token=token)
    tmp.replace(dst)
    return dst


def export(
    src: Path,
    dst: Path,
    spec: ExportSpec,
    on_progress: Callable[[float], None] | None = None,
    token: CancelToken | None = None,
) -> None:
    if token:
        token.check()
    source = probe(src)
    args = build_export_args(src, dst, spec, source.codec)
    length = spec.end - spec.start
    try:
        proc = procs.popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError as exc:
        raise _missing(args[0]) from exc
    if token:
        token.register(proc)
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.decode(errors="replace").strip()
        if line.startswith("out_time_us=") and on_progress:
            try:
                done = int(line.split("=", 1)[1]) / 1e6
            except ValueError:
                continue
            on_progress(min(max(done / length, 0.0), 0.99))
    stderr = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
    code = proc.wait()
    if token:
        token.unregister(proc)
        if token.cancelled:
            dst.unlink(missing_ok=True)
            raise Cancelled()
    if code != 0:
        dst.unlink(missing_ok=True)
        from .events import redact

        raise AudioError("La conversion a échoué.", detail=redact(stderr.strip()[-300:]))
    if on_progress:
        on_progress(1.0)
