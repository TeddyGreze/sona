"""Archive portable Windows : l'exécutable et ses ressources, dans la disposition d'une installation.

    python desktop/scripts/make_portable.py      (après `npx tauri build`)
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

TAURI = Path(__file__).resolve().parents[1] / "src-tauri"
RELEASE = TAURI / "target" / "release"


def main() -> None:
    version = json.loads((TAURI / "tauri.conf.json").read_text(encoding="utf-8"))["version"]
    out = RELEASE / "bundle" / "portable" / f"Sona_{version}_x64-portable.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    entries = [RELEASE / "sona.exe", RELEASE / "THIRD-PARTY-NOTICES.md"]
    for folder in ("backend", "bin", "licenses"):
        entries += sorted(p for p in (RELEASE / folder).rglob("*") if p.is_file())
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in entries:
            name = path.relative_to(RELEASE).as_posix()
            zf.write(path, f"Sona/{'Sona.exe' if name == 'sona.exe' else name}")
    print(f"  {out.name} : {out.stat().st_size / 2**20:.1f} Mio, {len(entries)} fichiers")


if __name__ == "__main__":
    main()
