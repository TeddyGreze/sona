import pytest
from yt_dlp.utils import DownloadError

from sona.extract import friendly_error


@pytest.mark.parametrize(
    "message,expected",
    [
        ("ERROR: [youtube] abc: Private video. Sign in if you've been granted access", "privée"),
        ("ERROR: [youtube] abc: Video unavailable", "n'existe plus"),
        ("ERROR: [youtube] aaaaaaaaaaa: This video is unavailable", "n'existe plus"),
        ("ERROR: [vimeo] 1: The web client only works when logged-in. Use --cookies", "connexion au site"),
        ("ERROR: [youtube] abc: The uploader has not made this video available in your country", "pays"),
        ("ERROR: Unsupported URL: https://example.com/", "pas pris en charge"),
        ("ERROR: [youtube] abc: Sign in to confirm your age", "âge"),
        ("ERROR: [youtube] abc: Sign in to confirm you’re not a bot", "anti-robot"),
        ("ERROR: Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>", "connexion"),
        ("ERROR: [youtube] abc: Join this channel to get access to members-only content", "membres"),
        ("ERROR: something totally unexpected", "Impossible de récupérer"),
        ("ERROR: [generic] Example: Unable to download webpage: HTTP Error 403: Forbidden (caused by <HTTPError 403: Forbidden>)",
         "refusé l'accès"),
        ("ERROR: [soundcloud] x: Unable to download JSON metadata: HTTP Error 429: Too Many Requests", "trop de demandes"),
    ],
)
def test_friendly_error(message, expected):
    assert expected in friendly_error(DownloadError(message))


def test_friendly_error_hides_raw_traceback():
    text = friendly_error(DownloadError("ERROR: weird\nTraceback (most recent call last): ..."))
    assert "Traceback" not in text


@pytest.mark.network
def test_analyze_real_youtube_link():
    from sona.extract import analyze

    result = analyze("https://www.youtube.com/watch?v=jNQXAC9IVRw")
    assert result.kind == "track"
    assert result.info["duration"] > 10


@pytest.mark.parametrize(
    "url,host",
    [
        ("https://www.youtube.com/watch?v=abc", "www.youtube.com/oembed"),
        ("https://youtu.be/abc", "www.youtube.com/oembed"),
        ("https://music.youtube.com/watch?v=abc", "www.youtube.com/oembed"),
        ("https://soundcloud.com/artist/track", "soundcloud.com/oembed"),
        ("https://vimeo.com/123", "vimeo.com/api/oembed.json"),
        ("https://www.tiktok.com/@u/video/1", "www.tiktok.com/oembed"),
    ],
)
def test_oembed_endpoint_known_platforms(url, host):
    from sona.extract import oembed_endpoint

    assert host in oembed_endpoint(url)


def test_oembed_endpoint_unknown_platform():
    from sona.extract import oembed_endpoint

    assert oembed_endpoint("https://example.bandcamp.com/track/x") is None


def test_progress_hook_raises_when_cancelled():
    from yt_dlp.utils import DownloadCancelled

    from sona.cancel import CancelToken
    from sona.extract import _progress_hook

    seen = []
    token = CancelToken()
    hook = _progress_hook(seen.append, token)
    hook({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100})
    assert seen == [0.5]
    token.cancel()
    with pytest.raises(DownloadCancelled):
        hook({"status": "downloading", "downloaded_bytes": 60, "total_bytes": 100})


@pytest.mark.parametrize(
    "list_id,expected",
    [("RDdQw4w9WgXcQ", True), ("RDMMdQw4w9WgXcQ", True), ("RDCLAK5uy_kmPRjHDECIcuVwnKsx", False), ("PL123", False)],
)
def test_is_mix(list_id, expected):
    from sona.extract import is_mix

    assert is_mix(list_id) is expected


def test_playlist_hint_keeps_watch_url_for_mixes():
    from sona.extract import _playlist_hint

    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDdQw4w9WgXcQ"
    assert _playlist_hint(url) == url
    assert _playlist_hint("https://www.youtube.com/watch?v=a&list=PL1") == "https://www.youtube.com/playlist?list=PL1"


def test_analyze_as_playlist_caps_mixes(monkeypatch):
    from sona import extract

    captured = {}

    class FakeYDL:
        def __init__(self, opts):
            captured.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            return {"_type": "playlist", "title": "Mix", "entries": [{"id": "a", "url": "https://www.youtube.com/watch?v=a", "title": "A"}]}

    monkeypatch.setattr(extract.yt_dlp, "YoutubeDL", FakeYDL)
    result = extract.analyze("https://www.youtube.com/watch?v=x&list=RDx", as_playlist=True)
    assert result.kind == "playlist" and result.is_mix
    assert captured["noplaylist"] is False and captured["playlistend"] == extract.MIX_MAX_ENTRIES


def test_progress_hook_stops_oversized_downloads():
    from sona.extract import TooLarge, _progress_hook

    hook = _progress_hook(None, None, max_bytes=1000)
    hook({"status": "downloading", "downloaded_bytes": 900})
    with pytest.raises(TooLarge):
        hook({"status": "downloading", "downloaded_bytes": 1001})


def test_endless_stream_becomes_a_clear_error(monkeypatch, tmp_path):
    from sona import extract

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def process_ie_result(self, info, download=True):
            assert self.opts["max_filesize"] == extract.MAX_DOWNLOAD_BYTES  # formats trop gros écartés d'emblée
            (tmp_path / "source.mp3.part").write_bytes(b"x")
            for hook in self.opts["progress_hooks"]:
                hook({"status": "downloading", "downloaded_bytes": extract.MAX_DOWNLOAD_BYTES + 1})

    monkeypatch.setattr(extract.yt_dlp, "YoutubeDL", FakeYDL)
    with pytest.raises(extract.SourceError, match="trop volumineux"):
        extract.download({"id": "radio"}, tmp_path)
    assert not list(tmp_path.glob("*.part"))  # le fichier partiel est supprimé
