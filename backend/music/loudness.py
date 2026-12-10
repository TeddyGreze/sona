"""Volume homogène : mesure EBU R128 (filtre loudnorm de ffmpeg) et valeurs des tags.

Trois références coexistent, chacune imposée par son format :
- ReplayGain 2 (REPLAYGAIN_*, MP3/FLAC/Ogg/M4A) : -18 LUFS ;
- Opus (R128_TRACK_GAIN, RFC 7845) : -23 LUFS, entier signé Q7.8 (gain × 256) ;
- Sound Check d'Apple (iTunNORM, MP3/M4A) : dérivé du gain ReplayGain, 10 champs hexadécimaux.
La normalisation, elle, vise -14 LUFS et -1 dBTP (niveau des plateformes de streaming) :
passe 1 = mesure EBU R128 (loudnorm), passe 2 = gain purement linéaire, plafonné par la crête.
Un morceau trop dynamique pour atteindre -14 LUFS sans dépasser la crête reste un peu plus bas
plutôt que d'être compressé.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from .audio import _run
from .cancel import CancelToken

REPLAYGAIN_REFERENCE = -18.0
R128_REFERENCE = -23.0
TARGET_I = -14.0
TARGET_TP = -1.0
TARGET_LRA = 11.0
FLOOR_LUFS = -70.0  # en dessous, loudnorm n'a rien mesuré d'exploitable (silence)
MIN_MEASURE_S = 3.0  # en deçà, la mesure intégrée EBU R128 n'est pas fiable
LOSSY_TP_MARGIN = 0.5  # gain linéaire : l'encodeur ajoute ~0,1-0,2 dB de crête (mesuré sur MP3 V0)
LOSSLESS = ("flac", "wav")
_JSON = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.S)


@dataclass(frozen=True)
class Measure:
    integrated: float
    true_peak: float
    lra: float
    threshold: float
    offset: float
    normalization_type: str = ""

    @property
    def valid(self) -> bool:
        values = (self.integrated, self.true_peak, self.lra, self.threshold, self.offset)
        return all(math.isfinite(v) for v in values) and self.integrated > FLOOR_LUFS


def _num(value: object) -> float:
    try:
        return float(str(value).strip())
    except ValueError:
        return float("nan")


def parse_loudnorm(stderr: str) -> Measure | None:
    """Lit le bloc JSON imprimé par loudnorm (passe de mesure ou d'application)."""
    match = _JSON.search(stderr or "")
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    return Measure(
        integrated=_num(data.get("input_i")),
        true_peak=_num(data.get("input_tp")),
        lra=_num(data.get("input_lra")),
        threshold=_num(data.get("input_thresh")),
        offset=_num(data.get("target_offset")),
        normalization_type=str(data.get("normalization_type", "")),
    )


def true_peak_target(fmt: str) -> float:
    """-1 dBTP en sans perte ; -1,5 dBTP en avec perte pour finir sous -1 après encodage."""
    return TARGET_TP if fmt in LOSSLESS else TARGET_TP - LOSSY_TP_MARGIN


def loudnorm_filter() -> str:
    """Filtre de mesure (passe 1) : loudnorm imprime ses mesures EBU R128 en JSON."""
    return f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:print_format=json"


def linear_gain(measured: Measure, tp_target: float) -> tuple[float, bool]:
    """Gain (dB) pour atteindre -14 LUFS, plafonné pour que la crête reste sous `tp_target`.

    Renvoie (gain, plafonné ?). Jamais de compression : un plafond laisse le morceau un peu plus bas.
    """
    wanted = TARGET_I - measured.integrated
    ceiling = tp_target - measured.true_peak
    if wanted > ceiling:
        return round(ceiling, 2), True
    return round(wanted, 2), False


def measure(
    path: Path, start: float = 0.0, length: float | None = None, filters: tuple[str, ...] = (), token: CancelToken | None = None
) -> Measure | None:
    args = ["ffmpeg", "-hide_banner", "-nostdin"]
    if start > 0:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", str(path)]
    if length is not None:
        args += ["-t", f"{length:.3f}"]
    args += ["-map", "0:a:0", "-af", ",".join([*filters, loudnorm_filter()]), "-f", "null", "-"]
    res = _run(args, timeout=900, token=token)
    return parse_loudnorm(res.stderr.decode(errors="replace"))


def replaygain_gain(integrated: float) -> float:
    return REPLAYGAIN_REFERENCE - integrated


def format_gain(gain: float) -> str:
    return f"{gain:+.2f} dB"


def format_peak(true_peak_db: float) -> str:
    return f"{min(10 ** (true_peak_db / 20), 99.0):.6f}"


def r128_gain(integrated: float) -> int:
    """R128_TRACK_GAIN d'Opus : (−23 − I) en Q7.8, borné à un entier signé 16 bits."""
    return max(-32768, min(32767, round((R128_REFERENCE - integrated) * 256)))


def itunnorm(gain: float, true_peak_db: float) -> str:
    """Sound Check : « XXXXXXXX » ×10, majuscules, chaque champ précédé d'un espace.

    Champs 1-2 : 1000 × 10^(−gain/10) (gauche/droite) ; 3-4 : idem base 2500 ;
    7-8 : crête sur 16 bits ; 5-6 et 9-10 : valeurs neutres usuelles (ignorées par Sound Check).
    """
    scale = 10 ** (-gain / 10)
    v1000 = max(1, min(0xFFFFFFFF, round(1000 * scale)))
    v2500 = max(1, min(0xFFFFFFFF, round(2500 * scale)))
    peak = max(0, min(0x7FFF, round(10 ** (true_peak_db / 20) * 0x7FFF)))
    neutral = 0x00024CA8
    fields = [v1000, v1000, v2500, v2500, neutral, neutral, peak, peak, neutral, neutral]
    return "".join(f" {v:08X}" for v in fields)
