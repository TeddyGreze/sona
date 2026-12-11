# Composants tiers embarqués dans Sona

Sona est distribué sous licence MIT. L'application embarque les composants suivants, chacun sous sa propre licence.

| Composant | Version | Licence | Source |
|---|---|---|---|
| FFmpeg (ffmpeg, ffprobe et bibliothèques partagées) | 8.1, build LGPL de FFmpeg-Builds | LGPL 2.1 ou ultérieure (texte joint : `bin/licenses/ffmpeg-LICENSE.txt`) | https://ffmpeg.org, https://github.com/FFmpeg-Builds/FFmpeg-Builds |
| Deno | 2.9.9 | MIT | https://github.com/denoland/deno |
| Python | 3.14 | PSF License | https://www.python.org |
| PyInstaller (chargeur) | 6.22 | GPL 2 avec exception pour les programmes générés | https://pyinstaller.org |
| yt-dlp, yt-dlp-ejs | voir Réglages › Diagnostic | Unlicense | https://github.com/yt-dlp/yt-dlp |
| FastAPI, Starlette, Uvicorn, httpx | — | BSD / MIT | https://fastapi.tiangolo.com |
| mutagen | — | GPL 2 ou ultérieure | https://github.com/quodlibet/mutagen |
| Pillow | — | MIT-CMU | https://python-pillow.org |
| Tauri | 2 | MIT / Apache 2.0 | https://tauri.app |

FFmpeg est utilisé sous forme de bibliothèques partagées non modifiées ; vous pouvez les remplacer par vos propres
versions compatibles dans le dossier `bin` de l'application.
