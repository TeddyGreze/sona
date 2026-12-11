# Sona

Une petite application locale pour récupérer l'audio d'une vidéo ou d'un son en ligne, couper ce qui
dépasse et l'exporter proprement tagué. Collez un lien, ajustez, exportez.

![Éditeur d'une piste en mode sombre : pochette, correspondance Apple Music, forme d'onde avec la sélection, fondus et réglages d'export](docs/images/interface-sombre.webp)

## Fonctionnalités

- **Liens et recherche** : YouTube, YouTube Music, SoundCloud, TikTok, Instagram, X, Twitch… (via
  [yt-dlp](https://github.com/yt-dlp/yt-dlp)), ou une recherche par titre directement dans le champ.
- **Découpe précise** : forme d'onde zoomable, poignées au centième de seconde, fondus, pré-écoute du début
  et de la fin, annuler et rétablir. Suggestions automatiques : silences, chapitres, segments hors musique
  (SponsorBlock).
- **Métadonnées** : titre, artiste, album, pochette carrée en haute définition, retrouvés sur MusicBrainz ou
  Apple Music en un clic ; paroles synchronisées intégrées ou en `.lrc`.
- **Formats** : MP3, M4A, Opus, Ogg, FLAC, WAV, ou copie du flux d'origine sans ré-encodage. Volume homogène
  en option (ReplayGain ou normalisation).
- **Plusieurs pistes** : file d'attente, playlists, export en `.zip` ou directement dans un dossier.
- **Local et discret** : tout tourne sur `127.0.0.1`, interface en clair et en sombre.

## Télécharger

L'application de bureau embarque tout ce qu'il faut (Python, FFmpeg, Deno) : rien d'autre à installer. Prenez le
fichier de votre système dans la [dernière version](https://github.com/TeddyGreze/sona/releases/latest).

| Système | Fichier |
|---|---|
| Windows 10 et 11 (64 bits) | `Sona_…_x64-setup.exe` (installateur) ou `Sona_…_x64-portable.zip` (sans installation) |
| macOS 11 ou plus récent, Apple Silicon (M1, M2…) | `Sona_…_aarch64.dmg` |
| macOS 11 ou plus récent, Intel | `Sona_…_x64.dmg` |
| Linux 64 bits (Ubuntu 22.04+, Debian 12+, Fedora 36+…) | `Sona_…_amd64.AppImage` ou `Sona_…_amd64.deb` |

**Pourquoi un avertissement à la première ouverture ?** Sona n'est pas signé par un certificat payant (plusieurs
centaines d'euros par an chez Microsoft et Apple). Le système ne connaît donc pas encore l'éditeur et prévient par
prudence. Le code est public, chaque version est construite par GitHub Actions à partir de ce dépôt, et les
empreintes SHA-256 sont publiées avec les fichiers (`SHA256SUMS.txt`).

- **Windows** : SmartScreen affiche « Windows a protégé votre ordinateur ». Cliquez sur **Informations
  complémentaires**, puis **Exécuter quand même**. L'installateur demande ensuite l'autorisation d'installer dans
  Program Files ; le zip portable, lui, se lance sans droits d'administrateur.
- **macOS** : ouvrez le `.dmg` et glissez Sona dans Applications. Au premier lancement, macOS refuse de l'ouvrir :
  allez dans **Réglages Système › Confidentialité et sécurité**, puis cliquez sur **Ouvrir quand même** en face de
  Sona (il faut l'avoir lancé une fois). Ou, dans le Terminal : `xattr -dr com.apple.quarantine /Applications/Sona.app`.
- **Linux** : l'AppImage contient sa propre WebKitGTK ; rendez-la exécutable (`chmod +x Sona_*.AppImage`) puis
  lancez-la. Sur Ubuntu 22.04 et plus, elle a besoin de FUSE 2 (`sudo apt install libfuse2`, ou `libfuse2t64` à
  partir de 24.04). Le paquet `.deb` s'installe avec `sudo apt install ./Sona_*.deb` et tire WebKitGTK 4.1 et
  GStreamer depuis votre distribution.

Vos réglages restent dans votre dossier utilisateur et ne sont pas effacés par une désinstallation.

## Installer depuis les sources

Il faut [uv](https://docs.astral.sh/uv/) (Python et ses dépendances), [Node.js](https://nodejs.org/) 20 ou
plus récent, et [ffmpeg](https://ffmpeg.org/).

**Windows**

```powershell
winget install astral-sh.uv OpenJS.NodeJS.LTS Gyan.FFmpeg
```

**macOS** (avec [Homebrew](https://brew.sh/))

```sh
brew install uv node ffmpeg
```

**Linux** (Debian, Ubuntu ; adaptez le gestionnaire de paquets ailleurs)

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
sudo apt install ffmpeg nodejs npm   # si la version de Node.js est inférieure à 20, installez-la depuis nodejs.org
```

Puis, dans tous les cas :

```sh
git clone https://github.com/TeddyGreze/sona.git
cd sona
uv sync                           # Python, yt-dlp et dépendances
npm --prefix frontend ci          # dépendances de l'interface
npm --prefix frontend run build   # compile l'interface
```

L'application est développée et testée sous Windows 11. macOS et Linux sont pris en charge par le code
(dossiers de données, permissions), mais moins éprouvés : n'hésitez pas à signaler un problème.

## Lancement

```sh
uv run sona
```

La commande vérifie ffmpeg, ffprobe, yt-dlp et Node.js, explique comment installer ce qui manque, puis ouvre
le navigateur sur http://127.0.0.1:8765. Options : `--no-browser`, variable `SONA_PORT` (8765 par défaut),
`SONA_SPONSORBLOCK=0` pour ne jamais interroger SponsorBlock.

Réglages, cookies éventuels et clé AcoustID restent hors du dépôt : `%LOCALAPPDATA%\Sona` sous Windows
(l'ancien dossier `Musique` y est déplacé au premier lancement), `~/Library/Application Support/Sona` sous macOS,
`~/.local/share/sona` sous Linux.

## Mettre à jour yt-dlp

Les plateformes changent souvent ; si un lien qui marchait échoue, mettez yt-dlp à jour. Dans l'application de
bureau : **Réglages › Mises à jour** (vérification d'intégrité, auto-test, retour arrière automatique). Depuis les sources :

```sh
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
Concurrence réglable : `SONA_WORKERS` (3 analyses/téléchargements simultanés) et `SONA_ENCODERS`
(2 conversions simultanées). Les Mix YouTube sont limités à leurs 25 premières pistes.

**Qualité.** « Original, sans ré-encodage » copie le flux source tel quel (proposé quand le format le permet et sans
fondu ; la coupe se cale alors sur les trames audio, à ~20 ms près). Exporter en FLAC ou WAV depuis une source
compressée n'améliore pas la qualité : l'interface le dit.

## Sécurité

L'outil est conçu pour un seul utilisateur, sur sa propre machine :

- le serveur n'écoute que sur `127.0.0.1` ; un en-tête `Host` étranger (DNS rebinding) est refusé ;
- l'API ne répond qu'à l'application elle-même : requêtes d'autres sites refusées (`Origin`,
  `Sec-Fetch-Site`), y compris depuis d'autres ports locaux ; aucun en-tête CORS ;
- en-têtes stricts : CSP (`script-src 'self'`), `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, CORP/COOP ;
- aucune connexion sortante vers une adresse locale ou privée (anti-SSRF), redirections comprises ;
- sous-processus (ffmpeg, uv) lancés avec des listes d'arguments, jamais via un shell ;
- noms de fichiers nettoyés (caractères interdits, noms réservés Windows, caractères invisibles) ;
- cookies et clé AcoustID uniquement dans le dossier de données de l'utilisateur (700/600 sous macOS/Linux),
  jamais renvoyés par l'API ; journal et rapport de diagnostic sans chemins personnels ni jetons d'URL ;
- téléchargements plafonnés à 2 Go, images à 15 Mo et 40 Mpx.

Risques résiduels connus : quelques sites (Bandcamp…) passent par le moteur libcurl de yt-dlp, qui
échappe à la garde anti-SSRF ; une fenêtre théorique de DNS rebinding subsiste pour les miniatures.
Ne l'exposez pas sur Internet : il n'a ni comptes ni quotas.

## Limites connues

- Vimeo exige désormais une connexion pour la plupart des vidéos, et Bandcamp oppose un challenge anti-robot
  à yt-dlp : ces sites échouent avec un message explicite.
- YouTube impose parfois quelques secondes d'attente (la durée de sa publicité) avant d'envoyer l'audio ;
  l'interface affiche un compte à rebours.
- Les directs ne sont pas pris en charge, ni les contenus de plus de 4 heures.

## Développement

```powershell
uv run pytest                    # tests backend (ajoutez -m network pour les tests en ligne)
npm --prefix frontend test       # tests frontend
$env:SONA_DEV=1; uv run sona --no-browser   # API sur :8765, autorise l'origine de dev :5173
npm --prefix frontend run dev                 # interface avec rechargement à chaud sur :5173 (proxy vers l'API)
```

**Application de bureau (en cours, branche `desktop`).** Une fenêtre Tauri 2 au-dessus du même serveur : il faut en
plus [Rust](https://rustup.rs/) et, sous Windows, les Build Tools C++ de Visual Studio.

```powershell
npm --prefix frontend run build                            # l'interface servie par le backend
cargo run --manifest-path desktop/src-tauri/Cargo.toml     # fenêtre Sona ; le backend est lancé via uv
cargo test --manifest-path desktop/src-tauri/Cargo.toml    # règles de sécurité de l'enveloppe
```

Fabriquer l'application autonome (Windows) :

```powershell
npm --prefix frontend run build
python desktop/scripts/fetch_binaries.py windows-x86_64 desktop/src-tauri/resources/bin   # ffmpeg LGPL + Deno, SHA-256 vérifiés
uv run python desktop/scripts/build_backend.py              # backend figé (PyInstaller --onedir, sans console)
npm --prefix desktop ci; npm --prefix desktop run tauri build   # installateur NSIS
python desktop/scripts/make_portable.py                     # zip portable
```

Architecture : `backend/sona` (FastAPI ; `extract` = yt-dlp en bibliothèque, `audio` = ffmpeg, `tags` = mutagen,
`smart` = suggestions, `pipeline` = orchestration, `api` = routes + SSE) et `frontend/src` (React + TypeScript).
La conception est décrite dans `docs/specs/`.

## Usage et droits d'auteur

Cet outil est destiné à un usage personnel. Téléchargez uniquement des contenus que vous avez le droit de
conserver : vos propres créations, des œuvres sous licence libre ou dans le domaine public, ou des copies
privées autorisées par la loi de votre pays. Respectez les conditions d'utilisation des plateformes et les
droits des artistes.

## Licence

[MIT](LICENSE) © 2026 Teddy Greze.

La capture d'écran montre « Monkeys Spinning Monkeys » de Kevin MacLeod
([incompetech.com](https://incompetech.com)), sous licence
[Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/).
