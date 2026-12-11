"""Point d'entrée de Sona : `uv run sona`.

Le processus lancé est un petit superviseur : il vérifie les dépendances, choisit le port, puis fait
tourner le serveur dans un processus enfant. Quand l'interface demande un redémarrage (après une mise
à jour de yt-dlp), l'enfant annule ses tâches (ffmpeg compris), se termine avec RESTART_CODE, et le
superviseur attend que le port soit libéré avant de relancer un enfant neuf, qui charge la nouvelle
version. Si le superviseur disparaît, l'enfant le voit (il surveille son PID) et s'arrête : pas d'orphelin.

L'enfant ne lit jamais stdin : sous Windows, une lecture en attente sur un tube hérité bloque le
démarrage de tout sous-processus Python qui en hérite (auto-test de mise à jour).
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

RESTART_CODE = 75
CHILD_ENV = "SONA_CHILD"
SUPERVISOR_ENV = "SONA_SUPERVISOR_PID"


class Child(Protocol):
    def wait(self, timeout: float | None = None) -> int: ...
    def kill(self) -> None: ...


def _utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _free_port(host: str, preferred: int, attempts: int = 10) -> int:
    for port in range(preferred, preferred + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((host, port)) != 0:
                return port
    raise SystemExit(f"Aucun port libre entre {preferred} et {preferred + attempts - 1}.")


def wait_port_free(host: str, port: int, timeout: float = 15.0) -> bool:
    """Attend que plus personne n'écoute sur le port (l'ancien serveur l'a bien libéré)."""
    deadline = time.monotonic() + timeout
    while True:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.2)
            if s.connect_ex((host, port)) != 0:
                return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


def wait_for_exit(pid: int) -> None:
    """Bloque jusqu'à la fin du processus `pid` (sans jamais le perturber)."""
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        synchronize, infinite = 0x00100000, 0xFFFFFFFF
        handle = kernel32.OpenProcess(synchronize, False, pid)
        if not handle:
            return  # déjà terminé
        try:
            kernel32.WaitForSingleObject(handle, infinite)
        finally:
            kernel32.CloseHandle(handle)
        return
    watching_parent = pid == os.getppid()
    while True:
        if watching_parent and os.getppid() != pid:
            return  # parent disparu : on a été rattaché à un autre processus, même s'il n'est pas encore récolté
        try:
            if os.waitpid(pid, os.WNOHANG)[0]:
                return  # notre enfant, terminé : récolté (sinon il resterait « zombie » indéfiniment)
        except ChildProcessError:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            except PermissionError:
                pass
            if _is_zombie(pid):
                return
        time.sleep(0.2)


def _is_zombie(pid: int) -> bool:
    """Un processus terminé mais pas encore récolté par son parent existe toujours pour os.kill(pid, 0)."""
    try:
        with open(f"/proc/{pid}/stat", encoding="ascii", errors="replace") as f:
            return f.read().rsplit(")", 1)[-1].split()[0] == "Z"
    except OSError:
        pass
    try:
        out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=5, check=False)
        return out.stdout.strip().startswith("Z")
    except (OSError, subprocess.SubprocessError):
        return False


def _stop(child: Child) -> None:
    try:
        child.wait(timeout=6)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait(timeout=5)


def supervise(spawn: Callable[[bool], Child], wait_free: Callable[[], bool], echo: Callable[..., None] = print) -> int:
    first = True
    while True:
        child = spawn(first)
        try:
            code = child.wait()
        except KeyboardInterrupt:
            _stop(child)
            return 0
        if code != RESTART_CODE:
            return code
        echo("\n  Redémarrage du serveur…")
        if not wait_free():
            echo("  ! Le port est encore occupé, nouvel essai.")
        first = False


def _print_checks() -> None:
    from . import doctor
    from .api import STATIC_DIR

    print("\n  Vérification des dépendances\n")
    checks = doctor.run()
    for c in checks:
        mark = "✓" if c.ok and not c.warning else ("!" if c.ok else "✗")
        print(f"   {mark} {c.name:<11} {c.version}")
        if c.warning or not c.ok:
            print(f"      → {c.hint}")
    if doctor.blocking_failures(checks):
        print("\n  Impossible de démarrer : installez les dépendances ci-dessus puis relancez.\n")
        raise SystemExit(1)
    if not STATIC_DIR.is_dir():
        print("\n  ! Interface non compilée : lancez  npm --prefix frontend run build\n")


def main() -> None:
    _utf8_console()
    if os.environ.get(CHILD_ENV) == "1":
        serve()
        return

    from .config import settings

    _print_checks()
    port = _free_port(settings.host, settings.port)
    url = f"http://{settings.host}:{port}"
    print(f"\n  Prêt sur {url}  (Ctrl+C pour quitter)\n")
    open_browser = "--no-browser" not in sys.argv

    def spawn(first: bool) -> subprocess.Popen:
        env = {
            **os.environ,
            CHILD_ENV: "1",
            "SONA_PORT": str(port),
            "SONA_OPEN_BROWSER": "1" if first and open_browser else "0",
            SUPERVISOR_ENV: str(os.getpid()),
        }
        return subprocess.Popen([sys.executable, "-m", "sona.main"], env=env, stdin=subprocess.DEVNULL)

    sys.exit(supervise(spawn, lambda: wait_port_free(settings.host, port)))


def serve() -> None:
    """Processus enfant : le serveur web lui-même."""
    import uvicorn

    from .api import create_app
    from .config import settings

    app_settings = replace(settings, port=int(os.environ.get("SONA_PORT", settings.port)))
    restart_requested = threading.Event()
    server: uvicorn.Server | None = None

    def request_restart() -> None:
        restart_requested.set()
        if server:
            server.should_exit = True

    def request_stop() -> None:
        if server:
            server.should_exit = True

    app = create_app(app_settings, restart=request_restart, stop=request_stop)
    config = uvicorn.Config(
        app, host=app_settings.host, port=app_settings.port, log_level="warning", timeout_graceful_shutdown=2
    )
    server = uvicorn.Server(config)

    def watch_supervisor(pid: int) -> None:
        wait_for_exit(pid)
        app.state.jobs.cancel_all()  # tue les ffmpeg en cours
        if server:
            server.should_exit = True
        time.sleep(8)
        os._exit(0)  # filet de sécurité si l'arrêt propre traîne

    supervisor = os.environ.get(SUPERVISOR_ENV)
    if supervisor and supervisor.isdigit():
        threading.Thread(target=watch_supervisor, args=(int(supervisor),), daemon=True).start()
    if os.environ.get("SONA_OPEN_BROWSER") == "1":
        url = f"http://{app_settings.host}:{app_settings.port}"
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()

    server.run()
    sys.exit(RESTART_CODE if restart_requested.is_set() else 0)


if __name__ == "__main__":
    main()
