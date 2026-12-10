# Design — File d'attente et export multiple

## Intention
Préparer, ajuster et télécharger plusieurs pistes d'un coup sans alourdir le cas d'un seul lien.

## Décisions validées
- **Mono-piste inchangé** : un seul élément → éditeur direct. Dès 2 éléments → liste compacte ; un clic ouvre
  l'éditeur existant en vue détail (« ‹ File », « 3 sur 5 », précédente/suivante).
- **Alimentation** : plusieurs URL collées (lignes, espaces, virgules), ajouts à la volée (le bouton devient « Ajouter »),
  playlist avec cases à cocher et « Tout sélectionner ». Les Mix YouTube (`list=RD…`, hors `RDCLAK` albums) sont lus
  depuis l'URL `watch` et limités à 25 pistes.
- **Doublons** : clé canonique (ID YouTube, sinon URL normalisée sans paramètres de suivi) ; un doublon est ignoré avec
  un retour discret ; dans la playlist, les pistes déjà présentes sont marquées « Dans la file ».
- **Réglages du lot** (partagés, mémorisés) : format, qualité (« Original » si possible, sinon défaut du format, par
  piste), pochette, carré, coupe auto (Rien / Silences / SponsorBlock sinon silences) appliquée aux pistes non
  retouchées, numérotation **désactivée par défaut**.
- **Noms** : « Artiste - Titre.ext » ; collisions → « (2) », « (3) »… ; numérotation → « 01 - Artiste - Titre.ext ».
- **Concurrence** : `MUSIC_WORKERS` (3) analyses/téléchargements simultanés, `MUSIC_ENCODERS` (2) ffmpeg simultanés ;
  aperçu oEmbed hors limite. État « queued » visible.
- **Annulation** : jeton par tâche ; yt-dlp via `DownloadCancelled` levé dans le hook de progression ; sous-processus
  ffmpeg tués. Retirer une piste = annuler + supprimer ses fichiers ; annuler un lot = tuer ses encodages.
- **Export du lot** : une tâche serveur par lot, progression par piste + globale, échec isolé par piste.
  Récupération : `.zip` (ZIP_STORED) construit à la demande puis supprimé après envoi ; ou « Enregistrer dans un
  dossier » (File System Access) : `showDirectoryPicker()` appelé **immédiatement au clic**, puis chaque fichier écrit
  dès qu'il est prêt, sans écraser un fichier existant.
- **Résilience** : une ligne en erreur garde son message et propose « Réessayer » (recrée la tâche) ou « Retirer ».
- **Persistance** : file en `sessionStorage`, réglages en `localStorage`, ré-abonnement SSE au rechargement.

## Approches écartées
Vue scindée (trop large, mauvaise sur mobile) ; ZIP côté navigateur (mémoire, orchestration fragile).
