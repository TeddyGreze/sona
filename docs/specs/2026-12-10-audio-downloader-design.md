# Design — Outil local de téléchargement et de découpe audio

## Intention
Un outil web local, au quotidien, pour récupérer l'audio d'un lien (YouTube, SoundCloud, TikTok, Bandcamp, etc.),
le découper proprement (intros/outros de clips), le taguer et l'exporter. Qualité « studio grand public »,
design inspiré d'Apple. Usage principal : **un morceau à la fois**.

## Objectifs
- Coller une URL → métadonnées en ~1-2 s, forme d'onde dès que la piste audio est en cache.
- Découpe précise (onde + timestamps), écoute autour des points de coupe, boucle, fondus.
- Suggestions de coupe : chapitres, SponsorBlock `music_offtopic` (YouTube), détection de silence.
- Formats : MP3, M4A (AAC), OPUS, OGG (Vorbis), FLAC, WAV ; mode « Original » sans ré-encodage quand possible.
- Tags (titre, artiste, album) + pochette carrée intégrés ; titre/artiste pré-nettoyés et éditables.
- Erreurs humaines (privé, supprimé, géo-bloqué, réseau, plateforme non supportée).

## Non-objectifs
- Service hébergé multi-utilisateur (pas d'auth, pas de quotas).
- Export en lot de playlists : une playlist affiche ses pistes, on en ouvre **une** dans l'éditeur.
- Écriture directe dans un dossier Musique : le fichier passe par le téléchargement du navigateur.

## Anti-objectifs
- Libellés trompeurs sur la qualité (WAV/FLAC depuis source compressée = aucun gain, dit explicitement).
- Télécharger la vidéo quand seul l'audio est nécessaire.
- Interface figée sans progression réelle.

## Contraintes
- Windows 11, Node 24, Python 3.14 + uv, ffmpeg 8 présents. yt-dlp installé comme dépendance du projet.
- yt-dlp exige un runtime JS pour YouTube : on active **Node** (`js_runtimes`), Deno absent.
- Serveur lié à `127.0.0.1` uniquement.

## Approches considérées
1. **FastAPI + yt-dlp en bibliothèque, front React/TS (Vite)** — retenue : API Python native de yt-dlp
   (hooks de progression, exceptions typées, zéro shell), mise à jour triviale via uv.
2. Node full-stack + yt-dlp.exe en sous-processus — une seule langue mais parsing texte fragile.
3. App desktop (Tauri/Electron) — hors demande (app web), empaquetage lourd.

## Architecture
### Backend (`backend/`, package `music`)
- `config.py` : chemins (cache dans `%LOCALAPPDATA%`/temp), TTL, plafonds.
- `doctor.py` : vérifie ffmpeg/ffprobe, version yt-dlp (alerte > 60 j), runtime JS ; messages d'installation.
- `validation.py` : URL http(s) uniquement, hôte non local/privé ; timestamps bornés ; formats en enum ; noms de fichiers assainis.
- `extract.py` : `analyze(url)` (extract_info sans download, `extract_flat` pour playlists), `download_audio(job)` (`bestaudio`, progress hook), mapping des erreurs yt-dlp → messages FR.
- `audio.py` : ffprobe, pics de forme d'onde (ffmpeg → PCM mono 8 kHz → N buckets min/max), détection de silence, export (trim `-ss/-to` après `-i` pour la précision, `afade`, encodeurs, copie de flux si possible).
- `tags.py` : mutagen (ID3 APIC, MP4 covr, FLAC/Vorbis/Opus METADATA_BLOCK_PICTURE, WAV ID3) ; recadrage pochette carré via Pillow.
- `smart.py` : nettoyage de titre (règles + tests), SponsorBlock, consolidation des suggestions.
- `jobs.py` : registre en mémoire des pistes (id UUID → état, progression, fichiers), événements SSE.
- `cache.py` : un dossier par piste, purge au démarrage + tâche périodique (TTL 2 h, plafond 2 Go).
- `api.py` : routes REST + SSE ; sert le front compilé.

### API
- `POST /api/analyze {url}` → `{kind: "track", track}` ou `{kind: "playlist", entries[]}`. Lance le téléchargement audio en arrière-plan pour une piste.
- `GET /api/tracks/{id}/events` (SSE) → progression du téléchargement, puis `ready` avec pics + suggestions.
- `GET /api/tracks/{id}/audio` → fichier source (Range supporté) pour la pré-écoute.
- `GET /api/tracks/{id}/cover` → miniature (proxy, pour l'extraction de couleur sans CORS).
- `POST /api/tracks/{id}/export {start,end,fadeIn,fadeOut,format,quality,title,artist,album,squareCover}` → job d'export, progression SSE, puis `GET /api/exports/{id}/file`.
- `GET /api/health` → résultat du doctor.

### Frontend (`frontend/`)
React + TS + Vite, wavesurfer.js v7 (peaks pré-calculés + Regions), Motion, CSS à tokens (clair/sombre auto).
États : Accueil (champ façon Spotlight, bouton Coller, ⌘/Ctrl+V global) → Analyse → Éditeur
(en-tête pochette + méta éditables, onde avec région, champs timestamps, boutons « Écouter le début / la fin »,
boucle, suggestions en chips, fondus) → Export (format, qualité, progression) → Terminé (télécharger, nouveau lien).
Raccourcis : Espace play/pause, I/O pour poser début/fin au curseur, L boucle. Couleur d'accent extraite de la pochette.

### Qualité par format
- MP3 : 320/256/192/128 kb/s (libmp3lame CBR) ou V0.
- M4A : AAC 256/192/128 ; « Original » si source AAC.
- OPUS : 160/128/96 ; « Original » si source Opus.
- OGG : Vorbis q6/q4.
- FLAC / WAV : lossless, avec note « source compressée, aucun gain ».
- « Original » = copie de flux ; avec coupe, précision à la trame (~20 ms) — signalé.

## Décisions laissées au builder
Mise en page fine, animations, nombre de buckets, valeurs exactes de TTL — jugement du builder.

## Vérification
pytest (nettoyage de titre, validation, pipeline ffmpeg sur sinus généré, tags relus par mutagen),
test bout-en-bout réel sur liens publics, Playwright pour l'UI (captures clair/sombre, flux complet).
