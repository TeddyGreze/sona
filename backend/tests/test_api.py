import io
import json
import shutil

import pytest
from fastapi.testclient import TestClient
from mutagen.id3 import ID3
from PIL import Image

from sona import extract, pipeline, smart
from sona.api import create_app
from sona.config import Settings

INFO = {
    "id": "abc123",
    "title": "Daft Punk - One More Time (Official Video)",
    "uploader": "DaftPunkVEVO",
    "duration": 12,
    "extractor_key": "Youtube",
    "webpage_url": "https://www.youtube.com/watch?v=abc123",
    "chapters": [],
}


def jpeg(w=1280, h=720) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (10, 120, 200)).save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch, opus_source):
    def fake_download(info, dest, on_progress=None, token=None, cookies=None):
        on_progress and on_progress(0.5)
        dst = dest / "source.webm"
        shutil.copy(opus_source, dst)
        return dst

    monkeypatch.setattr(extract, "quick_preview", lambda url: {"title": "prévisualisation", "uploader": "x", "thumbnail": None})
    monkeypatch.setattr(extract, "analyze", lambda url, as_playlist=False, cookies=None: extract.AnalyzeResult("track", dict(INFO)))
    monkeypatch.setattr(extract, "download", fake_download)
    monkeypatch.setattr(extract, "fetch_cover", lambda info: jpeg())
    monkeypatch.setattr(smart, "fetch_sponsorblock", lambda vid: [(0.0, 2.0)])
    app = create_app(Settings(cache_dir=tmp_path / "cache", port=8765))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        yield c


def events(client, path):
    out = []
    with client.stream("GET", path) as res:
        assert res.headers["content-type"].startswith("text/event-stream")
        for line in res.iter_lines():
            if line.startswith("data: "):
                out.append(json.loads(line[6:]))
    return out


def ready_track(client):
    track_id = client.post("/api/tracks", json={"url": "youtu.be/abc123"}).json()["id"]
    states = events(client, f"/api/tracks/{track_id}/events")
    return track_id, states


def test_invalid_url_is_422_with_french_message(client):
    res = client.post("/api/tracks", json={"url": "file:///etc/passwd"})
    assert res.status_code == 422
    assert "http" in res.json()["detail"]


def test_track_flow_until_ready(client):
    track_id, states = ready_track(client)
    assert states[-1]["status"] == "ready"
    final = states[-1]
    assert final["meta"] == {"title": "One More Time", "artist": "Daft Punk", "album": ""}
    assert len(final["peaks"]) == 1600
    assert final["duration"] == pytest.approx(12, abs=0.1)
    assert final["suggestions"][0]["kind"] == "sponsorblock"
    opus = next(f for f in final["formats"] if f["id"] == "opus")
    assert opus["qualities"][0]["id"] == "original"
    flac = next(f for f in final["formats"] if f["id"] == "flac")
    assert "aucun gain" in flac["note"]
    assert final["hasCover"] is True


def test_audio_supports_range_requests(client):
    track_id, _ = ready_track(client)
    res = client.get(f"/api/tracks/{track_id}/audio", headers={"Range": "bytes=0-99"})
    assert res.status_code == 206
    assert len(res.content) == 100
    assert res.headers["content-type"].startswith("audio/webm")


def test_cover_served_as_jpeg(client):
    track_id, _ = ready_track(client)
    res = client.get(f"/api/tracks/{track_id}/cover")
    assert res.status_code == 200 and res.headers["content-type"] == "image/jpeg"


def test_export_invalid_range_is_422(client):
    track_id, _ = ready_track(client)
    res = client.post(f"/api/tracks/{track_id}/export", json={
        "start": 8, "end": 3, "format": "mp3", "quality": "192", "title": "a", "artist": "b",
    })
    assert res.status_code == 422


def test_export_rejects_unknown_format(client):
    track_id, _ = ready_track(client)
    res = client.post(f"/api/tracks/{track_id}/export", json={
        "start": 0, "end": 3, "format": "exe", "quality": "192", "title": "a", "artist": "b",
    })
    assert res.status_code == 422


def test_export_full_flow_with_tags_and_utf8_filename(client, tmp_path):
    track_id, _ = ready_track(client)
    res = client.post(f"/api/tracks/{track_id}/export", json={
        "start": 2, "end": 7, "fadeIn": 0.5, "fadeOut": 1, "format": "mp3", "quality": "192",
        "title": 'Été: "One"?', "artist": "Daft Punk", "album": "", "squareCover": True, "includeCover": True,
    })
    assert res.status_code == 200, res.text
    export_id = res.json()["id"]
    states = events(client, f"/api/exports/{export_id}/events")
    assert states[-1]["status"] == "done", states[-1]
    file_res = client.get(f"/api/exports/{export_id}/file")
    assert file_res.status_code == 200
    disposition = file_res.headers["content-disposition"]
    assert "attachment" in disposition and "filename*=utf-8''" in disposition.lower()
    out = tmp_path / "dl.mp3"
    out.write_bytes(file_res.content)
    tags = ID3(out)
    assert str(tags["TIT2"]) == 'Été: "One"?'
    assert tags.getall("APIC")[0].data[:2] == b"\xff\xd8"


def test_unknown_track_404(client):
    assert client.get("/api/tracks/nope/audio").status_code == 404


def test_cross_origin_post_refused(client):
    res = client.post("/api/tracks", json={"url": "youtu.be/x"}, headers={"Origin": "https://evil.example"})
    assert res.status_code == 403


def test_foreign_host_header_refused(client):
    res = client.get("/api/health", headers={"Host": "evil.example"})
    assert res.status_code == 400


def test_health_lists_checks(client):
    body = client.get("/api/system").json()
    assert {c["name"] for c in body["checks"]} >= {"ffmpeg", "yt-dlp"}


def test_youtube_forced_wait_is_exposed(client, monkeypatch):
    import time

    wait_until = int(time.time()) + 30
    monkeypatch.setattr(
        extract, "analyze", lambda url, as_playlist=False, cookies=None: extract.AnalyzeResult("track", dict(INFO, available_at=wait_until))
    )
    instant_download = extract.download

    def slow_download(*args, **kwargs):
        # Un téléchargement instantané peut s'achever avant que le flux d'événements ne montre l'état « downloading ».
        time.sleep(0.5)
        return instant_download(*args, **kwargs)

    monkeypatch.setattr(extract, "download", slow_download)
    _, states = ready_track(client)
    downloading = [s for s in states if s["status"] == "downloading"]
    assert downloading and downloading[0]["waitUntil"] == wait_until


def batch_body(track_ids, **extra):
    body = {
        "items": [
            {"trackId": t, "start": 0, "end": 5, "fadeIn": 0, "fadeOut": 0, "title": "One More Time", "artist": "Daft Punk", "album": ""}
            for t in track_ids
        ],
        "format": "mp3", "quality": "original", "squareCover": True, "includeCover": True, "numbered": False,
    }
    body.update(extra)
    return body


def test_batch_export_zip_with_collisions_and_cleanup(client, tmp_path):
    import zipfile

    ids = [ready_track(client)[0] for _ in range(2)]
    res = client.post("/api/batches", json=batch_body(ids))
    assert res.status_code == 200, res.text
    batch_id = res.json()["id"]
    states = events(client, f"/api/batches/{batch_id}/events")
    final = states[-1]
    assert final["status"] == "done" and final["progress"] == 1
    assert [i["filename"] for i in final["items"]] == ["Daft Punk - One More Time.mp3", "Daft Punk - One More Time (2).mp3"]

    zip_res = client.get(f"/api/batches/{batch_id}/zip")
    assert zip_res.status_code == 200
    assert "attachment" in zip_res.headers["content-disposition"]
    assert "Sona%20%282%20pistes%29.zip" in zip_res.headers["content-disposition"]
    path = tmp_path / "lot.zip"
    path.write_bytes(zip_res.content)
    with zipfile.ZipFile(path) as zf:
        assert zf.namelist() == ["Daft Punk - One More Time.mp3", "Daft Punk - One More Time (2).mp3"]
        assert all(i.compress_type == zipfile.ZIP_STORED for i in zf.infolist())
    # L'archive est supprimée du disque après l'envoi
    assert not list((tmp_path / "cache").rglob("*.zip"))


def test_batch_numbered_and_single_file_download(client):
    ids = [ready_track(client)[0] for _ in range(2)]
    batch_id = client.post("/api/batches", json=batch_body(ids, numbered=True)).json()["id"]
    final = events(client, f"/api/batches/{batch_id}/events")[-1]
    assert [i["filename"] for i in final["items"]] == ["01 - Daft Punk - One More Time.mp3", "02 - Daft Punk - One More Time.mp3"]
    one = client.get(f"/api/batches/{batch_id}/files/1")
    assert one.status_code == 200 and len(one.content) == final["items"][1]["size"]


def test_batch_failure_is_isolated(client, monkeypatch):
    from sona import audio

    ids = [ready_track(client)[0] for _ in range(2)]
    real_export = audio.export

    def flaky(src, dst, spec, on_progress=None, token=None):
        if spec.start == 1:
            raise audio.AudioError("La conversion a échoué.")
        return real_export(src, dst, spec, on_progress, token)

    monkeypatch.setattr(audio, "export", flaky)
    body = batch_body(ids)
    body["items"][0]["start"] = 1
    batch_id = client.post("/api/batches", json=body).json()["id"]
    final = events(client, f"/api/batches/{batch_id}/events")[-1]
    assert final["status"] == "done"
    assert [i["status"] for i in final["items"]] == ["error", "done"]
    assert final["items"][0]["error"]


def test_batch_rejects_unknown_track(client):
    res = client.post("/api/batches", json=batch_body(["nope"]))
    assert res.status_code == 422


def test_delete_track_cancels_and_forgets(client):
    track_id, _ = ready_track(client)
    assert client.delete(f"/api/tracks/{track_id}").status_code == 204
    assert client.get(f"/api/tracks/{track_id}/audio").status_code == 404


def test_create_track_as_playlist_flag(client, monkeypatch):
    seen = {}

    def fake(url, as_playlist=False, cookies=None):
        seen["as_playlist"] = as_playlist
        return extract.AnalyzeResult("playlist", {"title": "P"}, [{"id": "a", "title": "A", "url": "https://x.com/a"}], is_mix=True)

    monkeypatch.setattr(extract, "analyze", fake)
    track_id = client.post("/api/tracks", json={"url": "youtu.be/abc", "playlist": True}).json()["id"]
    final = events(client, f"/api/tracks/{track_id}/events")[-1]
    assert seen["as_playlist"] is True
    assert final["status"] == "playlist" and final["isMix"] is True


def test_batch_cancel_stops_running_encodes(client, monkeypatch):
    import time as _time

    from sona import audio
    from sona.cancel import Cancelled

    ids = [ready_track(client)[0] for _ in range(2)]
    started = []

    def endless(src, dst, spec, on_progress=None, token=None):
        started.append(spec)
        while not token.cancelled:
            _time.sleep(0.02)
        raise Cancelled()

    monkeypatch.setattr(audio, "export", endless)
    batch_id = client.post("/api/batches", json=batch_body(ids)).json()["id"]
    deadline = _time.monotonic() + 5
    while not started and _time.monotonic() < deadline:
        _time.sleep(0.02)
    assert client.delete(f"/api/batches/{batch_id}").status_code == 204
    final = events(client, f"/api/batches/{batch_id}/events")[-1]
    assert final["status"] == "cancelled"
    assert {i["status"] for i in final["items"]} == {"cancelled"}
    assert client.get(f"/api/batches/{batch_id}/zip").status_code == 422


def test_search_endpoint(client, monkeypatch):
    monkeypatch.setattr(extract, "search", lambda q, limit=8: [{"id": "a", "title": q, "url": "https://www.youtube.com/watch?v=a", "duration": 1, "uploader": "u", "thumbnail": None}])
    res = client.get("/api/search", params={"q": "hello"})
    assert res.status_code == 200
    assert res.json()["results"][0]["title"] == "hello"
    assert client.get("/api/search", params={"q": " "}).status_code == 422


def test_search_endpoint_source_error(client, monkeypatch):
    def boom(q, limit=8):
        raise extract.SourceError("Impossible de joindre le site.")

    monkeypatch.setattr(extract, "search", boom)
    res = client.get("/api/search", params={"q": "zz"})
    assert res.status_code == 502
    assert "joindre" in res.json()["detail"]


def test_hires_peaks_endpoint_is_lazy_and_cached(client):
    track_id, states = ready_track(client)
    # L'ouverture n'a rien calculé : le fichier n'existe qu'après le premier appel.
    from sona.api import create_app  # noqa: F401
    res = client.get(f"/api/tracks/{track_id}/peaks")
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/octet-stream"
    assert res.headers["x-peaks-rate"] == "100"
    assert len(res.content) == pytest.approx(1200, abs=3)
    again = client.get(f"/api/tracks/{track_id}/peaks", headers={"Range": "bytes=0-99"})
    assert again.status_code == 206 and len(again.content) == 100


def test_ready_track_does_not_compute_hires_peaks(client, tmp_path):
    track_id, _ = ready_track(client)
    assert not list((tmp_path / "cache" / track_id).glob("peaks-hires.bin"))
