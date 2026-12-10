"""Dossiers de données standards, et reprise de l'ancien dossier « Musique » (Windows)."""

import pytest

from sona import config, userdata

from .test_userdata import COOKIES


@pytest.fixture
def windows(monkeypatch, tmp_path):
    monkeypatch.delenv("SONA_DATA_DIR", raising=False)
    monkeypatch.setattr(userdata.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


def legacy(root):
    old = root / "Musique"
    old.mkdir()
    (old / "config.json").write_text('{"cookies_mode": "file"}', encoding="utf-8")
    (old / "cookies.txt").write_text(COOKIES, encoding="utf-8")
    return old


def test_old_folder_is_moved_on_first_launch(windows):
    old = legacy(windows)
    root = userdata.prepare_data_dir()
    assert root == windows / "Sona"
    assert (root / "cookies.txt").read_text(encoding="utf-8") == COOKIES
    assert (root / "config.json").is_file()
    assert not old.exists()  # déplacé, pas copié : pas de seconde copie des cookies


def test_settings_survive_the_move(windows):
    legacy(windows)
    store = userdata.UserData()
    assert store.root == windows / "Sona" and store.cookies_summary() is not None


def test_existing_sona_folder_wins_and_old_one_is_left_alone(windows):
    old = legacy(windows)
    (windows / "Sona").mkdir()
    assert userdata.prepare_data_dir() == windows / "Sona"
    assert (old / "cookies.txt").is_file()


def test_failed_move_keeps_using_the_old_folder(windows, monkeypatch):
    old = legacy(windows)

    def refuse(self, target):
        raise PermissionError("fichier ouvert ailleurs")

    monkeypatch.setattr(userdata.Path, "rename", refuse)
    assert userdata.prepare_data_dir() == old


def test_fresh_install_uses_sona(windows):
    assert userdata.prepare_data_dir() == windows / "Sona"


def test_override_skips_migration(monkeypatch, tmp_path):
    legacy(tmp_path)
    monkeypatch.setattr(userdata.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("SONA_DATA_DIR", str(tmp_path / "ailleurs"))
    assert userdata.prepare_data_dir() == tmp_path / "ailleurs"
    assert (tmp_path / "Musique").is_dir()


def test_macos_cache_is_in_library_caches(monkeypatch, tmp_path):
    monkeypatch.delenv("SONA_CACHE_DIR", raising=False)
    monkeypatch.setattr(config, "_POSIX", True)
    monkeypatch.setattr(config.sys, "platform", "darwin")
    monkeypatch.setattr(config.Path, "home", lambda: tmp_path)
    assert config.default_cache_dir() == tmp_path / "Library" / "Caches" / "Sona"
