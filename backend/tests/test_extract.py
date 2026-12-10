import pytest
from yt_dlp.utils import DownloadError

from music.extract import friendly_error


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
    ],
)
def test_friendly_error(message, expected):
    assert expected in friendly_error(DownloadError(message))


def test_friendly_error_hides_raw_traceback():
    text = friendly_error(DownloadError("ERROR: weird\nTraceback (most recent call last): ..."))
    assert "Traceback" not in text


@pytest.mark.network
def test_analyze_real_youtube_link():
    from music.extract import analyze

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
    from music.extract import oembed_endpoint

    assert host in oembed_endpoint(url)


def test_oembed_endpoint_unknown_platform():
    from music.extract import oembed_endpoint

    assert oembed_endpoint("https://example.bandcamp.com/track/x") is None
