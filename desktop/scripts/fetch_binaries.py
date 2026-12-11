"""Télécharge, vérifie (SHA-256) et extrait les binaires embarqués d'une cible (voir ../binaries.json).

    python desktop/scripts/fetch_binaries.py windows-x86_64 desktop/src-tauri/resources

Le dossier de destination reçoit bin/, licenses/ et, sous Linux, lib/ (bibliothèques partagées de FFmpeg, trouvées
par ffmpeg via $ORIGIN/../lib). Les archives sont gardées dans desktop/.cache/downloads.
"""

from __future__ import annotations

import fnmatch
import hashlib
import io
import json
import re
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent.parent
CACHE = HERE / ".cache" / "downloads"
MANAGED = ("bin", "lib", "licenses")


def download(url: str, sha256: str) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / sha256
    if cached.is_file() and hashlib.sha256(cached.read_bytes()).hexdigest() == sha256:
        return cached.read_bytes()
    req = urllib.request.Request(url, headers={"User-Agent": "sona-build"})
    with urllib.request.urlopen(req, timeout=600) as res:
        data = res.read()
    actual = hashlib.sha256(data).hexdigest()
    if actual != sha256:
        raise SystemExit(f"Empreinte inattendue pour {url}\n  attendue {sha256}\n  obtenue  {actual}")
    cached.write_bytes(data)
    return data


def _safe(name: str) -> str:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts:
        raise SystemExit(f"Chemin refusé dans l'archive : {name}")
    return name


def members(data: bytes, url: str) -> dict[str, bytes]:
    """Contenu de l'archive (ou du fichier seul). Les liens symboliques d'un tar deviennent des copies de leur cible."""
    if url.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            return {_safe(i.filename): zf.read(i) for i in zf.infolist() if not i.is_dir()}
    if url.endswith((".tar.xz", ".tar.gz")):
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            infos = {m.name: m for m in tf.getmembers()}
            files: dict[str, bytes] = {}
            for m in infos.values():
                if m.isfile():
                    files[_safe(m.name)] = tf.extractfile(m).read()  # type: ignore[union-attr]
            for m in infos.values():
                target = m
                for _ in range(8):  # chaîne de liens libX.so.N → libX.so.N.M.P
                    if not target.issym():
                        break
                    resolved = str(PurePosixPath(target.name).parent / target.linkname)
                    target = infos.get(PurePosixPath(resolved).as_posix(), target)
                if m.issym() and target.isfile():
                    files[_safe(m.name)] = files[target.name]
            return files
    return {PurePosixPath(url).name: data}


def matches(name: str, pattern: str) -> bool:
    return re.fullmatch(pattern[3:], name) is not None if pattern.startswith("re:") else fnmatch.fnmatch(name, pattern)


def fetch(target: str, dest: Path) -> None:
    manifest = json.loads((HERE / "binaries.json").read_text(encoding="utf-8"))
    if target not in manifest:
        raise SystemExit(f"Cible inconnue : {target} (connues : {', '.join(k for k in manifest if not k.startswith('_'))})")
    for folder in MANAGED:
        shutil.rmtree(dest / folder, ignore_errors=True)
    for item in manifest[target]:
        files = members(download(item["url"], item["sha256"]), item["url"])
        for pattern, destination in item["extract"].items():
            found = [n for n in files if matches(n, pattern)]
            if not found:
                raise SystemExit(f"{item['name']} : rien ne correspond à {pattern}")
            for name in found:
                out = dest / (destination + PurePosixPath(name).name if destination.endswith("/") else destination)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(files[name])
                if out.parent.name == "bin" and out.suffix not in (".dll",):
                    out.chmod(0o755)
        print(f"  {item['name']} {item['version']} [{item['license']}] : vérifié")
    total = sum(p.stat().st_size for f in MANAGED for p in (dest / f).rglob("*") if p.is_file())
    print(f"  {dest} : {total / 1e6:.0f} Mo")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    fetch(sys.argv[1], Path(sys.argv[2]))
