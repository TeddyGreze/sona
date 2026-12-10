import subprocess
import sys

import pytest

from sona import audio, binaries, doctor, extract, procs


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    """Simule l'application installée : un dossier de binaires embarqués."""
    monkeypatch.setenv(binaries.BUNDLE_ENV, str(tmp_path))

    def add(name):
        path = tmp_path / (name + (".exe" if sys.platform == "win32" else ""))
        path.write_bytes(b"")
        return str(path)

    return add


@pytest.fixture
def fake_path(monkeypatch):
    """Ce que le PATH de la machine contiendrait."""
    found = {}
    monkeypatch.setattr(binaries.shutil, "which", lambda name: found.get(name))
    return found


def test_dev_mode_uses_the_path(monkeypatch, fake_path):
    monkeypatch.delenv(binaries.BUNDLE_ENV, raising=False)
    fake_path["ffmpeg"] = "/usr/bin/ffmpeg"
    assert binaries.find("ffmpeg") == "/usr/bin/ffmpeg"
    assert not binaries.is_bundled()


def test_bundled_mode_uses_only_embedded_copies(bundle, fake_path):
    fake_path["ffmpeg"] = fake_path["ffprobe"] = "/usr/bin/ffmpeg"
    embedded = bundle("ffmpeg")
    assert binaries.find("ffmpeg") == embedded
    assert binaries.find("ffprobe") is None  # jamais le PATH, même en dernier recours
    assert binaries.is_bundled()


def test_bundled_js_runtime(bundle, fake_path):
    fake_path["node"] = "/usr/bin/node"
    assert binaries.js_runtime() is None
    qjs = bundle("qjs")
    assert binaries.js_runtime() == ("quickjs", qjs)
    deno = bundle("deno")
    assert binaries.js_runtime() == ("deno", deno)


def test_dev_js_runtime_prefers_deno_then_node(monkeypatch, fake_path):
    monkeypatch.delenv(binaries.BUNDLE_ENV, raising=False)
    fake_path["node"] = "/usr/bin/node"
    assert binaries.js_runtime() == ("node", "/usr/bin/node")
    fake_path["deno"] = "/usr/bin/deno"
    assert binaries.js_runtime() == ("deno", "/usr/bin/deno")


def test_ytdlp_receives_the_runtime_and_ffmpeg_paths(bundle, fake_path):
    qjs, ffmpeg = bundle("qjs"), bundle("ffmpeg")
    opts = extract._options()
    assert opts["js_runtimes"] == {"quickjs": {"path": qjs}}
    assert opts["ffmpeg_location"] == ffmpeg


def test_processes_start_without_console_and_with_resolved_path(bundle, fake_path, monkeypatch):
    ffmpeg = bundle("ffmpeg")
    seen = {}

    class FakePopen:
        def __init__(self, args, **kw):
            seen.update(args=args, **kw)

    monkeypatch.setattr(procs.subprocess, "Popen", FakePopen)
    procs.popen(["ffmpeg", "-version"])
    assert seen["args"][0] == ffmpeg and seen["stdin"] == subprocess.DEVNULL
    if sys.platform == "win32":
        assert seen["creationflags"] & subprocess.CREATE_NO_WINDOW


def test_missing_embedded_binary_is_a_clear_audio_error(bundle, fake_path, tmp_path):
    fake_path["ffprobe"] = "/usr/bin/ffprobe"
    with pytest.raises(audio.AudioError, match="ffprobe"):
        audio.probe(tmp_path / "x.webm")


def test_doctor_in_installed_app_asks_to_reinstall(bundle, fake_path):
    check = doctor.check_binary("ffmpeg")
    assert not check.ok and "réinstallez sona" in check.hint.lower() and "winget" not in check.hint
