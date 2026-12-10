import io
import shutil
import threading
import time

import pytest
from yt_dlp.utils import DownloadError

from music import extract, pipeline, smart
from music.config import Settings
from music.jobs import JobStore
from music.userdata import UserData

from .test_userdata import COOKIES

INFO = {"id": "abc", "title": "A - B", "uploader": "x", "duration": 12, "extractor_key": "Youtube", "chapters": []}


@pytest.mark.parametrize(
    "message,auth",
    [
        ("ERROR: [youtube] x: Sign in to confirm your age. This video may be inappropriate", True),
        ("ERROR: [youtube] x: Sign in to confirm you’re not a bot", True),
        ("ERROR: [Instagram] x: Requested content is not available, rate-limit reached or login required", True),
        ("ERROR: [youtube] x: Join this channel to get access to members-only content", True),
        ("ERROR: [vimeo] 1: The web client only works when logged-in", True),
        ("ERROR: [youtube] x: Video unavailable", False),
        ("ERROR: Unsupported URL: https://example.com", False),
    ],
)
def test_needs_auth(message, auth):
    assert extract.needs_auth(DownloadError(message)) is auth


def test_cookie_options(tmp_path):
    store = UserData(tmp_path)
    assert extract.cookie_options(store) is None
    store.update(cookies_mode="firefox")
    assert extract.cookie_options(store) == {"cookiesfrombrowser": ("firefox",)}
    store.update(cookies_mode="file")
    assert extract.cookie_options(store) is None  # mode fichier mais aucun fichier importé
    store.import_cookies(COOKIES)
    opts = extract.cookie_options(store)
    assert isinstance(opts["cookiefile"], io.StringIO)


@pytest.fixture
def calls(monkeypatch, opus_source):
    seen = {"analyze": [], "download": []}

    def analyze(url, as_playlist=False, cookies=None):
        seen["analyze"].append(cookies is not None)
        if cookies is None:
            raise extract.SourceError("Ce contenu est soumis à une limite d'âge.", auth=True)
        return extract.AnalyzeResult("track", dict(INFO))

    def download(info, dest, on_progress=None, token=None, cookies=None):
        seen["download"].append(cookies is not None)
        dst = dest / "source.webm"
        shutil.copy(opus_source, dst)
        return dst

    monkeypatch.setattr(extract, "quick_preview", lambda url: None)
    monkeypatch.setattr(extract, "analyze", analyze)
    monkeypatch.setattr(extract, "download", download)
    monkeypatch.setattr(extract, "fetch_cover", lambda info: None)
    monkeypatch.setattr(smart, "fetch_sponsorblock", lambda vid: [])
    return seen


def run_track(tmp_path, store):
    rt = pipeline.Runtime.create(Settings(cache_dir=tmp_path), userdata=store)
    job = JobStore().create("track")
    d = tmp_path / job.id
    d.mkdir()
    job.payload = pipeline.Track(url="https://www.youtube.com/watch?v=abc", dir=d)
    t = threading.Thread(target=pipeline.prepare_track, args=(job, rt))
    t.start()
    t.join(20)
    return job.payload


def test_needed_mode_retries_with_cookies_only_after_auth_error(calls, tmp_path):
    store = UserData(tmp_path / "u")
    store.update(cookies_mode="file", cookies_usage="needed")
    store.import_cookies(COOKIES)
    track = run_track(tmp_path, store)
    assert track.status == "ready"
    assert calls["analyze"] == [False, True]
    assert calls["download"] == [True]


def test_always_mode_uses_cookies_from_the_start(calls, tmp_path):
    store = UserData(tmp_path / "u")
    store.update(cookies_mode="file", cookies_usage="always")
    store.import_cookies(COOKIES)
    track = run_track(tmp_path, store)
    assert track.status == "ready"
    assert calls["analyze"] == [True]


def test_without_cookies_the_error_explains_how_to_fix(calls, tmp_path):
    track = run_track(tmp_path, UserData(tmp_path / "u"))
    assert track.status == "error"
    assert "cookies" in track.error.lower()
    assert calls["analyze"] == [False]
