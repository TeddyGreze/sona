"""Mise à jour autonome de yt-dlp dans l'application installée (uv n'y existe pas).

- Les paquets `yt-dlp` et `yt-dlp-ejs` (version imposée par yt-dlp) viennent de PyPI, via `netguard`.
- Contrôles avant installation : empreinte SHA-256 publiée par PyPI, empreinte de chaque fichier (RECORD), aucun
  chemin hors du dossier, Python compatible, et dépendances déjà présentes dans Sona en version suffisante.
- Auto-test dans un processus séparé : import depuis le nouveau dossier, extracteurs, scripts EJS, et **garde
  anti-SSRF toujours applicable et efficace** sur cette version.
- Activation au redémarrage : le dossier `runtime/yt-dlp/<version>` passe en tête de `sys.path` avant tout import
  de yt-dlp. Si la version ne démarre pas, retour à la précédente, puis à la copie embarquée.

Ce module n'importe jamais yt-dlp au chargement : il doit pouvoir s'exécuter avant.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import importlib
import io
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any

import httpx

from . import netguard

PYPI_JSON = "https://pypi.org/pypi/{dist}/json"
PYPI_VERSION_JSON = "https://pypi.org/pypi/{dist}/{version}/json"
PACKAGES = {"yt-dlp": "yt_dlp", "yt-dlp-ejs": "yt_dlp_ejs"}
MAX_WHEEL_BYTES = 60 * 1024 * 1024
MAX_UNPACKED_BYTES = 250 * 1024 * 1024
MAX_FILES = 6000
SELFTEST_TIMEOUT = 180
_VERSION_RE = re.compile(r"^\d+(\.\d+){1,3}$")

INTEGRITY = "Paquet altéré ou incomplet : vérification d'intégrité échouée."
NEWER_SONA = "Cette version de yt-dlp demande des composants plus récents que ceux de Sona : installez une nouvelle version de Sona."
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

# Copie de yt-dlp chargée au démarrage (renseignée par `activate`).
ACTIVATION: dict[str, Any] = {"source": "bundled", "version": None, "error": None}


class UpdateError(Exception):
    """Échec affichable tel quel ; la version en place est conservée."""


def _key(version: str | None) -> tuple[int, ...]:
    return tuple(int(p) if p.isdigit() else 0 for p in (version or "0").replace("-", ".").split("."))


class RuntimeStore:
    """`<racine>/<version>/` (paquets yt_dlp, yt_dlp_ejs et leurs dist-info) et `active.json`."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    @classmethod
    def default(cls) -> RuntimeStore:
        from .userdata import prepare_data_dir

        return cls(prepare_data_dir() / "runtime" / "yt-dlp")

    def version_dir(self, version: str) -> Path:
        if not _VERSION_RE.match(version):
            raise UpdateError("Numéro de version inattendu.")
        return self.root / version

    def read(self) -> dict[str, str | None]:
        try:
            data = json.loads((self.root / "active.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        clean = lambda v: v if isinstance(v, str) and _VERSION_RE.match(v) else None  # noqa: E731
        return {"version": clean(data.get("version")), "previous": clean(data.get("previous"))}

    def write(self, state: dict[str, str | None]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".active-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, self.root / "active.json")

    def cleanup(self, keep: set[str]) -> None:
        if not self.root.is_dir():
            return
        for path in self.root.iterdir():
            if path.is_dir() and path.name not in keep:
                shutil.rmtree(path, ignore_errors=True)


# --- Activation au démarrage --------------------------------------------------------------------------------


def _purge_ytdlp_modules() -> None:
    for name in list(sys.modules):
        if name in ("yt_dlp", "yt_dlp_ejs") or name.startswith(("yt_dlp.", "yt_dlp_ejs.")):
            del sys.modules[name]


def _load_from(path: Path) -> None:
    """Charge yt-dlp depuis `path` (en tête de sys.path) et y applique la garde ; défait tout en cas d'échec."""
    entry = str(path)
    sys.path.insert(0, entry)
    importlib.invalidate_caches()
    try:
        import yt_dlp
        import yt_dlp_ejs

        for module in (yt_dlp, yt_dlp_ejs):
            if not Path(module.__file__ or "").resolve().is_relative_to(path.resolve()):
                raise ImportError(f"{module.__name__} chargé ailleurs que dans la mise à jour")
        netguard.install_ytdlp_guard()
        if not netguard.ytdlp_guard_active():
            raise ImportError("garde anti-SSRF inapplicable")
    except BaseException:
        while entry in sys.path:
            sys.path.remove(entry)
        _purge_ytdlp_modules()
        raise


def activate(store: RuntimeStore) -> dict[str, Any]:
    """À appeler avant tout import de yt-dlp : version mise à jour si elle démarre, sinon précédente, sinon embarquée."""
    state = store.read()
    errors: list[str] = []
    candidates = [v for v in (state["version"], state["previous"]) if v]
    for version in candidates:
        try:
            _load_from(store.version_dir(version))
        except Exception as exc:  # noqa: BLE001 - toute panne de la mise à jour mène au retour arrière
            errors.append(f"La version {version} de yt-dlp n'a pas pu démarrer ({type(exc).__name__}).")
            shutil.rmtree(store.root / version, ignore_errors=True)
            continue
        kept = {"version": version, "previous": state["previous"] if version == state["version"] else None}
        if kept != state:
            store.write(kept)
        ACTIVATION.update(source="update", version=version, error=" ".join(errors) or None)
        return dict(ACTIVATION)
    if candidates:
        store.write({"version": None, "previous": None})
    import yt_dlp

    netguard.install_ytdlp_guard()
    ACTIVATION.update(source="bundled", version=yt_dlp.version.__version__, error=" ".join(errors) or None)
    return dict(ACTIVATION)


# --- Auto-test (processus séparé) ---------------------------------------------------------------------------


def selftest(path: Path) -> dict[str, Any]:
    """Vérifie la copie de yt-dlp de `path` dans ce processus neuf."""
    import http.server
    from importlib.metadata import version as dist_version

    sys.path.insert(0, str(path))
    importlib.invalidate_caches()
    try:
        import yt_dlp
        import yt_dlp_ejs.yt.solver
        from yt_dlp.extractor import gen_extractor_classes
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"import impossible ({type(exc).__name__})"}
    for module in (yt_dlp, yt_dlp_ejs):
        if not Path(module.__file__ or "").resolve().is_relative_to(path.resolve()):
            return {"ok": False, "error": f"{module.__name__} chargé ailleurs que dans la mise à jour"}
    extractors = sum(1 for _ in gen_extractor_classes())
    if extractors < 500:
        return {"ok": False, "error": "extracteurs manquants"}
    try:
        if not (yt_dlp_ejs.yt.solver.core() and yt_dlp_ejs.yt.solver.lib()):
            raise ValueError
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "scripts EJS illisibles"}
    try:
        netguard.install_ytdlp_guard()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"garde anti-SSRF impossible à appliquer ({type(exc).__name__})"}
    if not netguard.ytdlp_guard_active():
        return {"ok": False, "error": "garde anti-SSRF impossible à appliquer"}

    # La garde doit réellement empêcher yt-dlp de joindre un service local.
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "logger": _Quiet()}) as ydl:
            try:
                ydl.urlopen(f"http://127.0.0.1:{server.server_address[1]}/selftest").read()
            except Exception:  # noqa: BLE001 - refus attendu
                pass
    finally:
        server.shutdown()
    if hits:
        return {"ok": False, "error": "garde anti-SSRF inopérante"}
    return {"ok": True, "version": dist_version("yt-dlp"), "extractors": extractors}


class _Quiet:
    def debug(self, msg: str) -> None: ...
    def info(self, msg: str) -> None: ...
    def warning(self, msg: str) -> None: ...
    def error(self, msg: str) -> None: ...


def selftest_main(path: Path, result_file: Path) -> int:
    """Point d'entrée de l'auto-test ; le résultat va dans un fichier (pas de console dans l'application)."""
    try:
        result = selftest(path)
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "error": f"auto-test interrompu ({type(exc).__name__})"}
    result_file.write_text(json.dumps(result), encoding="utf-8")
    return 0 if result.get("ok") else 1


def default_selftest_cmd(path: Path, result_file: Path) -> list[str]:
    if getattr(sys, "frozen", False):  # application installée : le binaire figé lui-même
        return [sys.executable, "--ytdlp-selftest", str(path), str(result_file)]
    return [sys.executable, "-m", "sona.frozen_entry", "--ytdlp-selftest", str(path), str(result_file)]


# --- Installation -------------------------------------------------------------------------------------------


def _check_python(requires_python: str | None) -> None:
    from packaging.specifiers import InvalidSpecifier, SpecifierSet

    if not requires_python:
        return
    try:
        ok = SpecifierSet(requires_python).contains(platform.python_version())
    except InvalidSpecifier:
        ok = True
    if not ok:
        raise UpdateError(NEWER_SONA)


def _ejs_pin(requires_dist: list[str]) -> str:
    from packaging.requirements import InvalidRequirement, Requirement

    for raw in requires_dist:
        try:
            req = Requirement(raw)
        except InvalidRequirement:
            continue
        if req.name.lower() == "yt-dlp-ejs" and (req.marker is None or req.marker.evaluate({"extra": "default"})):
            pins = [s.version for s in req.specifier if s.operator in ("==", "===")]
            if pins and _VERSION_RE.match(pins[0]):
                return pins[0]
    raise UpdateError("Version de yt-dlp-ejs introuvable pour cette version de yt-dlp.")


def _check_requirements(requires_dist: list[str]) -> None:
    """Les autres dépendances (extra « default ») doivent déjà être dans Sona, en version suffisante."""
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as installed

    from packaging.requirements import InvalidRequirement, Requirement

    for raw in requires_dist:
        try:
            req = Requirement(raw)
        except InvalidRequirement:
            continue
        if req.name.lower() in PACKAGES or (req.marker is not None and not req.marker.evaluate({"extra": "default"})):
            continue
        try:
            have = installed(req.name)
        except PackageNotFoundError as exc:
            raise UpdateError(NEWER_SONA) from exc
        if req.specifier and not req.specifier.contains(have, prereleases=True):
            raise UpdateError(NEWER_SONA)


def wheel_metadata(data: bytes) -> tuple[list[str], str | None]:
    """Dépendances et version de Python exigées, lues dans le paquet téléchargé (et non dans la réponse de PyPI)."""
    from email.parser import HeaderParser

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".dist-info/METADATA") and n.count("/") == 1)
            headers = HeaderParser().parsestr(zf.read(name).decode("utf-8"))
    except (zipfile.BadZipFile, StopIteration, UnicodeDecodeError) as exc:
        raise UpdateError(INTEGRITY) from exc
    return list(headers.get_all("Requires-Dist") or []), headers.get("Requires-Python")


def _record_hash(data: bytes) -> str:
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()


def extract_wheel(data: bytes, dest: Path, package: str) -> None:
    """Décompresse le paquet `package` et ses métadonnées après vérification de chaque fichier (RECORD)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UpdateError(INTEGRITY) from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_UNPACKED_BYTES:
            raise UpdateError(INTEGRITY)
        names = [i.filename for i in infos]
        for name in names:
            parts = PurePosixPath(name).parts
            if not parts or name.startswith("/") or "\\" in name or ".." in parts or ":" in parts[0]:
                raise UpdateError(INTEGRITY)
        record_name = next((n for n in names if n.endswith(".dist-info/RECORD") and n.count("/") == 1), None)
        if not record_name:
            raise UpdateError(INTEGRITY)
        records: dict[str, str] = {}
        for row in csv.reader(io.StringIO(zf.read(record_name).decode("utf-8"))):
            if len(row) >= 2 and row[1]:
                records[row[0]] = row[1]
        dist_info = record_name.split("/")[0]
        for name in names:
            if name.endswith("/"):
                continue
            data_bytes = zf.read(name)
            if name != record_name and records.get(name) != _record_hash(data_bytes):
                raise UpdateError(INTEGRITY)
            top = name.split("/")[0]
            if top in (package, dist_info):
                target = dest.joinpath(*PurePosixPath(name).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data_bytes)
        if set(records) - set(names):
            raise UpdateError(INTEGRITY)


class RuntimeUpdater:
    """Même interface que `updater.Updater` (mode uv), pour l'application installée."""

    def __init__(
        self,
        store: RuntimeStore,
        transport: httpx.BaseTransport | None = None,
        selftest_cmd: Callable[[Path, Path], list[str]] = default_selftest_cmd,
        running_version: str | None = None,
    ) -> None:
        self.store = store
        self.transport = transport
        self.selftest_cmd = selftest_cmd
        if running_version is None:
            from yt_dlp.version import __version__ as running_version
        self.running = running_version
        self._lock = threading.Lock()
        self._latest: tuple[float, str | None] = (0.0, None)
        self.state: dict[str, Any] = {"state": "idle", "message": "", "newVersion": None, "restartRequired": False}
        if ACTIVATION.get("error"):
            self.state = {**self.state, "state": "failed", "message": f"{ACTIVATION['error']} Retour à la version {self.running}."}

    def supported(self) -> tuple[bool, str]:
        return True, ""

    def _client(self) -> httpx.Client:
        return netguard.client(transport=self.transport, timeout=30, follow_redirects=True)

    def _meta(self, client: httpx.Client, dist: str, version: str | None = None) -> dict[str, Any]:
        url = PYPI_VERSION_JSON.format(dist=dist, version=version) if version else PYPI_JSON.format(dist=dist)
        try:
            res = client.get(url)
            if res.status_code != 200:
                raise UpdateError("PyPI ne répond pas : réessayez plus tard.")
            return res.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise UpdateError("PyPI ne répond pas : réessayez plus tard.") from exc

    def latest(self, refresh: bool = False) -> str | None:
        fetched_at, version = self._latest
        if refresh or time.time() - fetched_at > 3600:
            try:
                with self._client() as client:
                    version = self._meta(client, "yt-dlp")["info"]["version"]
            except (UpdateError, KeyError, TypeError):
                pass
            self._latest = (time.time(), version)
        return version

    def status(self, refresh: bool = False) -> dict[str, Any]:
        latest = self.latest(refresh)
        installed = self.state.get("newVersion") or self.running
        return {
            **self.state,
            "running": self.running,
            "installed": installed,
            "latest": latest,
            "updateAvailable": bool(latest and _key(latest) > _key(installed)),
            "supported": True,
            "reason": "",
            "source": ACTIVATION.get("source", "bundled"),
        }

    def update(self) -> dict[str, Any]:
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("Une mise à jour est déjà en cours.")
        try:
            self.state = {"state": "running", "message": "Mise à jour en cours…", "newVersion": None, "restartRequired": False}
            target = self.latest(refresh=True)
            current = self.state.get("newVersion") or self.running
            if not target:
                raise UpdateError("PyPI ne répond pas : réessayez plus tard.")
            if _key(target) <= _key(current):
                self.state = {"state": "done", "message": "yt-dlp est déjà à jour.", "newVersion": None, "restartRequired": False}
                return self.status()
            installed = self.install(target)
            self.state = {
                "state": "done",
                "message": f"yt-dlp {installed} installé. Redémarrez pour l'utiliser.",
                "newVersion": installed,
                "restartRequired": True,
            }
        except UpdateError as exc:
            self.state = {"state": "failed", "message": str(exc), "newVersion": None, "restartRequired": False}
        finally:
            self._lock.release()
        return self.status()

    def _wheel(self, client: httpx.Client, meta: dict[str, Any]) -> bytes:
        wheels = [u for u in meta.get("urls", []) if u.get("packagetype") == "bdist_wheel" and u.get("filename", "").endswith("-py3-none-any.whl")]
        if not wheels:
            raise UpdateError("Aucun paquet installable pour cette version.")
        wheel = wheels[0]
        expected = (wheel.get("digests") or {}).get("sha256", "")
        url = wheel.get("url", "")
        if not url.startswith("https://files.pythonhosted.org/") or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise UpdateError(INTEGRITY)
        fetched = netguard.fetch_bytes(client, url, MAX_WHEEL_BYTES)
        if not fetched:
            raise UpdateError("Téléchargement impossible : réessayez plus tard.")
        data, _ = fetched
        if hashlib.sha256(data).hexdigest() != expected:
            raise UpdateError(INTEGRITY)
        return data

    def install(self, version: str) -> str:
        final = self.store.version_dir(version)
        with self._client() as client:
            ytdlp = self._wheel(client, self._meta(client, "yt-dlp", version))
            requires, requires_python = wheel_metadata(ytdlp)
            _check_python(requires_python)
            _check_requirements(requires)
            ejs = self._wheel(client, self._meta(client, "yt-dlp-ejs", _ejs_pin(requires)))
            _check_python(wheel_metadata(ejs)[1])
            wheels = [(ytdlp, "yt_dlp"), (ejs, "yt_dlp_ejs")]

        self.store.root.mkdir(parents=True, exist_ok=True)
        staging = self.store.root / f".staging-{secrets.token_hex(4)}"
        result_file = self.store.root / f".selftest-{secrets.token_hex(4)}.json"
        try:
            for data, package in wheels:
                extract_wheel(data, staging, package)
            self._selftest(staging, result_file)
            shutil.rmtree(final, ignore_errors=True)
            staging.rename(final)
            previous = self.store.read()["version"]
            previous = previous if previous and previous != version and self.store.version_dir(previous).is_dir() else None
            self.store.write({"version": version, "previous": previous})
            self.store.cleanup({version} | ({previous} if previous else set()))
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            result_file.unlink(missing_ok=True)
        return version

    def _selftest(self, path: Path, result_file: Path) -> None:
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        try:
            subprocess.run(
                self.selftest_cmd(path, result_file), stdin=subprocess.DEVNULL, capture_output=True, timeout=SELFTEST_TIMEOUT,
                check=False, creationflags=NO_WINDOW, env=env,
            )
            result = json.loads(result_file.read_text(encoding="utf-8"))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise UpdateError("Échec de la vérification de la nouvelle version : version actuelle conservée.") from exc
        if not result.get("ok"):
            raise UpdateError(f"Échec de la vérification ({result.get('error', 'inconnu')}) : version actuelle conservée.")
