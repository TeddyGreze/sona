import shutil
import threading
import time

import pytest

from music import extract, pipeline, smart
from music.config import Settings
from music.jobs import JobStore
from music.titles import Meta

INFO = {"id": "abc", "title": "Artist - Song", "uploader": "x", "duration": 12, "extractor_key": "Generic", "chapters": []}


def test_assign_names_without_numbering_dedupes():
    metas = [Meta("Song", "Artist"), Meta("Song", "Artist"), Meta("Other", "Artist"), Meta("Song", "Artist")]
    assert pipeline.assign_names(metas, "mp3", numbered=False) == [
        "Artist - Song.mp3", "Artist - Song (2).mp3", "Artist - Other.mp3", "Artist - Song (3).mp3",
    ]


def test_assign_names_with_numbering_uses_queue_order():
    metas = [Meta("A", "X")] * 3
    assert pipeline.assign_names(metas, "flac", numbered=True) == [
        "01 - X - A.flac", "02 - X - A.flac", "03 - X - A.flac",
    ]


def test_assign_names_numbering_width_grows():
    names = pipeline.assign_names([Meta(str(i), "X") for i in range(120)], "mp3", numbered=True)
    assert names[0].startswith("001 - ") and names[-1].startswith("120 - ")


def test_assign_names_is_case_insensitive_for_windows():
    assert pipeline.assign_names([Meta("song", "a"), Meta("Song", "A")], "mp3", numbered=False)[1] == "A - Song (2).mp3"


@pytest.fixture
def fakes(monkeypatch, opus_source):
    gate = threading.Event()
    state = {"active": 0, "peak": 0}
    lock = threading.Lock()

    def slow_analyze(url, as_playlist=False, cookies=None):
        with lock:
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
        gate.wait(5)
        with lock:
            state["active"] -= 1
        return extract.AnalyzeResult("track", dict(INFO))

    def fake_download(info, dest, on_progress=None, token=None, cookies=None):
        dst = dest / "source.webm"
        shutil.copy(opus_source, dst)
        return dst

    monkeypatch.setattr(extract, "quick_preview", lambda url: None)
    monkeypatch.setattr(extract, "analyze", slow_analyze)
    monkeypatch.setattr(extract, "download", fake_download)
    monkeypatch.setattr(extract, "fetch_cover", lambda info: None)
    monkeypatch.setattr(smart, "fetch_sponsorblock", lambda vid: [])
    return gate, state


def start_track(store, rt, tmp_path, url="https://example.com/a"):
    job = store.create("track")
    d = tmp_path / job.id
    d.mkdir()
    job.payload = pipeline.Track(url=url, dir=d)
    threading.Thread(target=pipeline.prepare_track, args=(job, rt), daemon=True).start()
    return job


def wait_for(predicate, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_concurrency_is_capped_and_extra_tracks_wait(fakes, tmp_path):
    gate, state = fakes
    rt = pipeline.Runtime.create(Settings(cache_dir=tmp_path, workers=2, encoders=1))
    store = JobStore()
    jobs = [start_track(store, rt, tmp_path, f"https://example.com/{i}") for i in range(3)]
    assert wait_for(lambda: state["active"] == 2)
    assert wait_for(lambda: any(j.payload.status == "queued" for j in jobs))
    gate.set()
    assert wait_for(lambda: all(j.payload.status == "ready" for j in jobs))
    assert state["peak"] == 2


def test_cancelled_track_ends_cancelled(fakes, tmp_path):
    gate, _ = fakes
    rt = pipeline.Runtime.create(Settings(cache_dir=tmp_path, workers=1, encoders=1))
    store = JobStore()
    job = start_track(store, rt, tmp_path)
    assert wait_for(lambda: job.payload.status == "resolving")
    job.payload.token.cancel()
    gate.set()
    assert wait_for(lambda: job.finished)
    assert job.payload.status == "cancelled"


@pytest.mark.parametrize(
    "fmt,requested,codec,fades,expected",
    [
        ("opus", "original", "opus", False, "original"),
        ("opus", "original", "opus", True, "160"),
        ("mp3", "original", "opus", False, "v0"),
        ("m4a", "original", "aac", False, "original"),
        ("mp3", "320", "opus", True, "320"),
    ],
)
def test_resolve_quality_per_track(fmt, requested, codec, fades, expected):
    assert pipeline.resolve_quality(fmt, requested, codec, fades) == expected
