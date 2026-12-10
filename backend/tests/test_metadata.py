import json
import time

import httpx
import pytest

from music import metadata
from music.metadata import Candidate, Http, RateLimiter, score_candidate

ITUNES = {"results": [
    {"trackId": 269573303, "trackName": "Thriller", "artistName": "Michael Jackson", "collectionName": "Thriller",
     "releaseDate": "1982-11-29T08:00:00Z", "trackNumber": 4, "trackCount": 9, "discNumber": 1,
     "primaryGenreName": "Pop", "trackTimeMillis": 358807,
     "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/Music115/v4/x/074643811224.jpg/100x100bb.jpg"},
    {"trackId": 2, "trackName": "Thriller (Live)", "artistName": "Some Cover Band", "collectionName": "Live",
     "releaseDate": "2010-01-01T00:00:00Z", "trackTimeMillis": 401000, "artworkUrl100": "https://is1-ssl.mzstatic.com/a/100x100bb.jpg"},
]}
DEEZER = {"data": [{"id": 555639, "title": "Thriller", "duration": 358, "artist": {"name": "Michael Jackson"},
                    "album": {"title": "Thriller 25 Super Deluxe Edition", "cover_xl": "https://cdn-images.dzcdn.net/images/cover/92/1000x1000-000000-80-0-0.jpg"}}]}
DEEZER_TRACK = {"isrc": "USSM19902989", "track_position": 4, "disk_number": 1, "release_date": "2008-02-08"}


def make_http(handler, **limits):
    seen = []

    def wrapped(request: httpx.Request):
        seen.append(request)
        return handler(request)

    http = Http(transport=httpx.MockTransport(wrapped), min_intervals=limits or {})
    return http, seen


def router(request):
    host, path = request.url.host, request.url.path
    if host == "itunes.apple.com":
        return httpx.Response(200, json=ITUNES)
    if host == "api.deezer.com" and path == "/search":
        return httpx.Response(200, json=DEEZER)
    if host == "api.deezer.com" and path.startswith("/track/"):
        return httpx.Response(200, json=DEEZER_TRACK)
    return httpx.Response(404)


def test_user_agent_is_explicit_and_generic():
    http, seen = make_http(router)
    metadata.itunes_search(http, "michael jackson thriller")
    ua = seen[0].headers["user-agent"]
    assert ua.startswith("Musique/") and "@" not in ua


def test_itunes_parsing_and_hd_cover_capped_at_1200():
    http, _ = make_http(router)
    c = metadata.itunes_search(http, "x")[0]
    assert (c.title, c.artist, c.album, c.year, c.track, c.track_total, c.disc, c.genre) == (
        "Thriller", "Michael Jackson", "Thriller", "1982", 4, 9, 1, "Pop")
    assert c.duration == pytest.approx(358.8, abs=0.1)
    assert c.cover.endswith("/1200x1200bb.jpg") and c.source == "itunes"


def test_deezer_parsing_with_details():
    http, _ = make_http(router)
    c = metadata.deezer_search(http, "x")[0]
    assert (c.title, c.artist, c.cover) == ("Thriller", "Michael Jackson", DEEZER["data"][0]["album"]["cover_xl"])
    detailed = metadata.deezer_details(http, c)
    assert (detailed.isrc, detailed.track, detailed.disc, detailed.year) == ("USSM19902989", 4, 1, "2008")


def test_find_matches_ranks_and_flags_sure_match():
    http, _ = make_http(router)
    matches = metadata.find_matches(http, title="Thriller", artist="Michael Jackson", duration=358, sources=("itunes", "deezer"))
    assert matches[0].title == "Thriller" and matches[0].confidence == "sure"
    # iTunes d'abord à score égal : année d'origine et numéro de piste plus fiables
    assert matches[0].source == "itunes"
    assert all(m.title != "Thriller (Live)" or m.confidence != "sure" for m in matches)


def test_find_matches_survives_a_failing_source():
    def flaky(request):
        if request.url.host == "api.deezer.com":
            return httpx.Response(500)
        return router(request)

    http, _ = make_http(flaky)
    matches = metadata.find_matches(http, title="Thriller", artist="Michael Jackson", duration=358, sources=("itunes", "deezer"))
    assert matches and matches[0].source == "itunes"


def test_results_are_cached():
    http, seen = make_http(router)
    metadata.itunes_search(http, "same")
    metadata.itunes_search(http, "same")
    assert len(seen) == 1


def test_rate_limiter_spaces_calls():
    limiter = RateLimiter(0.2)
    start = time.monotonic()
    for _ in range(3):
        limiter.wait()
    assert time.monotonic() - start >= 0.38


def cand(title, artist, duration):
    return Candidate(source="itunes", id="1", title=title, artist=artist, duration=duration)


@pytest.mark.parametrize(
    "candidate,title,artist,duration,expected",
    [
        (cand("Thriller", "Michael Jackson", 358), "Thriller", "Michael Jackson", 357, "sure"),
        (cand("Alors On Danse", "Stromae", 206), "Alors on danse", "Stromae", 205, "sure"),
        (cand("One More Time", "Daft Punk", 320), "One More Time", "Daft Punk", 236, "likely"),
        (cand("Thriller", "Some Cover Band", 358), "Thriller", "Michael Jackson", 358, "weak"),
        (cand("Hello", "Adele", 295), "One More Time", "Daft Punk", 320, "weak"),
        (cand("Get Lucky (feat. Pharrell Williams)", "Daft Punk, Pharrell Williams", 248), "Get Lucky", "Daft Punk", 248, "sure"),
    ],
)
def test_confidence(candidate, title, artist, duration, expected):
    assert score_candidate(candidate, title, artist, duration).confidence == expected


def test_duration_unknown_still_scores():
    c = score_candidate(cand("Thriller", "Michael Jackson", None), "Thriller", "Michael Jackson", None)
    assert c.confidence in ("sure", "likely")


ACOUSTID = {"status": "ok", "results": [{"id": "x", "score": 0.97, "recordings": [{
    "id": "rec-1", "title": "Thriller", "duration": 357, "artists": [{"name": "Michael Jackson"}],
    "releasegroups": [{"id": "rg-single", "title": "Thriller", "type": "Single"}, {"id": "rg-album", "title": "Thriller", "type": "Album"}],
}]}]}
MB_RG = {"id": "rg-album", "title": "Thriller", "first-release-date": "1982-11-30"}


def acoustid_router(request):
    if request.url.host == "api.acoustid.org":
        body = dict(httpx.QueryParams(request.content.decode()))
        if body.get("client") != "good-key":
            return httpx.Response(400, json={"status": "error", "error": {"code": 4, "message": "invalid API key"}})
        return httpx.Response(200, json=ACOUSTID)
    if request.url.host == "musicbrainz.org":
        return httpx.Response(200, json=MB_RG)
    return httpx.Response(404)


def test_acoustid_lookup_prefers_album_and_adds_year():
    http, seen = make_http(acoustid_router)
    matches = metadata.acoustid_matches(http, "FP", 357, "good-key", title="Thriller", artist="Michael Jackson")
    c = matches[0]
    assert (c.source, c.title, c.artist, c.album, c.year) == ("musicbrainz", "Thriller", "Michael Jackson", "Thriller", "1982")
    assert c.cover == "https://coverartarchive.org/release-group/rg-album/front-1200"
    assert c.confidence == "sure"
    mb = [r for r in seen if r.url.host == "musicbrainz.org"][0]
    assert mb.headers["user-agent"].startswith("Musique/")


def test_acoustid_bad_key_has_clear_message():
    http, _ = make_http(acoustid_router)
    with pytest.raises(metadata.LookupFailed, match="clé AcoustID"):
        metadata.acoustid_matches(http, "FP", 357, "bad-key")


def test_musicbrainz_is_limited_to_one_request_per_second():
    assert metadata.DEFAULT_INTERVALS["musicbrainz.org"] >= 1.0
