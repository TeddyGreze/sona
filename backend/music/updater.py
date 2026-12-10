"""Mise à jour de yt-dlp (et de son composant JS yt-dlp-ejs) avec retour arrière.

Étapes : sauvegarde de uv.lock → `uv lock --upgrade-package` → `uv sync` (sans toucher au projet,
dont l'exécutable est verrouillé par Windows pendant qu'il tourne) → auto-test dans un processus
séparé → en cas d'échec, restauration de uv.lock et resynchronisation.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from . import netguard
from .events import redact

PYPI_URL = "https://pypi.org/pypi/yt-dlp/json"
PACKAGES = ("yt-dlp", "yt-dlp-ejs")
MANUAL = "uv sync --upgrade-package yt-dlp --upgrade-package yt-dlp-ejs"
SYNC = ["sync", "--no-install-project", "--inexact"]
SELF_TEST = (
    "import yt_dlp, yt_dlp_ejs\n"
    "from yt_dlp.extractor import gen_extractor_classes\n"
    "assert sum(1 for _ in gen_extractor_classes()) > 500\n"
    "from importlib.metadata import version\n"
    "print(version('yt-dlp'))"
)

Runner = Callable[..., subprocess.CompletedProcess]
_AUTO: Any = object()  # « détecter uv sur le PATH » (None signifie : uv absent)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _default_runner(cmd: list[str], cwd: Path | None = None, **_: Any) -> subprocess.CompletedProcess:
    # stdin=DEVNULL : un sous-processus Python qui hérite d'un tube en cours de lecture se bloque (Windows).
    return subprocess.run(
        cmd, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300, check=False,
        creationflags=_NO_WINDOW,
    )


def find_project_root() -> Path | None:
    """Le dépôt d'où l'outil est lancé (`uv run music`), s'il est accessible."""
    root = Path(__file__).resolve().parents[2]
    pyproject = root / "pyproject.toml"
    if pyproject.is_file() and (root / "uv.lock").is_file() and 'name = "music"' in pyproject.read_text(encoding="utf-8"):
        return root
    return None


class Updater:
    def __init__(
        self,
        project_root: Path | None,
        backup_dir: Path,
        runner: Runner = _default_runner,
        uv: str | None = _AUTO,
        python: str = sys.executable,
        running_version: str | None = None,
    ) -> None:
        self.root = project_root
        self.backup_dir = backup_dir
        self.run = runner
        self.uv = shutil.which("uv") if uv is _AUTO else uv
        self.python = python
        if running_version is None:
            from yt_dlp.version import __version__ as running_version
        self.running = running_version
        self._lock = threading.Lock()
        self._latest: tuple[float, str | None] = (0.0, None)
        self.state: dict[str, Any] = {"state": "idle", "message": "", "newVersion": None, "restartRequired": False}

    def supported(self) -> tuple[bool, str]:
        if not self.uv:
            return False, f"uv est introuvable. Mettez à jour à la main : {MANUAL}"
        if not self.root:
            return False, f"Mode de lancement sans dépôt accessible. Mettez à jour à la main : {MANUAL}"
        return True, ""

    def latest(self, refresh: bool = False) -> str | None:
        fetched_at, version = self._latest
        if refresh or time.time() - fetched_at > 3600:
            try:
                res = netguard.get(PYPI_URL, timeout=6)
                version = res.json()["info"]["version"] if res.status_code == 200 else version
            except (httpx.HTTPError, ValueError, KeyError):
                pass
            self._latest = (time.time(), version)
        return version

    def status(self, refresh: bool = False) -> dict[str, Any]:
        ok, reason = self.supported()
        latest = self.latest(refresh)
        installed = self.state.get("newVersion") or self.running
        return {
            **self.state,
            "running": self.running,
            "installed": installed,
            "latest": latest,
            "updateAvailable": bool(latest and _key(latest) > _key(installed)),
            "supported": ok,
            "reason": reason,
        }

    def _uv(self, *args: str) -> subprocess.CompletedProcess:
        return self.run([self.uv, *args], cwd=self.root)

    def update(self) -> dict[str, Any]:
        ok, reason = self.supported()
        if not ok:
            raise RuntimeError(reason)
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("Une mise à jour est déjà en cours.")
        try:
            self.state = {"state": "running", "message": "Mise à jour en cours…", "newVersion": None, "restartRequired": False}
            assert self.root is not None
            lock = self.root / "uv.lock"
            backup = self.backup_dir / "uv.lock.backup"
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(lock, backup)

            upgrade = ["lock"]
            for pkg in PACKAGES:
                upgrade += ["--upgrade-package", pkg]
            steps = [("Recherche des versions", lambda: self._uv(*upgrade)),
                     ("Installation", lambda: self._uv(*SYNC)),
                     ("Vérification", lambda: self.run([self.python, "-c", SELF_TEST], cwd=self.root))]
            output = ""
            for label, step in steps:
                res = step()
                if res.returncode != 0:
                    shutil.copy2(backup, lock)
                    self._uv(*SYNC)
                    detail = (res.stderr or res.stdout or "").strip().splitlines()[-1:] or [""]
                    self.state = {
                        "state": "failed",
                        "message": f"Échec à l'étape « {label} » : version précédente restaurée. {redact(detail[0][:200])}".strip(),
                        "newVersion": None,
                        "restartRequired": False,
                    }
                    return self.status()
                output = res.stdout
            new = (output or "").strip().splitlines()[-1] if output.strip() else None
            changed = bool(new) and _key(new) != _key(self.running)
            self.state = {
                "state": "done",
                "message": f"yt-dlp {new} installé. Redémarrez pour l'utiliser." if changed else "yt-dlp est déjà à jour.",
                "newVersion": new,
                "restartRequired": changed,
            }
            return self.status()
        finally:
            self._lock.release()


def _key(version: str | None) -> tuple[int, ...]:
    parts = []
    for p in (version or "0").replace("-", ".").split("."):
        parts.append(int(p) if p.isdigit() else 0)
    return tuple(parts)
