import io
import zipfile

import pytest
from mutagen.id3 import ID3
from PIL import Image

from music import covers, lyrics, metadata
from music.lyrics import Lyrics
from music.metadata import Candidate

from .test_api import batch_body, client, events, ready_track  # noqa: F401

HD = "https://is1-ssl.mzstatic.com/image/thumb/x/1200x1200bb.jpg"
SYNCED = "[00:00.50] It's close to midnight\n[00:03.00] Something evil"


def red_square():
    buf = io.BytesIO()
    Image.new("RGB", (1200, 1200), (220, 10, 10)).save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture
def remote(monkeypatch):
    monkeypatch.setattr(covers.CoverStore, "get", lambda self, url: red_square() if covers.is_allowed(url) else (_ for _ in ()).throw(covers.CoverRefused("x")))
    seen = {}

    def fake_fetch(http, artist, title, album, duration):
        seen["args"] = (artist, title, album, round(duration, 1))
        return Lyrics(plain="It's close to midnight\nSomething evil", synced=SYNCED, duration=5.0)

    monkeypatch.setattr(lyrics, "fetch", fake_fetch)
    return seen


def export_body(**extra):
    body = {"start": 2, "end": 7, "format": "mp3", "quality": "192", "title": "Thriller", "artist": "Michael Jackson",
            "album": "Thriller", "year": "1982", "track": 4, "trackTotal": 9, "genre": "Pop", "coverUrl": HD, "lyrics": "lrc"}
    body.update(extra)
    return body


def run_export(client, track_id, body):
    res = client.post(f"/api/tracks/{track_id}/export", json=body)
    assert res.status_code == 200, res.text
    export_id = res.json()["id"]
    return export_id, events(client, f"/api/exports/{export_id}/events")[-1]


def test_export_with_hd_cover_full_tags_and_synced_lyrics(client, remote, tmp_path):
    track_id, _ = ready_track(client)
    export_id, final = run_export(client, track_id, export_body())
    assert final["status"] == "done" and final["lyrics"] == "synced" and final["lrc"] is True
    assert remote["args"] == ("Michael Jackson", "Thriller", "Thriller", 5.0)
    out = tmp_path / "a.mp3"
    out.write_bytes(client.get(f"/api/exports/{export_id}/file").content)
    t = ID3(out)
    assert str(t["TDRC"]) == "1982" and str(t["TRCK"]) == "4/9"
    cover = Image.open(io.BytesIO(t.getall("APIC")[0].data))
    assert cover.size == (1200, 1200) and cover.getpixel((600, 600))[0] > 180  # pochette HD (rouge), pas la miniature
    assert t.getall("SYLT") and "[" not in t.getall("USLT")[0].text
    lrc = client.get(f"/api/exports/{export_id}/lrc")
    assert lrc.status_code == 200 and "attachment" in lrc.headers["content-disposition"]
    assert "Michael Jackson - Thriller.lrc" in lrc.headers["content-disposition"].replace("%20", " ")
    assert "[00:00.50]It's close to midnight" in lrc.text


def test_mismatched_duration_gives_plain_lyrics_and_no_lrc(client, remote):
    track_id, _ = ready_track(client)
    export_id, final = run_export(client, track_id, export_body(end=11))  # 9 s contre 5 s : hors tolérance
    assert final["lyrics"] == "plain" and final["lrc"] is False
    assert client.get(f"/api/exports/{export_id}/lrc").status_code == 404


def test_without_cover_url_uses_source_thumbnail(client, remote, tmp_path):
    track_id, _ = ready_track(client)
    export_id, _ = run_export(client, track_id, export_body(coverUrl=None, lyrics="off"))
    out = tmp_path / "b.mp3"
    out.write_bytes(client.get(f"/api/exports/{export_id}/file").content)
    cover = Image.open(io.BytesIO(ID3(out).getall("APIC")[0].data))
    assert cover.getpixel((300, 300))[2] > 150  # miniature d'origine (bleue)
    assert not ID3(out).getall("USLT")


def test_disallowed_cover_url_is_rejected(client):
    track_id, _ = ready_track(client)
    res = client.post(f"/api/tracks/{track_id}/export", json=export_body(coverUrl="https://evil.example/x.jpg"))
    assert res.status_code == 422


def test_batch_zip_has_lrc_next_to_audio(client, remote, tmp_path):
    ids = [ready_track(client)[0] for _ in range(2)]
    body = batch_body(ids, lyrics="lrc")
    for i in body["items"]:
        i.update(start=2, end=7, coverUrl=HD)
    batch_id = client.post("/api/batches", json=body).json()["id"]
    final = events(client, f"/api/batches/{batch_id}/events")[-1]
    assert final["items"][0]["lrcName"] == "Daft Punk - One More Time.lrc"
    path = tmp_path / "lot.zip"
    path.write_bytes(client.get(f"/api/batches/{batch_id}/zip").content)
    with zipfile.ZipFile(path) as zf:
        assert sorted(zf.namelist()) == sorted([
            "Daft Punk - One More Time.mp3", "Daft Punk - One More Time.lrc",
            "Daft Punk - One More Time (2).mp3", "Daft Punk - One More Time (2).lrc",
        ])
    assert client.get(f"/api/batches/{batch_id}/files/1/lrc").status_code == 200


def test_matches_endpoint_uses_selection_duration(client, monkeypatch):
    seen = {}

    def fake(http, title, artist, duration, sources=("itunes", "deezer"), query=None, limit=5):
        seen.update(title=title, artist=artist, duration=duration, sources=sources, query=query)
        return [Candidate(source="itunes", id="1", title="Thriller", artist="Michael Jackson", cover=HD, confidence="sure", score=0.97)]

    monkeypatch.setattr(metadata, "find_matches", fake)
    track_id, _ = ready_track(client)
    res = client.get(f"/api/tracks/{track_id}/matches", params={"title": "Thriller", "artist": "Michael Jackson", "start": 2, "end": 9.5})
    body = res.json()
    assert body["candidates"][0]["sourceLabel"] == "Apple Music"
    assert seen["duration"] == pytest.approx(7.5) and seen["sources"] == ("itunes", "deezer")


def test_fingerprint_requires_key_then_works(client, monkeypatch):
    track_id, _ = ready_track(client)
    res = client.post(f"/api/tracks/{track_id}/fingerprint", json={"start": 2, "end": 12})
    assert res.status_code == 409 and "AcoustID" in res.json()["detail"]
    client.put("/api/settings", json={"metadata": {"acoustidKey": "abcd1234efgh"}})
    monkeypatch.setattr(metadata, "acoustid_matches", lambda http, fp, dur, key, title="", artist="": [
        Candidate(source="musicbrainz", id="r|g", title="Thriller", artist="Michael Jackson", confidence="sure", score=0.95)])
    res = client.post(f"/api/tracks/{track_id}/fingerprint", json={"start": 2, "end": 12})
    assert res.status_code == 200 and res.json()["candidates"][0]["sourceLabel"] == "MusicBrainz"


def test_metadata_settings_mask_the_key(client):
    client.put("/api/settings", json={"metadata": {"acoustidKey": "abcd1234efgh", "deezer": False}})
    body = client.get("/api/settings").json()["metadata"]
    assert body == {"itunes": True, "deezer": False, "lrclib": True, "acoustid": {"configured": True, "hint": "…efgh"}}
    assert "abcd1234" not in str(client.get("/api/settings").json())


def test_cover_proxy_endpoint(client, remote):
    res = client.get("/api/covers", params={"url": HD})
    assert res.status_code == 200 and res.headers["content-type"] == "image/jpeg"
    assert client.get("/api/covers", params={"url": "https://evil.example/x.jpg"}).status_code == 422
