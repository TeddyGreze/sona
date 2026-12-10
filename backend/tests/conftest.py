import array
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_user_data(tmp_path_factory, monkeypatch):
    """Aucun test ne lit ni n'écrit le vrai dossier %LOCALAPPDATA%\\Musique."""
    monkeypatch.setenv("MUSIC_DATA_DIR", str(tmp_path_factory.mktemp("userdata")))


def _make_source(path: Path, codec_args: list[str]) -> Path:
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=2",
            "-f", "lavfi", "-i", "sine=f=440:r=48000:d=10",
            "-filter_complex", "[1]aformat=channel_layouts=stereo[s];[0][s]concat=n=2:v=0:a=1",
            *codec_args, str(path),
        ],
        check=True,
    )
    return path


@pytest.fixture(scope="session")
def opus_source(tmp_path_factory) -> Path:
    """12 s : 2 s de silence puis 10 s de sinus 440 Hz, en Opus (comme YouTube)."""
    return _make_source(tmp_path_factory.mktemp("src") / "source.webm", ["-c:a", "libopus", "-b:a", "128k"])


@pytest.fixture(scope="session")
def aac_source(tmp_path_factory) -> Path:
    return _make_source(tmp_path_factory.mktemp("src") / "source.m4a", ["-c:a", "aac", "-b:a", "128k"])


def decode_pcm(path: Path, rate: int = 8000) -> array.array:
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"],
        capture_output=True, check=True,
    ).stdout
    samples = array.array("h")
    samples.frombytes(out)
    return samples


def rms(samples) -> float:
    if not samples:
        return 0.0
    return (sum(s * s for s in samples) / len(samples)) ** 0.5
