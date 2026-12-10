import os
import time

from music.cache import Cache


def make(root, name, age_s, size=10):
    d = root / name
    d.mkdir()
    (d / "f.bin").write_bytes(b"x" * size)
    t = time.time() - age_s
    os.utime(d, (t, t))
    return d


def test_purge_removes_expired(tmp_path):
    cache = Cache(tmp_path, ttl_s=3600, max_bytes=10**9)
    old = make(tmp_path, "old", 7200)
    fresh = make(tmp_path, "fresh", 10)
    removed = cache.purge()
    assert removed == {"old"}
    assert not old.exists() and fresh.exists()


def test_purge_respects_size_cap_oldest_first(tmp_path):
    cache = Cache(tmp_path, ttl_s=10**6, max_bytes=250)
    make(tmp_path, "a", 300, size=100)
    make(tmp_path, "b", 200, size=100)
    make(tmp_path, "c", 100, size=100)
    assert cache.purge() == {"a"}


def test_purge_skips_protected(tmp_path):
    cache = Cache(tmp_path, ttl_s=3600, max_bytes=10**9)
    make(tmp_path, "busy", 7200)
    assert cache.purge(protected={"busy"}) == set()


def test_new_dir_and_touch(tmp_path):
    cache = Cache(tmp_path / "c", ttl_s=3600, max_bytes=10**9)
    d = cache.new_dir("abc")
    assert d.is_dir() and d.parent == tmp_path / "c"
    t = time.time() - 7200
    os.utime(d, (t, t))
    cache.touch("abc")
    assert cache.purge() == set()
