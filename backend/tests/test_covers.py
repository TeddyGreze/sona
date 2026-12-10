import io

import httpx
import pytest
from PIL import Image

from music import covers
from music.metadata import Http


def jpeg(w, h, color=(200, 20, 20)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG")
    return buf.getvalue()


@pytest.mark.parametrize(
    "url,ok",
    [
        ("https://is1-ssl.mzstatic.com/image/thumb/a/1200x1200bb.jpg", True),
        ("https://cdn-images.dzcdn.net/images/cover/x/1000x1000.jpg", True),
        ("https://coverartarchive.org/release-group/abc/front-1200", True),
        ("https://ia800100.us.archive.org/1/items/mbid/x.jpg", True),
        ("http://is1-ssl.mzstatic.com/a.jpg", False),
        ("https://evil.example/a.jpg", False),
        ("https://evilmzstatic.com/a.jpg", False),
        ("https://mzstatic.com@evil.example/a.jpg", False),
        ("https://127.0.0.1/a.jpg", False),
        ("javascript:alert(1)", False),
    ],
)
def test_allowed_cover_hosts(url, ok):
    assert covers.is_allowed(url) is ok


def test_fetch_caps_size_and_caches(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, content=jpeg(3000, 3000), headers={"content-type": "image/jpeg"})

    http = Http(transport=httpx.MockTransport(handler), min_intervals={})
    store = covers.CoverStore(tmp_path, http)
    url = "https://is1-ssl.mzstatic.com/image/thumb/a/3000x3000bb.jpg"
    data = store.get(url)
    assert Image.open(io.BytesIO(data)).size == (1200, 1200)
    assert store.get(url) == data and len(calls) == 1


def test_fetch_refuses_disallowed_and_broken(tmp_path):
    http = Http(transport=httpx.MockTransport(lambda r: httpx.Response(404)), min_intervals={})
    store = covers.CoverStore(tmp_path, http)
    with pytest.raises(covers.CoverRefused):
        store.get("https://evil.example/a.jpg")
    assert store.get("https://is1-ssl.mzstatic.com/missing.jpg") is None


def test_oversized_cover_download_is_abandoned(tmp_path):
    def handler(request):
        return httpx.Response(200, content=b"\xff" * (20 * 1024 * 1024), headers={"content-type": "image/jpeg"})

    http = Http(transport=httpx.MockTransport(handler), min_intervals={})
    assert covers.CoverStore(tmp_path, http).get("https://is1-ssl.mzstatic.com/huge.jpg") is None


def test_cover_redirect_outside_allowed_hosts_is_refused(tmp_path):
    seen = []

    def handler(request):
        seen.append(request.url.host)
        if request.url.host == "coverartarchive.org":
            return httpx.Response(307, headers={"Location": "https://evil.example/x.jpg"})
        return httpx.Response(200, content=jpeg(100, 100), headers={"content-type": "image/jpeg"})

    http = Http(transport=httpx.MockTransport(handler), min_intervals={})
    assert covers.CoverStore(tmp_path, http).get("https://coverartarchive.org/release-group/x/front-1200") is None
    assert seen == ["coverartarchive.org"]
