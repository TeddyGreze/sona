import io
import os
import time
from pathlib import Path

import pytest

from music import userdata
from music.validation import InvalidInput

NOW = int(time.time())
COOKIES = f"""# Netscape HTTP Cookie File
# https://curl.haxx.se/rfc/cookie_spec.html

.youtube.com\tTRUE\t/\tTRUE\t{NOW + 86400 * 90}\tPREF\tf6=40000000
.youtube.com\tTRUE\t/\tTRUE\t{NOW + 86400 * 400}\tSID\tabc
.instagram.com\tTRUE\t/\tTRUE\t{NOW + 86400 * 30}\tsessionid\txyz
#HttpOnly_.soundcloud.com\tTRUE\t/\tTRUE\t{NOW + 86400 * 10}\toauth\tq
"""


def test_default_data_dir_is_localappdata_on_windows(monkeypatch, tmp_path):
    monkeypatch.delenv("MUSIC_DATA_DIR", raising=False)
    monkeypatch.setattr(userdata.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert userdata.default_data_dir() == tmp_path / "Musique"


def test_data_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("MUSIC_DATA_DIR", str(tmp_path / "x"))
    assert userdata.default_data_dir() == tmp_path / "x"


def test_data_dir_is_outside_the_repository():
    repo = Path(__file__).resolve().parents[2]
    assert repo not in userdata.default_data_dir().resolve().parents


def test_config_roundtrip_and_defaults(tmp_path):
    store = userdata.UserData(tmp_path)
    cfg = store.config()
    assert (cfg.cookies_mode, cfg.cookies_usage) == ("none", "needed")
    store.update(cookies_mode="file", cookies_usage="always")
    assert userdata.UserData(tmp_path).config().cookies_mode == "file"
    assert (tmp_path / "config.json").exists()


def test_config_rejects_unknown_values(tmp_path):
    with pytest.raises(InvalidInput):
        userdata.UserData(tmp_path).update(cookies_mode="chrome")


def test_corrupt_config_falls_back_to_defaults(tmp_path):
    (tmp_path / "config.json").write_text("{nope", encoding="utf-8")
    assert userdata.UserData(tmp_path).config().cookies_mode == "none"


def test_import_cookies_summary_without_content(tmp_path):
    store = userdata.UserData(tmp_path)
    summary = store.import_cookies(COOKIES)
    assert summary["count"] == 4
    assert summary["domains"][:2] == ["youtube.com", "instagram.com"]
    assert "soundcloud.com" in summary["domains"]
    assert "abc" not in repr(summary) and "SID" not in repr(summary)
    assert (tmp_path / "cookies.txt").read_text(encoding="utf-8").startswith("# Netscape")
    assert store.cookies_summary()["count"] == 4


def test_cookie_stream_is_a_copy(tmp_path):
    store = userdata.UserData(tmp_path)
    store.import_cookies(COOKIES)
    stream = store.cookie_stream()
    assert isinstance(stream, io.StringIO)
    stream.write("garbage")
    assert "garbage" not in (tmp_path / "cookies.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("content", ["", "hello world", "# Netscape HTTP Cookie File\n\n", "x" * (2 * 1024 * 1024)])
def test_import_cookies_rejects_invalid(tmp_path, content):
    with pytest.raises(InvalidInput):
        userdata.UserData(tmp_path).import_cookies(content)
    assert not (tmp_path / "cookies.txt").exists()


def test_expired_cookies_are_reported(tmp_path):
    old = COOKIES.replace(str(NOW + 86400 * 90), str(NOW - 10)).replace(str(NOW + 86400 * 400), str(NOW - 10))
    old = old.replace(str(NOW + 86400 * 30), str(NOW - 10)).replace(str(NOW + 86400 * 10), str(NOW - 10))
    summary = userdata.UserData(tmp_path).import_cookies(old)
    assert summary["expired"] is True


def test_delete_cookies(tmp_path):
    store = userdata.UserData(tmp_path)
    store.import_cookies(COOKIES)
    store.delete_cookies()
    assert store.cookies_summary() is None
    assert store.cookie_stream() is None
