# Sona en application de bureau : feuille de route

Validée le 11 décembre 2026, sur la branche `desktop`. `main` reste intact jusqu'à des builds verts sur les 4 cibles.

## Décisions

- **Enveloppe** : Tauri 2. Le backend Python existant est figé avec PyInstaller **en `--onedir`** et embarqué dans les
  ressources Tauri (démarrage plus rapide, beaucoup moins de faux positifs antivirus qu'en `--onefile`, notamment
  Bitdefender). La fenêtre charge `http://127.0.0.1:<port libre>` : garde d'hôte, d'origine, `Sec-Fetch-Site` et CSP
  restent celles d'aujourd'hui. `uv run sona` dans le navigateur reste le mode de développement.
- **Cibles** : Windows x64, macOS Apple Silicon, macOS Intel, Linux x64 (AppImage et `.deb`). Pas d'ARM Linux.
- **Écritures sur disque** : plus aucun téléchargement par la WebView. Une commande Tauri ouvre la boîte de dialogue
  native, puis Rust demande au backend de copier le fichier, avec un **jeton secret par lancement** que la page ne
  connaît pas. Le chemin ne passe jamais par la page.
- **Binaires** : ffmpeg et ffprobe (variante LGPL), runtime JavaScript (QuickJS-ng si son surcoût mesuré sur YouTube
  reste sous ~2 s, sinon Deno), versions et SHA-256 épinglées dans un manifeste. Dans l'application installée, seules
  les copies embarquées sont utilisées, jamais le `PATH`.
- **Mise à jour de yt-dlp sans uv** : paquets `yt-dlp` et `yt-dlp-ejs` depuis PyPI via `netguard`, SHA-256 vérifiés,
  installés dans le dossier de données, auto-test dans un processus séparé (import, scripts EJS, **garde anti-SSRF
  toujours active**), activation au redémarrage du backend, retour automatique à la version embarquée en cas d'échec.
- **Pré-écoute** : l'interface vérifie avec `canPlayType` que la WebView lit le format source (souvent WebM/Opus) ;
  sinon le serveur fournit une copie transcodée (M4A, Ogg/Opus ou WAV, le premier que la WebView sait lire).
- **Données** : dossiers standards de chaque système (`%LOCALAPPDATA%\Sona`, `~/Library/Application Support/Sona`,
  `~/.local/share/sona` ; cache macOS dans `~/Library/Caches/Sona`). L'ancien `%LOCALAPPDATA%\Musique` est déplacé
  au premier lancement ; si le déplacement échoue, l'ancien dossier reste utilisé.
- **Hors périmètre** : mise à jour automatique de Sona elle-même.

## Décisions prises en cours de route (lot 3)

- **Runtime JS : Deno.** Mesuré sur 3 vidéos YouTube, cache de yt-dlp compris : QuickJS-ng 6,8 à 7,1 s par
  analyse, Deno 3,4 à 4,7 s, Node 3,4 à 4,0 s. Le surcoût de QuickJS-ng (2,5 à 3,5 s) dépasse le seuil de 2 s.
- **Installation Windows pour tous les utilisateurs** (Program Files, autorisation administrateur) : en mode
  « utilisateur courant », Tauri installe dans `%LOCALAPPDATA%\Sona`, qui est le dossier des données (cookies
  compris). Programmes et données restent ainsi séparés ; le zip portable sert les PC sans droits d'administration.
- **Commande de maintenance** `sona-backend --ytdlp-install <version> <résultat>` : installe une version précise
  de yt-dlp avec les mêmes vérifications (support, essais de retour arrière).
- **Poids mesuré** (Windows) : installateur 117 Mo, zip 154 Mo, 346 Mo installés, dont FFmpeg 161 Mo (codecs
  vidéo inutiles à Sona : un FFmpeg audio sur mesure le réduirait fortement) et Deno 97 Mo.

## Lots

1. **Socle, en mode dev** : résolution des binaires (`binaries.py`), lancement des sous-processus sans console,
   migration des données, enregistrement natif côté serveur (jeton, nom libre « (2) », écriture atomique),
   pré-écoute de repli.
2. **Fenêtre Tauri en dev, sous Windows** : port libre, jeton, instance unique, menus et raccourcis (`Cmd` sur macOS,
   `Cmd+Q`), fermeture propre sans processus orphelin, boîtes de dialogue, repli pour « Coller », glisser-déposer,
   CSP sans violation (violations remontées au backend). Vérifier avant : Rust, Cargo et Build Tools Windows.
3. **Backend figé et binaires embarqués** : PyInstaller `--onedir` dans les ressources Tauri, choix QuickJS-ng ou
   Deno sur mesure, mise à jour autonome de yt-dlp. Installateur Windows et zip portable, puis test réel avec un
   `PATH` vidé et sans uv : recherche, découpe, export, dossier, mise à jour, diagnostic, fermeture.
4. **CI GitHub Actions** : Windows, macOS ARM (`macos-15` ou `macos-26`), macOS Intel (`macos-15-intel`), Linux x64
   (Ubuntu 22.04). Signature ad-hoc sur macOS (`codesign --force --deep -s -`) des binaires embarqués et du `.app`.
   Test de fumée sur chaque runner, publication sur un tag `v*` dans GitHub Releases, section Téléchargement du
   README avec l'aide SmartScreen et Gatekeeper. Fusion dans `main` après des builds verts.
