"""Télécharge, vérifie (SHA-256) et extrait les binaires embarqués d'une cible (voir ../binaries.json).

    python desktop/scripts/fetch_binaries.py windows-x86_64 desktop/src-tauri/resources/bin

Les archives sont gardées dans desktop/.cache/downloads : un second lancement ne retélécharge rien.
"""

from __future__ import annotations

import fnmatch
import hashlib
import io
import json
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent.parent
CACHE = HERE / ".cache" / "downloads"


def download(url: str, sha256: str) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / sha256
    if cached.is_file() and hashlib.sha256(cached.read_bytes()).hexdigest() == sha256:
        return cached.read_bytes()
    req = urllib.request.Request(url, headers={"User-Agent": "sona-build"})
    with urllib.request.urlopen(req, timeout=300) as res:
        data = res.read()
    actual = hashlib.sha256(data).hexdigest()
    if actual != sha256:
        raise SystemExit(f"Empreinte inattendue pour {url}\n  attendue {sha256}\n  obtenue  {actual}")
    cached.write_bytes(data)
    return data


def members(data: bytes, url: str) -> dict[str, bytes]:
    """Contenu de l'archive (ou du binaire seul), chemins POSIX ; refuse tout chemin hors de l'archive."""
    if url.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            files = {i.filename: zf.read(i) for i in zf.infolist() if not i.is_dir()}
    elif url.endswith((".tar.xz", ".tar.gz")):
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            files = {m.name: tf.extractfile(m).read() for m in tf.getmembers() if m.isfile()}  # type: ignore[union-attr]
    else:
        files = {PurePosixPath(url).name: data}
    for name in files:
        if PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts:
            raise SystemExit(f"Chemin refusé dans l'archive : {name}")
    return files


def fetch(target: str, dest: Path) -> None:
    manifest = json.loads((HERE / "binaries.json").read_text(encoding="utf-8"))
    if target not in manifest:
        raise SystemExit(f"Cible inconnue : {target}")
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "licenses").mkdir(parents=True)
    for item in manifest[target]:
        files = members(download(item["url"], item["sha256"]), item["url"])
        for rules, folder in ((item.get("extract", {}), dest), (item.get("licenses", {}), dest / "licenses")):
            for pattern, rename in rules.items():
                matched = [n for n in files if fnmatch.fnmatch(n, pattern)]
                if not matched:
                    raise SystemExit(f"{item['name']} : rien ne correspond à {pattern}")
                for name in matched:
                    out = folder / (rename or PurePosixPath(name).name)
                    out.write_bytes(files[name])
                    if not name.endswith((".dll", ".txt", ".md")):
                        out.chmod(0o755)
        print(f"  {item['name']} {item['version']} : vérifié")
    total = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
    print(f"  {dest} : {total / 1e6:.0f} Mo")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    fetch(sys.argv[1], Path(sys.argv[2]))
