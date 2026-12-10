from pathlib import Path

from sona import cache as cache_mod
from sona import config, userdata

from .test_userdata import COOKIES


def test_cache_dir_is_per_user_on_posix(monkeypatch, tmp_path):
    monkeypatch.delenv("SONA_CACHE_DIR", raising=False)
    monkeypatch.setattr(config, "_POSIX", True)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert config.default_cache_dir() == tmp_path / "xdg" / "sona"


def test_cache_dir_stays_in_user_temp_on_windows(monkeypatch):
    monkeypatch.delenv("SONA_CACHE_DIR", raising=False)
    monkeypatch.setattr(config, "_POSIX", False)
    assert config.default_cache_dir().name == "sona-cache"


def test_sensitive_files_are_private_on_posix(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(userdata, "_POSIX", True)
    monkeypatch.setattr(userdata.os, "chmod", lambda path, mode: calls.append((Path(path).name, oct(mode))))
    store = userdata.UserData(tmp_path / "data")
    store.import_cookies(COOKIES)
    store.update(cookies_mode="file")
    assert ("data", "0o700") in calls
    assert ("cookies.txt", "0o600") in calls and ("config.json", "0o600") in calls


def test_cache_dirs_are_private_on_posix(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(cache_mod, "_POSIX", True)
    monkeypatch.setattr(cache_mod.os, "chmod", lambda path, mode: calls.append((Path(path).name, oct(mode))))
    cache_mod.Cache(tmp_path / "c", 60, 10**9).new_dir("abc")
    assert ("c", "0o700") in calls and ("abc", "0o700") in calls


def test_existing_windows_data_dir_is_kept(monkeypatch, tmp_path):
    """Le renommage en Sona ne doit pas faire perdre réglages et cookies déjà enregistrés."""
    monkeypatch.delenv("SONA_DATA_DIR", raising=False)
    monkeypatch.setattr(userdata.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert userdata.default_data_dir() == tmp_path / "Musique"


def test_posix_data_dir_is_named_sona(monkeypatch, tmp_path):
    monkeypatch.delenv("SONA_DATA_DIR", raising=False)
    monkeypatch.setattr(userdata.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert userdata.default_data_dir() == tmp_path / "sona"


def test_settings_read_sona_environment_variables(monkeypatch):
    monkeypatch.setenv("SONA_WORKERS", "7")
    monkeypatch.setenv("SONA_DEV", "1")
    s = config.Settings()
    assert s.workers == 7 and s.dev is True
