"""Construit le backend figé et le place dans les ressources de l'application.

    uv run python desktop/scripts/build_backend.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "desktop" / ".cache" / "pyinstaller"
TARGET = ROOT / "desktop" / "src-tauri" / "resources" / "backend"


def main() -> None:
    if not (ROOT / "backend" / "sona" / "static" / "index.html").is_file():
        raise SystemExit("Interface non compilée : npm --prefix frontend run build")
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
         "--distpath", str(WORK / "dist"), "--workpath", str(WORK / "build"), str(ROOT / "desktop" / "backend" / "sona-backend.spec")],
        check=True,
    )
    if TARGET.exists():
        shutil.rmtree(TARGET)
    shutil.copytree(WORK / "dist" / "sona-backend", TARGET)
    total = sum(p.stat().st_size for p in TARGET.rglob("*") if p.is_file())
    print(f"  backend figé : {TARGET} ({total / 1e6:.0f} Mo, {sum(1 for _ in TARGET.rglob('*'))} fichiers)")


if __name__ == "__main__":
    main()
