import socket

from fastapi.testclient import TestClient

from music import main
from music.api import create_app
from music.config import Settings


class FakeChild:
    def __init__(self, code):
        self.code = code
        self.killed = False

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        self.killed = True


def test_supervisor_restarts_on_restart_code_then_stops():
    codes = iter([main.RESTART_CODE, main.RESTART_CODE, 0])
    spawned, waited = [], []

    def spawn(first):
        spawned.append(first)
        return FakeChild(next(codes))

    assert main.supervise(spawn, lambda: waited.append(True) or True, echo=lambda *_: None) == 0
    assert spawned == [True, False, False]
    assert len(waited) == 2


def test_supervisor_propagates_crash_code():
    assert main.supervise(lambda first: FakeChild(3), lambda: True, echo=lambda *_: None) == 3


def test_wait_port_free():
    assert main.wait_port_free("127.0.0.1", _free_port(), timeout=0.5)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        assert main.wait_port_free("127.0.0.1", port, timeout=0.3) is False


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_client(tmp_path, restart=None):
    app = create_app(Settings(cache_dir=tmp_path / "c", port=8765), restart=restart)
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_restart_unavailable_without_supervisor(tmp_path):
    with make_client(tmp_path) as client:
        res = client.post("/api/system/restart")
        assert res.status_code == 409
        assert "uv run music" in res.json()["detail"]
        assert client.get("/api/health").json()["supervised"] is False


def test_restart_requested_when_supervised(tmp_path):
    calls = []
    with make_client(tmp_path, restart=lambda: calls.append(True)) as client:
        assert client.get("/api/health").json()["supervised"] is True
        assert client.post("/api/system/restart").status_code == 202
        import time

        deadline = time.monotonic() + 3
        while not calls and time.monotonic() < deadline:
            time.sleep(0.05)
    assert calls == [True]


def test_health_reports_pid(tmp_path):
    import os

    with make_client(tmp_path) as client:
        assert client.get("/api/health").json()["pid"] == os.getpid()


CHILD_WITH_BLOCKED_STDIN = r"""
import sys, threading, time
threading.Thread(target=lambda: sys.stdin.read(), daemon=True).start()
time.sleep(0.3)
from music import audio, updater
print("updater", updater._default_runner([sys.executable, "-c", "print(1)"]).returncode)
print("audio", audio._run(["ffmpeg", "-hide_banner", "-version"]).returncode)
"""


def test_subprocesses_never_inherit_a_blocked_stdin():
    """Régression : un thread qui lit stdin bloquait tout sous-processus héritant de ce tube (Windows)."""
    import subprocess
    import sys

    # stdin reste ouvert (comme le tube du superviseur) : communicate() le fermerait et masquerait le bug.
    proc = subprocess.Popen(
        [sys.executable, "-c", CHILD_WITH_BLOCKED_STDIN], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise AssertionError("sous-processus bloqué par le stdin hérité") from None
    finally:
        proc.stdin.close()
    out = proc.stdout.read()
    assert "updater 0" in out and "audio 0" in out


def test_wait_for_exit_returns_when_process_ends():
    import subprocess
    import sys
    import time

    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])
    start = time.monotonic()
    main.wait_for_exit(proc.pid)
    assert 0.3 < time.monotonic() - start < 10
    proc.wait()
