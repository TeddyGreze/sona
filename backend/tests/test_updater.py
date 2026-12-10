import subprocess
from pathlib import Path

import pytest

from music import updater


class FakeRunner:
    def __init__(self, fail_on: str | None = None, new_version: str = "2027.01.02"):
        self.calls: list[list[str]] = []
        self.fail_on = fail_on
        self.new_version = new_version

    def __call__(self, cmd, cwd=None, **kw):
        self.calls.append(list(cmd))
        joined = " ".join(cmd)
        if self.fail_on and self.fail_on in joined:
            return subprocess.CompletedProcess(cmd, 1, "", "boom")
        out = self.new_version if "-c" in cmd else ""
        return subprocess.CompletedProcess(cmd, 0, out, "")


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "pyproject.toml").write_text('[project]\nname = "music"\n', encoding="utf-8")
    (root / "uv.lock").write_text("lock-v1", encoding="utf-8")
    return root


def make(project, tmp_path, runner, uv="uv"):
    return updater.Updater(project_root=project, backup_dir=tmp_path / "data", runner=runner, uv=uv, python="py",
                           running_version="2026.12.06")


def test_successful_update_runs_steps_in_order(project, tmp_path):
    runner = FakeRunner()
    up = make(project, tmp_path, runner)
    result = up.update()
    assert result["state"] == "done" and result["newVersion"] == "2027.01.02" and result["restartRequired"]
    assert runner.calls[0][:3] == ["uv", "lock", "--upgrade-package"]
    assert "yt-dlp-ejs" in runner.calls[0]
    assert runner.calls[1] == ["uv", "sync", "--no-install-project", "--inexact"]
    assert runner.calls[2][:2] == ["py", "-c"]
    assert (tmp_path / "data" / "uv.lock.backup").read_text(encoding="utf-8") == "lock-v1"


def test_failed_self_test_restores_previous_lock(project, tmp_path):
    runner = FakeRunner(fail_on="-c")

    def lock_then_fail(cmd, cwd=None, **kw):
        if cmd[:2] == ["uv", "lock"]:
            (project / "uv.lock").write_text("lock-v2", encoding="utf-8")
        return runner(cmd, cwd, **kw)

    up = make(project, tmp_path, lock_then_fail)
    result = up.update()
    assert result["state"] == "failed"
    assert "restaurée" in result["message"]
    assert (project / "uv.lock").read_text(encoding="utf-8") == "lock-v1"
    assert runner.calls[-1] == ["uv", "sync", "--no-install-project", "--inexact"]


def test_same_version_means_already_up_to_date(project, tmp_path):
    up = make(project, tmp_path, FakeRunner(new_version="2026.12.06"))
    result = up.update()
    assert result["state"] == "done" and not result["restartRequired"]
    assert "à jour" in result["message"]


def test_unsupported_without_uv_or_project(tmp_path, project):
    assert make(project, tmp_path, FakeRunner(), uv=None).supported()[0] is False
    up = updater.Updater(project_root=None, backup_dir=tmp_path, runner=FakeRunner(), uv="uv", python="py")
    ok, reason = up.supported()
    assert not ok and "uv sync --upgrade-package yt-dlp" in reason


def test_latest_version_from_pypi(monkeypatch, project, tmp_path):
    class Res:
        status_code = 200

        @staticmethod
        def json():
            return {"info": {"version": "2027.02.01"}}

    monkeypatch.setattr(updater.netguard, "get", lambda *a, **k: Res())
    up = make(project, tmp_path, FakeRunner())
    status = up.status(refresh=True)
    assert status["latest"] == "2027.02.01" and status["updateAvailable"] is True


def test_same_version_with_different_formatting_needs_no_restart(project, tmp_path):
    # PyPI / importlib.metadata normalisent « 2026.12.06 » en « 2026.12.6 »
    up = make(project, tmp_path, FakeRunner(new_version="2026.12.6"))
    result = up.update()
    assert result["state"] == "done" and result["restartRequired"] is False
    assert result["updateAvailable"] is False
