import io
import zipfile

import mutagen
import pytest
from mutagen.id3 import ID3

from music import audio, loudness

from .test_api import batch_body, client, events, ready_track  # noqa: F401


def body(**extra):
    b = {"start": 2.5, "end": 11.5, "format": "mp3", "quality": "192", "title": "T", "artist": "A", "loudness": "normalize"}
    b.update(extra)
    return b


def export(client, track_id, b):
    res = client.post(f"/api/tracks/{track_id}/export", json=b)
    assert res.status_code == 200, res.text
    export_id = res.json()["id"]
    return export_id, events(client, f"/api/exports/{export_id}/events")[-1]


def download(client, export_id, path):
    path.write_bytes(client.get(f"/api/exports/{export_id}/file").content)
    return path


def test_normalize_reaches_minus_14_lufs_and_keeps_sample_rate(client, tmp_path):
    track_id, _ = ready_track(client)
    export_id, final = export(client, track_id, body())
    assert final["status"] == "done", final
    info = final["loudness"]
    assert info["mode"] == "normalize" and info["applied"] is True and "limited" not in info
    out = download(client, export_id, tmp_path / "n.mp3")
    m = loudness.measure(out)
    assert m.integrated == pytest.approx(-14.0, abs=1.0)
    assert m.true_peak <= -0.5
    assert audio.probe(out).sample_rate == 48000  # loudnorm passerait sinon à 192 kHz


def test_normalize_silent_selection_falls_back_without_failing(client):
    track_id, _ = ready_track(client)
    _, final = export(client, track_id, body(start=0, end=1.8))
    assert final["status"] == "done"
    assert final["loudness"]["applied"] is False
    assert "court" in final["loudness"]["note"]  # 1,8 s : sous le minimum de 3 s


def test_normalize_refuses_original_quality(client):
    track_id, _ = ready_track(client)
    res = client.post(f"/api/tracks/{track_id}/export", json=body(format="opus", quality="original"))
    assert res.status_code == 422 and "ré-encodage" in res.json()["detail"]


def test_replaygain_keeps_stream_copy_and_writes_r128(client, tmp_path):
    track_id, _ = ready_track(client)
    export_id, final = export(client, track_id, body(format="opus", quality="original", loudness="replaygain"))
    assert final["status"] == "done" and final["loudness"]["applied"] is True
    out = download(client, export_id, tmp_path / "r.opus")
    f = mutagen.File(out)
    assert int(f["R128_TRACK_GAIN"][0]) != 0 and "REPLAYGAIN_TRACK_GAIN" not in f
    assert audio.probe(out).codec == "opus"


def test_replaygain_not_available_in_wav(client):
    track_id, _ = ready_track(client)
    _, final = export(client, track_id, body(format="wav", quality="lossless", loudness="replaygain"))
    assert final["status"] == "done" and final["loudness"]["applied"] is False
    assert "WAV" in final["loudness"]["note"]


def test_batch_replaygain_tags_in_zip(client, tmp_path):
    ids = [ready_track(client)[0] for _ in range(2)]
    b = batch_body(ids, loudness="replaygain", quality="192")
    for item in b["items"]:
        item.update(start=2.5, end=11.5)
    batch_id = client.post("/api/batches", json=b).json()["id"]
    final = events(client, f"/api/batches/{batch_id}/events")[-1]
    assert all(i["loudness"]["applied"] for i in final["items"])
    z = tmp_path / "l.zip"
    z.write_bytes(client.get(f"/api/batches/{batch_id}/zip").content)
    with zipfile.ZipFile(z) as zf:
        first = zf.namelist()[0]
        tags = ID3(io.BytesIO(zf.read(first)))
        assert str(tags["TXXX:REPLAYGAIN_TRACK_GAIN"]).endswith(" dB")
        assert tags.getall("COMM:iTunNORM:eng")


def test_batch_normalize_with_original_falls_back_to_encoder(client):
    ids = [ready_track(client)[0]]
    b = batch_body(ids, loudness="normalize", format="opus", quality="original")
    b["items"][0].update(start=2.5, end=11.5)
    res = client.post("/api/batches", json=b)
    assert res.status_code == 200
    final = events(client, f"/api/batches/{res.json()['id']}/events")[-1]
    assert final["items"][0]["status"] == "done" and final["items"][0]["loudness"]["applied"] is True


def test_normalize_too_short_selection_falls_back(client):
    track_id, _ = ready_track(client)
    _, final = export(client, track_id, body(start=3.0, end=5.5))
    assert final["status"] == "done" and final["loudness"]["applied"] is False
    assert "court" in final["loudness"]["note"]



def test_normalize_long_silence_falls_back(tmp_path):
    import subprocess

    from music import pipeline
    from music.cancel import CancelToken

    silent = tmp_path / "silence.webm"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "anullsrc=r=48000:cl=stereo:d=6", "-c:a", "libopus", str(silent)], check=True)
    track = pipeline.Track(url="x", dir=tmp_path, source=silent, probe=audio.probe(silent))
    spec, info = pipeline._normalized_spec(track, audio.ExportSpec(0, 5.5, "mp3", "192"), CancelToken())
    assert info["applied"] is False and "silencieux" in info["note"]
    assert spec.extra_filters == ()
