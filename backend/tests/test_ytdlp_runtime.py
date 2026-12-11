"""Mise à jour autonome de yt-dlp dans l'application installée (sans uv).

Les paquets testés sont de vrais wheels construits à partir de la copie de yt-dlp installée (numéro de version
changé), servis par un faux PyPI : installation, vérifications d'intégrité, auto-test dans un processus séparé
(dont la garde anti-SSRF), activation au démarrage et retour arrière.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import socket
import subprocess
import sys
import zipfile
from pathlib import Path

import httpx
import pytest
import yt_dlp
import yt_dlp_ejs

from sona import ytdlp_runtime as rt

SITE = Path(yt_dlp.__file__).parent.parent
REAL_GETADDRINFO = socket.getaddrinfo
EJS_VERSION = "0.9.0"


def _record_hash(data: bytes) -> str:
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()


def make_wheel(dist: str, version: str, files: dict[str, bytes], requires_dist=(), tamper: dict[str, bytes] | None = None) -> bytes:
    """Wheel pur Python, RECORD compris. `tamper` remplace des fichiers après le calcul du RECORD."""
    norm = dist.replace("-", "_")
    info = f"{norm}-{version}.dist-info"
    files = dict(files)
    files[f"{info}/METADATA"] = (
        f"Metadata-Version: 2.1\nName: {dist}\nVersion: {version}\nRequires-Python: >=3.10\n"
        + "".join(f"Requires-Dist: {r}\n" for r in requires_dist)
    ).encode()
    files[f"{info}/WHEEL"] = b"Wheel-Version: 1.0\nGenerator: tests\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    record = "".join(f"{name},{_record_hash(data)},{len(data)}\n" for name, data in files.items()) + f"{info}/RECORD,,\n"
    files[f"{info}/RECORD"] = record.encode()
    files.update(tamper or {})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def package_files(pkg: str, version_patch: tuple[str, str] | None = None, drop: str | None = None, replace=None) -> dict[str, bytes]:
    out = {}
    root = SITE / pkg
    for path in root.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            name = f"{pkg}/{path.relative_to(root).as_posix()}"
            data = path.read_bytes()
            if version_patch and name == f"{pkg}/version.py":
                data = re.sub(rb"__version__ = '[^']+'", f"__version__ = '{version_patch[1]}'".encode(), data)
            out[name] = data
    if replace:
        for name, fn in replace.items():
            out[name] = fn(out[name])
    return out


def ytdlp_requires(extra_deps=()):
    return [f"yt-dlp-ejs=={EJS_VERSION}; extra == 'default'", "websockets>=13.0; extra == 'default'", *extra_deps]


@pytest.fixture(scope="session")
def good_files():
    return package_files("yt_dlp", version_patch=("", "2099.01.01"))


@pytest.fixture(scope="session")
def ejs_wheel():
    return make_wheel("yt-dlp-ejs", EJS_VERSION, package_files("yt_dlp_ejs"))


class FakePyPI:
    def __init__(self):
        self.packages: dict[tuple[str, str], tuple[bytes, list[str], str | None]] = {}
        self.latest: dict[str, str] = {}
        self.requests: list[str] = []

    def add(self, dist, version, wheel, requires_dist=(), digest=None, latest=True):
        self.packages[(dist, version)] = (wheel, list(requires_dist), digest)
        if latest:
            self.latest[dist] = version

    def _json(self, dist, version):
        wheel, requires, digest = self.packages[(dist, version)]
        name = f"{dist.replace('-', '_')}-{version}-py3-none-any.whl"
        return {
            "info": {"name": dist, "version": version, "requires_dist": requires, "requires_python": ">=3.10"},
            "urls": [
                {"packagetype": "sdist", "filename": f"{dist}-{version}.tar.gz", "url": "https://files.pythonhosted.org/x.tar.gz",
                 "digests": {"sha256": "0" * 64}},
                {"packagetype": "bdist_wheel", "filename": name, "url": f"https://files.pythonhosted.org/packages/{name}",
                 "digests": {"sha256": digest or hashlib.sha256(wheel).hexdigest()}, "requires_python": ">=3.10"},
            ],
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        parts = request.url.path.strip("/").split("/")
        if request.url.host == "pypi.org" and parts[0] == "pypi":
            dist = parts[1]
            version = parts[2] if len(parts) == 4 else self.latest.get(dist)
            if (dist, version) not in self.packages:
                return httpx.Response(404)
            return httpx.Response(200, json=self._json(dist, version))
        if request.url.host == "files.pythonhosted.org":
            name = parts[-1]
            for (dist, version), (wheel, _, _) in self.packages.items():
                if name == f"{dist.replace('-', '_')}-{version}-py3-none-any.whl":
                    return httpx.Response(200, content=wheel)
        return httpx.Response(404)


@pytest.fixture
def pypi(monkeypatch, ejs_wheel):
    """Faux PyPI ; pypi.org et files.pythonhosted.org résolvent vers une adresse publique (garde netguard)."""
    def getaddrinfo(host, port, *args, **kwargs):
        if host in ("pypi.org", "files.pythonhosted.org"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("151.101.0.223", port or 443))]
        return REAL_GETADDRINFO(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    fake = FakePyPI()
    fake.add("yt-dlp-ejs", EJS_VERSION, ejs_wheel)
    return fake


def updater(tmp_path, fake: FakePyPI) -> rt.RuntimeUpdater:
    return rt.RuntimeUpdater(rt.RuntimeStore(tmp_path / "runtime"), transport=httpx.MockTransport(fake.handler), running_version="2026.12.06")


def versions_on_disk(tmp_path):
    root = tmp_path / "runtime"
    return sorted(p.name for p in root.iterdir() if p.is_dir()) if root.exists() else []


def test_update_installs_a_verified_version_after_selftest(tmp_path, pypi, good_files):
    pypi.add("yt-dlp", "2099.1.1", make_wheel("yt-dlp", "2099.1.1", good_files, ytdlp_requires()))
    up = updater(tmp_path, pypi)
    status = up.status(refresh=True)
    assert status["supported"] and status["updateAvailable"] and status["latest"] == "2099.1.1"
    result = up.update()
    assert result["state"] == "done", result["message"]
    assert result["restartRequired"] and result["newVersion"] == "2099.1.1"
    store = rt.RuntimeStore(tmp_path / "runtime")
    assert store.read() == {"version": "2099.1.1", "previous": None}
    assert (store.version_dir("2099.1.1") / "yt_dlp" / "__init__.py").is_file()
    assert (store.version_dir("2099.1.1") / "yt_dlp_ejs" / "yt" / "solver" / "core.min.js").is_file()
    assert versions_on_disk(tmp_path) == ["2099.1.1"]  # aucun dossier temporaire laissé


def test_wrong_checksum_is_refused(tmp_path, pypi, good_files):
    pypi.add("yt-dlp", "2099.1.1", make_wheel("yt-dlp", "2099.1.1", good_files, ytdlp_requires()), digest="f" * 64)
    result = updater(tmp_path, pypi).update()
    assert result["state"] == "failed" and "intégrité" in result["message"]
    assert versions_on_disk(tmp_path) == []


def test_tampered_file_is_refused(tmp_path, pypi, good_files):
    tampered = make_wheel("yt-dlp", "2099.1.1", good_files, ytdlp_requires(), tamper={"yt_dlp/__init__.py": b"import os\n"})
    pypi.add("yt-dlp", "2099.1.1", tampered)
    result = updater(tmp_path, pypi).update()
    assert result["state"] == "failed" and "intégrité" in result["message"]
    assert versions_on_disk(tmp_path) == []


def test_path_traversal_is_refused(tmp_path, pypi, good_files):
    pypi.add("yt-dlp", "2099.1.1", make_wheel("yt-dlp", "2099.1.1", {**good_files, "../../evil.py": b"x = 1\n"}, ytdlp_requires()))
    result = updater(tmp_path, pypi).update()
    assert result["state"] == "failed"
    assert not (tmp_path / "evil.py").exists() and not (tmp_path.parent / "evil.py").exists()
    assert versions_on_disk(tmp_path) == []


def test_version_needing_newer_components_is_refused(tmp_path, pypi, good_files):
    requires = ytdlp_requires(["websockets>=999; extra == 'default'"])
    pypi.add("yt-dlp", "2099.1.1", make_wheel("yt-dlp", "2099.1.1", good_files, requires), requires_dist=requires)
    result = updater(tmp_path, pypi).update()
    assert result["state"] == "failed" and "nouvelle version de Sona" in result["message"]
    assert versions_on_disk(tmp_path) == []


def test_failed_selftest_keeps_the_current_version(tmp_path, pypi, good_files):
    """Une version dont le moteur réseau ne peut plus recevoir la garde anti-SSRF n'est jamais activée."""
    pypi.add("yt-dlp", "2099.1.1", make_wheel("yt-dlp", "2099.1.1", good_files, ytdlp_requires()))
    up = updater(tmp_path, pypi)
    assert up.update()["state"] == "done"
    renamed = package_files(
        "yt_dlp", version_patch=("", "2099.02.02"),
        # Remaniement plausible d'une future version : la fonction n'est plus un attribut du module.
        replace={"yt_dlp/networking/_urllib.py": lambda d: d.replace(b"    create_connection,\n", b"    create_connection as _cc,\n")
                 .replace(b"hc._create_connection = create_connection", b"hc._create_connection = _cc")
                 .replace(b"self.sock = create_connection(", b"self.sock = _cc(")},
    )
    pypi.add("yt-dlp", "2099.2.2", make_wheel("yt-dlp", "2099.2.2", renamed, ytdlp_requires()))
    result = up.update()
    assert result["state"] == "failed" and "anti-SSRF" in result["message"]
    assert rt.RuntimeStore(tmp_path / "runtime").read()["version"] == "2099.1.1"
    assert versions_on_disk(tmp_path) == ["2099.1.1"]


def run_activation(store_root: Path) -> dict:
    """Démarrage simulé dans un processus neuf : quelle copie de yt-dlp est chargée, avec quelle garde ?"""
    code = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "from sona import ytdlp_runtime as rt, netguard\n"
        f"info = rt.activate(rt.RuntimeStore(Path({str(store_root)!r})))\n"
        "import yt_dlp\n"
        "print(json.dumps({**info, 'file': yt_dlp.__file__, 'guard': netguard.ytdlp_guard_active()}))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_activation_loads_the_update_first_with_the_guard(tmp_path, pypi, good_files):
    pypi.add("yt-dlp", "2099.1.1", make_wheel("yt-dlp", "2099.1.1", good_files, ytdlp_requires()))
    assert updater(tmp_path, pypi).update()["state"] == "done"
    info = run_activation(tmp_path / "runtime")
    assert info["source"] == "update" and info["version"] == "2099.1.1" and not info["error"]
    assert Path(info["file"]).is_relative_to(tmp_path / "runtime" / "2099.1.1")
    assert info["guard"]


def test_broken_update_rolls_back_to_previous_then_bundled(tmp_path, pypi, good_files):
    pypi.add("yt-dlp", "2099.1.1", make_wheel("yt-dlp", "2099.1.1", good_files, ytdlp_requires()))
    assert updater(tmp_path, pypi).update()["state"] == "done"
    store = rt.RuntimeStore(tmp_path / "runtime")
    broken = store.version_dir("2099.3.3") / "yt_dlp"
    broken.mkdir(parents=True)
    (broken / "__init__.py").write_text("raise ImportError('version cassée')\n", encoding="utf-8")
    store.write({"version": "2099.3.3", "previous": "2099.1.1"})

    info = run_activation(tmp_path / "runtime")
    assert info["source"] == "update" and info["version"] == "2099.1.1"
    assert "2099.3.3" in info["error"] and info["guard"]
    assert store.read() == {"version": "2099.1.1", "previous": None}
    assert not store.version_dir("2099.3.3").exists()

    (store.version_dir("2099.1.1") / "yt_dlp" / "__init__.py").write_text("raise ImportError('cassée aussi')\n", encoding="utf-8")
    info = run_activation(tmp_path / "runtime")
    assert info["source"] == "bundled" and "2099.1.1" in info["error"]
    assert Path(info["file"]).is_relative_to(SITE) and info["guard"]
    assert store.read() == {"version": None, "previous": None}


def test_nothing_installed_uses_the_bundled_copy(tmp_path):
    info = run_activation(tmp_path / "runtime")
    assert info["source"] == "bundled" and not info["error"] and info["guard"]


def test_installed_app_uses_the_autonomous_updater(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from sona.api import create_app
    from sona.config import Settings

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(rt.RuntimeUpdater, "latest", lambda self, refresh=False: None)
    with TestClient(create_app(Settings(cache_dir=tmp_path / "c", port=8765)), base_url="http://127.0.0.1:8765") as c:
        body = c.get("/api/system/ytdlp").json()
    assert body["supported"] is True and body["source"] in ("bundled", "update")


def test_maintenance_command_installs_a_given_version(tmp_path, monkeypatch):
    """`sona-backend --ytdlp-install <version> <résultat>` : mêmes vérifications, résultat écrit dans un fichier."""
    from sona import frozen_entry

    calls = []
    monkeypatch.setattr(rt.RuntimeStore, "default", classmethod(lambda cls: cls(tmp_path / "runtime")))
    monkeypatch.setattr(rt.RuntimeUpdater, "install", lambda self, version: calls.append(version) or version)
    result = tmp_path / "r.json"
    with pytest.raises(SystemExit) as exit_info:
        frozen_entry.main(["--ytdlp-install", "2026.11.20", str(result)])
    assert exit_info.value.code == 0 and calls == ["2026.11.20"]
    assert json.loads(result.read_text(encoding="utf-8")) == {"ok": True, "version": "2026.11.20"}

    monkeypatch.setattr(rt.RuntimeUpdater, "install", lambda self, version: (_ for _ in ()).throw(rt.UpdateError("refusée")))
    with pytest.raises(SystemExit) as exit_info:
        frozen_entry.main(["--ytdlp-install", "2026.11.20", str(result)])
    assert exit_info.value.code == 1
    assert json.loads(result.read_text(encoding="utf-8")) == {"ok": False, "error": "refusée"}
