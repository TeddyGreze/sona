import json

from fastapi.testclient import TestClient

from music import extract
from music.api import create_app
from music.config import Settings
from music.userdata import UserData

from .test_api import client, events, ready_track  # noqa: F401 (fixture)
from .test_userdata import COOKIES


def test_settings_defaults(client):
    body = client.get("/api/settings").json()
    assert body["cookies"] == {"mode": "none", "usage": "needed", "file": None}


def test_import_cookies_never_returns_content(client):
    res = client.post("/api/settings/cookies", json={"content": COOKIES})
    assert res.status_code == 200
    text = json.dumps(res.json()) + json.dumps(client.get("/api/settings").json())
    for secret in ("abc", "xyz", "f6=40000000", "SID", "sessionid"):
        assert secret not in text
    settings = client.get("/api/settings").json()["cookies"]
    assert settings["mode"] == "file" and settings["file"]["count"] == 4


def test_cookie_file_is_stored_outside_repo_and_not_served(client):
    client.post("/api/settings/cookies", json={"content": COOKIES})
    store = UserData()
    assert store.cookies_path.exists()
    for path in ("/cookies.txt", "/config.json", "/api/settings/cookies", "/../cookies.txt", "/%2e%2e/cookies.txt"):
        res = client.get(path)
        assert res.status_code in (404, 405), path
        assert "SID" not in res.text


def test_invalid_cookie_file_is_422(client):
    res = client.post("/api/settings/cookies", json={"content": "hello"})
    assert res.status_code == 422 and "Netscape" in res.json()["detail"]


def test_delete_cookies_resets_mode(client):
    client.post("/api/settings/cookies", json={"content": COOKIES})
    assert client.delete("/api/settings/cookies").status_code == 204
    assert client.get("/api/settings").json()["cookies"] == {"mode": "none", "usage": "needed", "file": None}


def test_update_usage_and_reject_unknown(client):
    res = client.put("/api/settings", json={"cookies": {"usage": "always"}})
    assert res.json()["cookies"]["usage"] == "always"
    assert client.put("/api/settings", json={"cookies": {"mode": "chrome"}}).status_code == 422


def test_settings_writes_need_same_origin(client):
    res = client.post("/api/settings/cookies", json={"content": COOKIES}, headers={"Origin": "https://evil.example"})
    assert res.status_code == 403


def test_diagnostics(client, monkeypatch):
    def broken(url, as_playlist=False, cookies=None):
        raise extract.SourceError("Ce contenu n'existe plus ou a été supprimé.")

    monkeypatch.setattr(extract, "analyze", broken)
    track_id = client.post("/api/tracks", json={"url": "youtu.be/zzz"}).json()["id"]
    events(client, f"/api/tracks/{track_id}/events")
    body = client.get("/api/system").json()
    names = {c["name"] for c in body["checks"]}
    assert {"ffmpeg", "yt-dlp"} <= names
    assert body["versions"]["ytdlp"]
    assert body["cache"]["bytes"] >= 0
    assert body["errors"][0]["message"].startswith("Ce contenu n'existe plus")
    assert body["errors"][0]["context"] == "https://youtu.be/zzz"


def test_clear_cache_removes_finished_tracks(client):
    track_id, _ = ready_track(client)
    res = client.post("/api/system/cache/clear")
    assert res.status_code == 200 and res.json()["freed"] > 0
    assert client.get(f"/api/tracks/{track_id}/audio").status_code == 404
