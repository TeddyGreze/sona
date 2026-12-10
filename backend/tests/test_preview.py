"""Pré-écoute de repli : copie lisible par la WebView quand elle ne sait pas lire la source (WebM/Opus sous
WebKitGTK sans GStreamer complet, cas limites de WKWebView)."""

import json
import subprocess

import pytest

from sona import audio

from .test_api import client, ready_track  # noqa: F401


def codec_of(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)["streams"][0]["codec_name"]


def test_track_state_describes_the_source_for_canplaytype(client):
    _, states = ready_track(client)
    assert states[-1]["source"]["mime"] == 'audio/webm; codecs="opus"'


@pytest.mark.parametrize(("fmt", "mime", "codec"), [
    ("m4a", "audio/mp4", "aac"),
    ("ogg", "audio/ogg", "opus"),
    ("wav", "audio/wav", "pcm_s16le"),
])
def test_fallback_copy_is_transcoded(client, tmp_path, fmt, mime, codec):
    track_id, _ = ready_track(client)
    res = client.get(f"/api/tracks/{track_id}/audio?format={fmt}")
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith(mime)
    out = tmp_path / f"p.{fmt}"
    out.write_bytes(res.content)
    assert codec_of(out) == codec


def test_fallback_copy_is_made_once(client, monkeypatch):
    track_id, _ = ready_track(client)
    calls = []
    real = audio.make_preview
    monkeypatch.setattr(audio, "make_preview", lambda *a, **k: calls.append(1) or real(*a, **k))
    for _ in range(3):
        assert client.get(f"/api/tracks/{track_id}/audio?format=ogg").status_code == 200
    assert len(calls) == 1


def test_fallback_supports_seeking(client):
    track_id, _ = ready_track(client)
    client.get(f"/api/tracks/{track_id}/audio?format=wav")
    res = client.get(f"/api/tracks/{track_id}/audio?format=wav", headers={"range": "bytes=100-199"})
    assert res.status_code == 206 and len(res.content) == 100


def test_unknown_fallback_format_is_refused(client):
    track_id, _ = ready_track(client)
    assert client.get(f"/api/tracks/{track_id}/audio?format=exe").status_code == 422


def test_source_is_still_served_untouched_by_default(client):
    track_id, _ = ready_track(client)
    res = client.get(f"/api/tracks/{track_id}/audio")
    assert res.headers["content-type"] == "audio/webm"
