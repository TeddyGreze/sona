"""Test de fumée de l'application installée (CI, sur chaque système). Bibliothèque standard uniquement.

    python desktop/scripts/smoke_test.py --app <exécutable> --resources <dossier des ressources> [--close signal]

1. Auto-contrôle hors ligne du backend embarqué (binaires, encodage réel, pré-écoute, runtime JS, garde anti-SSRF).
2. Lancement réel de l'application, PATH réduit au système : diagnostic au vert, page chargée dans la WebView avec
   le pont de bureau, aucune violation de CSP, repli de pré-écoute cohérent avec ce que la WebView sait lire.
3. Analyse et export d'un fichier public (avertissement seulement : le réseau des runners n'est pas garanti).
4. Fermeture : plus aucun processus de l'application, port libéré.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

PORT = 47913
BASE = f"http://127.0.0.1:{PORT}"
ORIGIN = {"origin": BASE, "content-type": "application/json"}
PUBLIC_AUDIO = "https://soundcloud.com/forss/flickermood"
WINDOWS = sys.platform == "win32"
failures: list[str] = []
warnings: list[str] = []
summary: list[str] = []


def report(ok: bool, label: str, detail: str = "", warn_only: bool = False) -> None:
    mark = "✓" if ok else ("!" if warn_only else "✗")
    line = f"{mark} {label}" + (f" — {detail}" if detail else "")
    print(line, flush=True)
    summary.append(f"| {mark} | {label} | {detail.replace('|', '/')[:200]} |")
    if not ok:
        (warnings if warn_only else failures).append(f"{label} : {detail}")


def system_path() -> str:
    """PATH réduit aux dossiers du système : aucun outil de développement (uv, Python, ffmpeg, Node…)."""
    if WINDOWS:
        root = os.environ.get("SystemRoot", r"C:\Windows")
        return os.pathsep.join([rf"{root}\System32", root, rf"{root}\System32\Wbem"])
    return "/usr/bin:/bin:/usr/sbin:/sbin"


def get(path: str, timeout: float = 5) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=timeout) as res:
        return json.loads(res.read() or b"null")


def post(path: str, body: dict, timeout: float = 30) -> dict:
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers=ORIGIN, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read() or b"null")


def last_event(path: str, final: tuple[str, ...], timeout: float) -> dict | None:
    """Suit le flux SSE (comme l'interface) jusqu'à un état final."""
    state = None
    try:
        with urllib.request.urlopen(BASE + path, timeout=timeout) as res:
            for raw in res:
                if raw.startswith(b"data: "):
                    state = json.loads(raw[6:])
                    if state.get("status") in final:
                        break
    except (OSError, urllib.error.URLError, ValueError):
        pass
    return state


def wait_for(fn, timeout: float, interval: float = 0.25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = fn()
            if value:
                return value
        except (OSError, urllib.error.URLError, ValueError):
            pass
        time.sleep(interval)
    return None


def processes() -> list[tuple[int, str]]:
    """(pid, exécutable) de tous les processus (l'exécutable, pas les arguments : ce script cite les chemins testés)."""
    if WINDOWS:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-CimInstance Win32_Process | Select-Object ProcessId,ExecutablePath | ConvertTo-Json -Compress"],
                             capture_output=True, text=True, check=False).stdout
        return [(r["ProcessId"], r.get("ExecutablePath") or "") for r in json.loads(out or "[]")]
    out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, check=False).stdout
    rows = []
    for line in out.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if pid.isdigit():
            rows.append((int(pid), cmd))
    return rows


def ours(resources: Path, app: Path, extra: list[Path]):
    roots = (str(resources), str(app.resolve()), *(str(p.resolve()) for p in extra))
    me = os.getpid()
    return [(p, exe) for p, exe in processes() if p != me and exe.startswith(roots)]


def port_free() -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", PORT)) != 0


def self_check(resources: Path, env: dict) -> None:
    backend = resources / "backend" / ("sona-backend.exe" if WINDOWS else "sona-backend")
    result = Path(tempfile.mkdtemp()) / "self-check.json"
    started = time.perf_counter()
    proc = subprocess.run([str(backend), "--self-check", str(result)], env=env, capture_output=True, text=True, timeout=600, check=False)
    if not result.exists():
        report(False, "auto-contrôle du backend", f"aucun résultat (code {proc.returncode}) {proc.stderr[-300:]}")
        return
    data = json.loads(result.read_text(encoding="utf-8"))
    for check in data["checks"]:
        report(check["ok"], f"auto-contrôle : {check['name']}", check["detail"])
    yt = data.get("ytdlp", {})
    report(yt.get("source") == "bundled", "yt-dlp embarqué chargé", f"{yt.get('version')} ({yt.get('source')})")
    print(f"  auto-contrôle en {time.perf_counter() - started:.1f} s")


def network(warn_only: bool = True) -> None:
    try:
        track = post("/api/tracks", {"url": PUBLIC_AUDIO})["id"]
        state = last_event(f"/api/tracks/{track}/events", ("ready", "error"), 180)
        if not state or state["status"] != "ready":
            report(False, "analyse d'un fichier public", str(state and state.get("error")), warn_only)
            return
        report(True, "analyse d'un fichier public", f"{state.get('duration')} s, {state['source']['codec']}")
        export = post(f"/api/tracks/{track}/export", {
            "start": 0, "end": min(3, state["duration"]), "fadeIn": 0, "fadeOut": 0, "format": "mp3", "quality": "192",
            "title": "Essai", "artist": "Sona", "album": "", "squareCover": True, "includeCover": False})["id"]
        done = last_event(f"/api/exports/{export}/events", ("done", "error", "cancelled"), 120)
        report(bool(done) and done["status"] == "done", "export MP3 par l'application", str(done and (done.get("filename") or done.get("error"))), warn_only)
    except (OSError, urllib.error.URLError, KeyError, ValueError) as exc:
        report(False, "réseau", str(exc), warn_only)


def close(app: subprocess.Popen, how: str) -> str:
    if how == "auto":
        how = "windows" if WINDOWS else ("macos" if sys.platform == "darwin" else "signal")
    if how == "windows":  # WM_CLOSE, comme le bouton de fermeture
        subprocess.run(["taskkill", "/PID", str(app.pid)], capture_output=True, check=False)
    elif how == "macos":  # même chemin que ⌘Q
        try:
            subprocess.run(["osascript", "-e", 'tell application id "io.github.teddygreze.sona" to quit'],
                           capture_output=True, timeout=30, check=False)
        except subprocess.TimeoutExpired:  # autorisation d'automatisation refusée ou en attente : signal
            how = "signal (osascript bloqué)"
            app.send_signal(signal.SIGTERM)
    else:
        app.send_signal(signal.SIGTERM)
    try:
        app.wait(timeout=20)
    except subprocess.TimeoutExpired:
        app.kill()
        return f"{how} (forcé)"
    return how


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--resources", required=True, type=Path)
    parser.add_argument("--close", default="auto", choices=("auto", "windows", "macos", "signal"))
    parser.add_argument("--label", default=platform.platform())
    parser.add_argument("--extra-root", action="append", default=[], type=Path,
                        help="autre dossier de l'application à surveiller à la fermeture (AppImage extraite, .app…)")
    args = parser.parse_args()
    resources = args.resources.resolve()
    data = Path(tempfile.mkdtemp(prefix="sona-smoke-"))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SONA_", "PYTHON", "VIRTUAL_ENV", "UV_"))}
    env.update(PATH=system_path(), SONA_DATA_DIR=str(data / "data"), SONA_CACHE_DIR=str(data / "cache"))

    print(f"== {args.label}\n== application : {args.app}\n== ressources : {resources}", flush=True)
    self_check(resources, {**env, "SONA_BUNDLED_BIN": str(resources / "bin")})

    started = time.perf_counter()
    app = subprocess.Popen([str(args.app)], env={**env, "SONA_DESKTOP_PORT": str(PORT)}, stdin=subprocess.DEVNULL)
    health = wait_for(lambda: get("/api/health"), 120)
    report(bool(health), "serveur de l'application joignable", f"{time.perf_counter() - started:.1f} s après le lancement")
    page = wait_for(lambda: get("/api/system").get("client"), 120)
    report(bool(page), "page chargée dans la WebView", f"{time.perf_counter() - started:.1f} s après le lancement")
    if health:
        system = get("/api/system", timeout=30)
        for c in system["checks"]:
            report(c["ok"], f"diagnostic : {c['name']}", c.get("version") or c.get("hint", ""))
        report(system["cspViolations"] == 0, "aucune violation de CSP", f"{system['cspViolations']} violation(s)")
        updates = get("/api/system/ytdlp", timeout=30)
        report(updates.get("supported") is True, "mise à jour autonome de yt-dlp disponible", f"source {updates.get('source')}")
        client = system.get("client") or {}
        report(client.get("desktop") is True, "pont de bureau présent dans la page", client.get("userAgent", "")[:120])
        choice, can = client.get("previewChoice"), client.get("canPlay", {})
        coherent = (choice is None and can.get("webm")) or (choice is not None and (can.get(choice) or choice == "wav"))
        report(bool(coherent), "repli de pré-écoute cohérent", f"WebM/Opus « {can.get('webm')} », choix : {choice or 'source telle quelle'}, {can}")
        if page:
            time.sleep(2)  # violations tardives éventuelles
            late = get("/api/system", timeout=30)["cspViolations"]
            report(late == 0, "aucune violation de CSP après chargement", f"{late} violation(s)")
        network()

    how = close(app, args.close)
    gone = wait_for(lambda: not ours(resources, args.app, args.extra_root), 20, 0.5)
    left = [exe[:160] for _, exe in ours(resources, args.app, args.extra_root)]
    report(bool(gone), f"fermeture ({how}) sans processus restant", "; ".join(left) or "aucun")
    report(bool(wait_for(port_free, 10)), "port libéré")

    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"### Test de fumée : {args.label}\n\n| | Vérification | Détail |\n|---|---|---|\n" + "\n".join(summary) + "\n\n")
    for w in warnings:
        print(f"::warning::{w}")
    for f in failures:
        print(f"::error::{f}")
    print(f"\n{len(failures)} échec(s), {len(warnings)} avertissement(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
