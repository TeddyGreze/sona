from datetime import date

from sona import binaries, doctor


def test_all_checks_present_on_this_machine():
    checks = {c.name: c for c in doctor.run()}
    assert set(checks) == {"ffmpeg", "ffprobe", "yt-dlp", "runtime JS"}
    assert checks["ffmpeg"].ok and checks["ffmpeg"].version
    assert checks["yt-dlp"].ok


def test_missing_binary_gives_install_hint(monkeypatch):
    monkeypatch.delenv(binaries.BUNDLE_ENV, raising=False)
    monkeypatch.setattr(binaries.shutil, "which", lambda name: None)
    check = doctor.check_binary("ffmpeg")
    assert not check.ok
    assert "winget install" in check.hint


def test_stale_ytdlp_warns():
    check = doctor.check_ytdlp(version="2025.01.01", today=date(2026, 12, 10))
    assert check.ok and check.warning
    assert "uv sync --upgrade-package yt-dlp" in check.hint


def test_fresh_ytdlp_no_warning():
    check = doctor.check_ytdlp(version="2026.12.06", today=date(2026, 12, 10))
    assert check.ok and not check.warning
