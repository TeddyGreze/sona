# Musique

Collez un lien (YouTube, YouTube Music, SoundCloud, TikTok, Instagram, X, Twitch…) : l'outil récupère la meilleure
piste audio, affiche sa forme d'onde, vous laisse couper l'intro et l'outro d'un clip, puis exporte un fichier
tagué (titre, artiste, album, pochette carrée).

Tout tourne en local, sur `127.0.0.1`.

## Installation

Prérequis : [uv](https://docs.astral.sh/uv/), Node.js 20+ et ffmpeg.

```powershell
winget install astral-sh.uv OpenJS.NodeJS.LTS Gyan.FFmpeg   # si besoin
uv sync                                  # Python, yt-dlp et dépendances
npm --prefix frontend ci                 # interface
npm --prefix frontend run build          # compile l'interface dans backend/music/static
```

## Lancement

```powershell
uv run music
```

La commande vérifie ffmpeg, ffprobe, yt-dlp et le runtime JavaScript, explique comment installer ce qui manque,
puis ouvre le navigateur. Options : `--no-browser`, variable `MUSIC_PORT` (8765 par défaut),
`MUSIC_SPONSORBLOCK=0` pour ne jamais interroger SponsorBlock.

## Mettre à jour yt-dlp

Les plateformes changent souvent ; si un lien qui marchait échoue, commencez par :

```powershell
uv sync --upgrade-package yt-dlp
```

Le démarrage signale une version de plus de 60 jours.

## Utilisation

| Raccourci | Action |
| --- | --- |
| `Ctrl V` n'importe où | Analyser le lien copié |
| `Ctrl K` ou `/` | Revenir au champ de lien |
| `Espace` | Lecture / pause |
| `I` / `O` | Placer le début / la fin au curseur |
| `B` / `E` | Écouter les 4 premières / dernières secondes de la sélection |
| `L` | Boucle sur la sélection |
| `←` `→` (`Maj` : 5 s) | Avancer / reculer d'1 s |
| Poignées ou champs de temps + `↑` `↓` | Ajuster de 0,1 s (`Maj` : 1 s, `Alt` : 0,01 s) |

Les suggestions de coupe viennent de SponsorBlock (segments « hors musique » sur YouTube, interrogés par préfixe
de hash : l'identifiant exact de la vidéo n'est pas envoyé), des chapitres de la vidéo et de la détection de silence.

**Plusieurs pistes.** Collez plusieurs liens d'un coup (une ligne ou un espace entre chaque), ajoutez-en à
la volée ou cochez des pistes dans une playlist : une file d'attente apparaît. Les doublons sont ignorés.
Cliquez sur une piste pour ajuster sa découpe, ses fondus ou ses métadonnées ; les réglages d'export (format,
qualité, pochette, coupe automatique, numérotation) s'appliquent au reste du lot. Le lot se récupère en `.zip`
ou, sur Chrome et Edge, directement dans un dossier de votre choix. Une piste en erreur n'arrête jamais les autres.
Concurrence réglable : `MUSIC_WORKERS` (3 analyses/téléchargements simultanés) et `MUSIC_ENCODERS`
(2 conversions simultanées). Les Mix YouTube sont limités à leurs 25 premières pistes.

**Qualité.** « Original, sans ré-encodage » copie le flux source tel quel (proposé quand le format le permet et sans
fondu ; la coupe se cale alors sur les trames audio, à ~20 ms près). Exporter en FLAC ou WAV depuis une source
compressée n'améliore pas la qualité : l'interface le dit.

## Développement

```powershell
uv run pytest                    # tests backend (ajoutez -m network pour les tests en ligne)
npm --prefix frontend test       # tests frontend
uv run music --no-browser        # API sur :8765
npm --prefix frontend run dev    # interface avec rechargement à chaud sur :5173 (proxy vers l'API)
```

Architecture : `backend/music` (FastAPI ; `extract` = yt-dlp en bibliothèque, `audio` = ffmpeg, `tags` = mutagen,
`smart` = suggestions, `pipeline` = orchestration, `api` = routes + SSE) et `frontend/src` (React + TypeScript).
La conception est décrite dans `docs/specs/`.

## Limites connues

- Vimeo exige désormais une connexion pour la plupart des vidéos, et Bandcamp oppose un challenge anti-robot
  à yt-dlp : ces sites échouent avec un message explicite.
- YouTube impose parfois quelques secondes d'attente (la durée de sa publicité) avant d'envoyer l'audio ;
  l'interface affiche un compte à rebours.
- Les directs ne sont pas pris en charge, ni les contenus de plus de 4 heures.

Usage personnel : respectez les droits des contenus que vous téléchargez.
