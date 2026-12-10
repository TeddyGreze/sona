"""Point d'entrée : `uv run music`."""

from __future__ import annotations

import socket
import sys
import threading
import webbrowser
from dataclasses import replace

import uvicorn

from . import doctor
from .api import STATIC_DIR, create_app
from .config import settings


def _free_port(host: str, preferred: int, attempts: int = 10) -> int:
    for port in range(preferred, preferred + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((host, port)) != 0:
                return port
    raise SystemExit(f"Aucun port libre entre {preferred} et {preferred + attempts - 1}.")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    print("\n  Vérification des dépendances\n")
    checks = doctor.run()
    for c in checks:
        mark = "✓" if c.ok and not c.warning else ("!" if c.ok else "✗")
        print(f"   {mark} {c.name:<11} {c.version}")
        if c.warning or not c.ok:
            print(f"      → {c.hint}")
    failures = doctor.blocking_failures(checks)
    if failures:
        print("\n  Impossible de démarrer : installez les dépendances ci-dessus puis relancez.\n")
        raise SystemExit(1)
    if not STATIC_DIR.is_dir():
        print("\n  ! Interface non compilée : lancez  npm --prefix frontend run build\n")

    port = _free_port(settings.host, settings.port)
    app_settings = replace(settings, port=port)
    url = f"http://{app_settings.host}:{port}"
    print(f"\n  Prêt sur {url}  (Ctrl+C pour quitter)\n")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    uvicorn.run(create_app(app_settings), host=app_settings.host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
