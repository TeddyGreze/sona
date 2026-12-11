# Backend figé de Sona (PyInstaller, --onedir, sans console). Construit par desktop/scripts/build_backend.py.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, copy_metadata

ROOT = Path(SPECPATH).resolve().parent.parent

datas = [(str(ROOT / "backend" / "sona" / "static"), "sona/static")]
binaries = []
hiddenimports = []

# yt-dlp et ses dépendances par défaut, au complet (données, binaires, sous-modules) : une mise à jour de yt-dlp
# peut s'appuyer sur n'importe quelle partie de ces paquets.
for package in ("yt_dlp", "yt_dlp_ejs", "certifi", "websockets", "requests", "urllib3", "brotli", "mutagen",
                "Cryptodome", "curl_cffi", "uvicorn", "packaging"):
    d, b, h = collect_all(package)
    datas += [x for x in d if "SelfTest" not in x[0]]
    binaries += b
    hiddenimports += [m for m in h if ".SelfTest" not in m]

# Métadonnées lues à l'exécution : versions affichées, User-Agent, contrôle des dépendances d'une mise à jour.
for dist in ("sona", "yt-dlp", "yt-dlp-ejs", "certifi", "websockets", "requests", "urllib3", "brotli", "mutagen",
             "pycryptodomex", "curl_cffi", "packaging", "fastapi", "starlette", "uvicorn", "httpx", "pillow"):
    datas += copy_metadata(dist)

# Toute la bibliothèque standard : une future version de yt-dlp peut en importer un module jusque-là inutilisé.
EXCLUDED_STDLIB = {"tkinter", "turtle", "turtledemo", "idlelib", "test", "lib2to3", "ensurepip", "venv", "pydoc_data",
                   "curses", "readline", "msilib", "nis", "ossaudiodev", "spwd", "crypt", "tty", "pty", "termios", "grp",
                   "pwd", "fcntl", "resource", "syslog", "posix", "_curses", "_tkinter"}
hiddenimports += sorted(m for m in sys.stdlib_module_names if m not in EXCLUDED_STDLIB and not m.startswith("_"))

a = Analysis(
    [str(Path(SPECPATH) / "entry.py")],
    pathex=[str(ROOT / "backend")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=sorted(EXCLUDED_STDLIB) + ["pytest", "playwright", "Cryptodome.SelfTest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="sona-backend",
    console=False,  # jamais de fenêtre de console
    upx=False,      # UPX multiplie les faux positifs antivirus
    icon=str(ROOT / "desktop" / "src-tauri" / "icons" / "icon.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="sona-backend", upx=False)
