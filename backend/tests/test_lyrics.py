import httpx
import pytest

from music import lyrics
from music.metadata import Http

SYNCED = "[ar: Michael Jackson]\r\n[00:58.87] It's close to midnight\r\n[01:01.35] Something evil's lurkin'\r\n[02:00.00][03:00.5] Thriller night\r\n"
PLAIN = "It's close to midnight\r\nSomething evil's lurkin'\r\nThriller night"


def test_parse_lrc():
    assert lyrics.parse_lrc(SYNCED) == [
        (58870, "It's close to midnight"),
        (61350, "Something evil's lurkin'"),
        (120000, "Thriller night"),
        (180500, "Thriller night"),
    ]


def test_strip_timestamps():
    assert lyrics.strip_timestamps(SYNCED) == "It's close to midnight\nSomething evil's lurkin'\nThriller night"


def test_choose_keeps_sync_only_when_durations_match():
    lyr = lyrics.Lyrics(plain=PLAIN, synced=SYNCED, duration=357.0)
    kept = lyrics.choose(lyr, 358.5).synced
    assert "[00:58.87] It's close to midnight" in kept and "\r" not in kept
    late = lyrics.choose(lyr, 362.0)
    assert late.synced is None and late.plain.startswith("It's close")
    assert "\r" not in late.plain


def test_choose_derives_plain_from_synced():
    assert lyrics.choose(lyrics.Lyrics(plain="", synced=SYNCED, duration=357), 357).plain.startswith("It's close")


def test_lrc_document_has_headers_and_lines():
    doc = lyrics.lrc_document(SYNCED, title="Thriller", artist="Michael Jackson", album="Thriller", duration=357.2)
    lines = doc.splitlines()
    assert lines[:4] == ["[ti:Thriller]", "[ar:Michael Jackson]", "[al:Thriller]", "[length:05:57]"]
    assert "[00:58.87]It's close to midnight" in lines and "\r" not in doc


def router(request):
    if request.url.path == "/api/get":
        if request.url.params["track_name"] == "Thriller":
            return httpx.Response(200, json={"duration": 357.0, "plainLyrics": PLAIN, "syncedLyrics": SYNCED, "instrumental": False})
        return httpx.Response(404, json={"code": 404})
    if request.url.path == "/api/search":
        return httpx.Response(200, json=[
            {"trackName": "Song", "artistName": "A", "duration": 100.0, "plainLyrics": "far", "syncedLyrics": None, "instrumental": False},
            {"trackName": "Song", "artistName": "A", "duration": 201.0, "plainLyrics": "close", "syncedLyrics": "[00:01.00] close", "instrumental": False},
        ])
    return httpx.Response(404)


def make_http():
    seen = []

    def handler(request):
        seen.append(request)
        return router(request)

    return Http(transport=httpx.MockTransport(handler), min_intervals={}), seen


def test_fetch_exact_then_search_fallback():
    http, seen = make_http()
    exact = lyrics.fetch(http, artist="Michael Jackson", title="Thriller", album="Thriller", duration=357)
    assert exact.synced == SYNCED and exact.duration == 357.0
    assert seen[0].headers["user-agent"].startswith("Musique/")
    near = lyrics.fetch(http, artist="A", title="Song", album="", duration=200)
    assert near.plain == "close" and near.duration == 201.0


def test_fetch_none_when_nothing_found():
    http, _ = make_http()
    assert lyrics.fetch(http, artist="", title="", album="", duration=10) is None
