# Feuille de route — 5 lots (validée le 2026-12-10)

Chaque lot : tests d'abord, test réel dans Chrome (captures clair/sombre/mobile), commit, compte rendu, validation
avant le lot suivant. Interface minimaliste façon Apple : réglages avancés et diagnostic toujours discrets.

## Lot 1 — Recherche dans la barre
- Texte sans lien + Entrée → recherche YouTube (`ytsearch8:`), file dédiée, cache 10 min. Pas de recherche à la frappe.
- Résultats sous la barre : miniature, titre, chaîne, durée ; clic = ouvrir, « + » / Ctrl+Entrée = ajouter ; ↑/↓, Échap.
- **Indicateur de chargement dans la barre** pendant la recherche.
- **Ne jamais écraser une piste modifiée** : si la piste ouverte est retouchée, « ouvrir » l'ajoute à la file
  (la piste actuelle y reste) et ouvre le résultat ; sinon le résultat la remplace.

## Lot 2 — Réglages, diagnostic, cookies, mise à jour
- Roue dentée discrète → Comptes, Métadonnées, Mises à jour, Diagnostic. Config serveur dans `%LOCALAPPDATA%\Musique\config.json`.
- Cookies : Aucun / Firefox / fichier `cookies.txt` (jamais renvoyé au navigateur) ; usage
  **« Seulement si nécessaire » par défaut** (second essai si limite d'âge / connexion requise) ou **« Toujours »**
  (ex. flux Premium 256 kb/s).
- Mise à jour yt-dlp + yt-dlp-ejs via `uv lock --upgrade-package`, sauvegarde de `uv.lock`, auto-test, retour arrière, redémarrage.

## Lot 3 — Métadonnées, pochettes, paroles
- iTunes puis Deezer (actifs d'office) ; score titre/artiste + durée de la **sélection**.
- AcoustID (empreinte ffmpeg chromaprint sur la zone coupée) **inactif tant qu'aucune clé n'est saisie**.
- **Pochette intégrée plafonnée à ~1200×1200 JPEG.**
- Paroles LRCLIB : synchro seulement si durée ±3 s. **Pas de timestamps dans `©lyr` (M4A) ni dans les champs qui
  ne les interprètent pas** : texte propre ; synchro dans `SYLT` (MP3), `LYRICS` (FLAC/Opus/Ogg) et `.lrc`.
- Validation en un clic, rien d'appliqué sans action ; « Appliquer les correspondances sûres » pour le lot.

## Lot 4 — Volume homogène
- Non / Tags ReplayGain (référence standard ReplayGain, compatible « Original ») / Normaliser EBU R128 deux passes
  à **-14 LUFS**, -1 dBTP, fréquence de sortie forcée.
- En mode ReplayGain, écrire aussi **`iTunNORM` (Sound Check)** sur MP3/M4A pour Apple Music / iPhone.
- Opus : `R128_TRACK_GAIN` ; WAV : désactivé.

## Lot 5 — Éditeur
- Pics 100/s stockés en binaire, servis par tranches ; zoom (Ctrl+molette, pincement, ±, « Z » sur la sélection),
  mini-carte ; Annuler/Rétablir par piste (Ctrl+Z / Ctrl+Maj+Z), un glissement = une étape.
