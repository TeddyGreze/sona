import pytest

from music import extract
from music.search import SearchService
from music.validation import InvalidInput

ENTRIES = [
    {"id": "abc", "title": "Daft Punk - One More Time (Official Video)", "url": "https://www.youtube.com/watch?v=abc",
     "ie_key": "Youtube", "channel": "Daft Punk", "duration": 322,
     "thumbnails": [{"url": "https://i.ytimg.com/vi/abc/default.jpg"}, {"url": "https://i.ytimg.com/vi/abc/hqdefault.jpg"}]},
    {"id": "def", "title": "Live", "url": "def", "ie_key": "Youtube", "uploader": "Someone", "duration": None, "thumbnails": []},
]


class FakeYDL:
    calls: list[str] = []

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, query, download=False):
        FakeYDL.calls.append(query)
        return {"_type": "playlist", "entries": ENTRIES}


@pytest.fixture
def fake_ydl(monkeypatch):
    FakeYDL.calls = []
    monkeypatch.setattr(extract.yt_dlp, "YoutubeDL", FakeYDL)
    return FakeYDL


def test_search_maps_results(fake_ydl):
    results = extract.search("daft punk one more time", limit=8)
    assert fake_ydl.calls == ["ytsearch8:daft punk one more time"]
    assert results[0] == {
        "id": "abc", "title": "Daft Punk - One More Time (Official Video)", "url": "https://www.youtube.com/watch?v=abc",
        "duration": 322, "uploader": "Daft Punk", "thumbnail": "https://i.ytimg.com/vi/abc/hqdefault.jpg",
    }
    assert results[1]["url"] == "https://www.youtube.com/watch?v=def"


@pytest.mark.parametrize("query", ["", "   ", "x" * 201])
def test_search_rejects_bad_queries(query):
    with pytest.raises(InvalidInput):
        SearchService().search(query)


def test_search_cleans_control_characters(fake_ydl):
    SearchService().search("  daft\x00 punk\n ")
    assert fake_ydl.calls == ["ytsearch8:daft punk"]


def test_search_is_cached_case_insensitively(fake_ydl):
    service = SearchService()
    first = service.search("Daft Punk")
    second = service.search("daft punk ")
    assert first == second
    assert len(fake_ydl.calls) == 1


def test_search_cache_expires(fake_ydl):
    now = [1000.0]
    service = SearchService(ttl_s=600, clock=lambda: now[0])
    service.search("a")
    now[0] += 601
    service.search("a")
    assert len(fake_ydl.calls) == 2


def test_search_prefers_small_thumbnail(fake_ydl, monkeypatch):
    entry = dict(ENTRIES[0], thumbnails=[
        {"url": "https://i.ytimg.com/a/hq720-small.jpg", "width": 360},
        {"url": "https://i.ytimg.com/a/hq720-large.jpg", "width": 720},
    ])
    monkeypatch.setattr(FakeYDL, "extract_info", lambda self, q, download=False: {"entries": [entry]})
    assert extract.search("x")[0]["thumbnail"] == "https://i.ytimg.com/a/hq720-small.jpg"


def test_degraded_results_without_channels_are_not_cached(fake_ydl, monkeypatch):
    bare = [dict(e, channel=None, uploader=None) for e in ENTRIES]
    monkeypatch.setattr(FakeYDL, "extract_info", lambda self, q, download=False: (FakeYDL.calls.append(q), {"entries": bare})[1])
    service = SearchService()
    service.search("a")
    service.search("a")
    assert len(fake_ydl.calls) == 2
