# Composants tiers embarqués dans Sona

Sona est distribué sous licence MIT. L'application embarque les composants suivants, chacun sous sa propre licence.
Les textes de licence sont dans le dossier `licenses` de l'application.

## FFmpeg (ffmpeg, ffprobe)

| Système | Build | Licence | Source |
|---|---|---|---|
| Windows x64 | FFmpeg 8.1.4, FFmpeg-Builds, bibliothèques partagées | LGPL 2.1 ou ultérieure (`licenses/ffmpeg-LICENSE.txt`) | https://github.com/FFmpeg-Builds/FFmpeg-Builds |
| Linux x64 | FFmpeg 8.1.4, FFmpeg-Builds, bibliothèques partagées | LGPL 2.1 ou ultérieure (`licenses/ffmpeg-LICENSE.txt`) | https://github.com/FFmpeg-Builds/FFmpeg-Builds |
| macOS (Apple Silicon et Intel) | FFmpeg 9.1, martin-riedl.de, statique | **GPL v3** (`licenses/ffmpeg-COPYING.GPLv3.txt`) | https://ffmpeg.martin-riedl.de |

Sous Windows et Linux, FFmpeg est utilisé sous forme de bibliothèques partagées non modifiées : vous pouvez les
remplacer par vos propres versions compatibles (dossier `bin` sous Windows, `lib` sous Linux).

Sous macOS, les binaires sont distribués sous GPL v3, sans modification. Le code source correspondant est celui de
FFmpeg 9.1 (https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz) et des bibliothèques listées par
`ffmpeg -version` ; les scripts de compilation sont publiés par l'auteur du build
(https://gitlab.com/martinr92/ffmpeg). Sur demande, nous fournissons une copie de ces sources.

## Autres composants

| Composant | Version | Licence | Source |
|---|---|---|---|
| Deno | 2.9.9 | MIT (`licenses/deno-LICENSE.md`) | https://github.com/denoland/deno |
| Python | 3.14 | PSF License | https://www.python.org |
| PyInstaller (chargeur) | 6.22 | GPL 2 avec exception pour les programmes générés | https://pyinstaller.org |
| yt-dlp, yt-dlp-ejs | voir Réglages › Diagnostic | Unlicense | https://github.com/yt-dlp/yt-dlp |
| FastAPI, Starlette, Uvicorn, httpx | — | MIT / BSD | https://fastapi.tiangolo.com |
| mutagen | — | GPL 2 ou ultérieure | https://github.com/quodlibet/mutagen |
| Pillow | — | MIT-CMU | https://python-pillow.org |
| Tauri | 2 | MIT / Apache 2.0 | https://tauri.app |
