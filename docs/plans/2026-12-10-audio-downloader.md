# Audio Downloader Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Outil web local : coller une URL → pré-écoute + forme d'onde → découpe/fondus → export tagué.

**Architecture:** Backend FastAPI (package `music`, yt-dlp en bibliothèque, ffmpeg en sous-processus avec listes d'arguments, mutagen pour les tags), SSE pour la progression. Front React/TS (Vite) servi en statique par FastAPI.

**Tech Stack:** Python 3.14 + uv, FastAPI, uvicorn, yt-dlp[default], mutagen, Pillow, httpx ; React 19, TypeScript, Vite, wavesurfer.js 7, motion.

**Spec:** `docs/specs/2026-12-10-audio-downloader-design.md`

## Global Constraints
- Serveur sur `127.0.0.1` uniquement ; port par défaut 8765.
- Jamais de `shell=True` ; ffmpeg/ffprobe appelés avec listes d'arguments.
- yt-dlp : `format: "bestaudio/best"`, `js_runtimes: {"node": {}}`, `noplaylist` pour une piste.
- Cache : `%TEMP%/music-cache`, TTL 2 h, plafond 2 Go, purge au démarrage + toutes les 10 min.
- Formats : `mp3, m4a, opus, ogg, flac, wav` ; qualité `original` uniquement si codec source compatible.
- Textes UI et messages d'erreur en français.

## Review Focus
1. URL avec espaces / sans schéma (`youtu.be/xyz`) → normalisée en https, pas rejetée.
2. Lien de vidéo dans une playlist (`watch?v=…&list=…`) → traite la piste, propose la playlist en option.
3. Titre avec caractères interdits Windows (`AC/DC: "Back"?`) → nom de fichier valide, tags intacts.
4. Fin de coupe ≤ début, ou au-delà de la durée → 422 lisible, pas de crash ffmpeg.
5. Source sans miniature ou miniature WebP → export réussit, pochette convertie en JPEG ou absente.

---

### Task 1: Socle backend — config, doctor, validation
**Files:** `pyproject.toml`, `backend/music/{__init__,config,doctor,validation}.py`, `backend/tests/test_validation.py`
**Produces:** `Settings` (cache_dir, ttl_s, max_cache_bytes, host, port) ; `doctor.run() -> list[Check]` (`Check(name, ok, version, hint)`) ; `normalize_url(raw: str) -> str` (lève `InvalidInput`) ; `sanitize_filename(name: str) -> str` ; `validate_range(start, end, duration) -> tuple[float, float]`.
- [ ] Tests : `normalize_url(" youtu.be/abc ")=="https://youtu.be/abc"` ; rejette `file:///c:/x`, `http://127.0.0.1/`, `http://192.168.1.2/`, `ftp://x` ; `sanitize_filename('AC/DC: "Back"?')=="AC-DC - Back"`-style sans `<>:"/\|?*`, non vide, ≤150 car., pas de nom réservé (`CON`) ; `validate_range(10,5,100)` lève ; `validate_range(0,999,100)` lève ; `(1.5, 99.0, 100)` OK.
- [ ] Implémenter, `uv run pytest` vert, commit.

### Task 2: Nettoyage de titre et suggestions de métadonnées
**Files:** `backend/music/titles.py`, `backend/tests/test_titles.py`
**Produces:** `suggest_meta(info: dict) -> Meta(title, artist, album)`.
- [ ] Tests : `"Daft Punk - One More Time (Official Video)"` + uploader `DaftPunkVEVO` → artist `Daft Punk`, title `One More Time` ; `"Stromae - Alors On Danse [Clip Officiel] 4K"` → `Alors On Danse` ; uploader `"Adele - Topic"` + title `"Hello"` → artist `Adele` ; champs yt-dlp `track`/`artist`/`album` prioritaires ; `"Song (feat. X) [Official Music Video]"` garde `(feat. X)` ; `"Title | Lyrics"` → `Title`.
- [ ] Implémenter (regex sur suffixes parasites : official video/audio/clip, lyric(s), visualizer, hd/4k/hq, remastered n'est PAS retiré), commit.

### Task 3: Pipeline audio ffmpeg
**Files:** `backend/music/audio.py`, `backend/music/formats.py`, `backend/tests/test_audio.py` (fixture : sinus 10 s + silence 2 s en tête généré par ffmpeg `lavfi`)
**Produces:** `probe(path) -> Probe(duration, codec, bitrate, sample_rate)` ; `compute_peaks(path, buckets=1600) -> list[float]` (max abs normalisé 0..1) ; `detect_silences(path) -> list[tuple[float,float]]` ; `export(src, dst, ExportSpec, on_progress) -> None` ; `formats.FORMATS` (id, ext, label, qualities, lossless) et `formats.quality_options(fmt, source_codec)`.
- [ ] Tests : peaks longueur 1600, premiers ≈0 (silence) ; silence détecté ~[0,2] ; export mp3 192 coupé 3→8 s durée 5±0.05 ; fade 1 s : premiers 100 ms RMS bas ; flac/wav/opus/ogg/m4a produisent fichier lisible au bon codec ; `quality_options("opus","opus")` contient `original`, `quality_options("mp3","opus")` non.
- [ ] Implémenter (`-ss`/`-to` après `-i`, `afade=t=out:st=end-fade`, `-progress pipe:1` pour la progression, `-map 0:a:0 -vn`), commit.

### Task 4: Tags et pochette
**Files:** `backend/music/tags.py`, `backend/tests/test_tags.py`
**Produces:** `prepare_cover(image_bytes, square: bool) -> bytes|None` (JPEG ≤1000 px) ; `write_tags(path, fmt, Meta, cover: bytes|None)`.
- [ ] Tests : image 1280×720 → carré 720 (recadrage centre) ; WebP accepté ; bytes invalides → None ; pour chaque format, relire titre/artiste/album via mutagen et présence de la pochette (sauf wav : ID3 dans RIFF).
- [ ] Implémenter, commit.

### Task 5: Extraction, jobs, cache
**Files:** `backend/music/{extract,jobs,cache,smart}.py`, `backend/tests/test_extract.py`
**Produces:** `analyze(url) -> AnalyzeResult` (track ou playlist) ; `download(track, on_progress)` ; `friendly_error(exc) -> str` ; `JobStore` (create, get, publish, subscribe async) ; `Cache.purge()` ; `smart.suggestions(track, peaks_info) -> list[Suggestion(kind, label, start, end)]` (chapitres, SponsorBlock, silence).
- [ ] Tests : `friendly_error` sur messages yt-dlp « Private video », « Video unavailable », « not available in your country », « Unsupported URL » → phrases FR ; purge supprime dossiers plus vieux que TTL et plus anciens au-delà du plafond ; test réseau marqué `@pytest.mark.network` sur un lien YouTube public.
- [ ] Implémenter, commit.

### Task 6: API HTTP + SSE
**Files:** `backend/music/{api,main}.py`, `backend/tests/test_api.py`
**Produces:** routes du spec ; `main()` (script `music` : doctor → purge → uvicorn → ouvre navigateur).
- [ ] Tests (TestClient, extract mocké) : analyze URL invalide → 422 message FR ; audio Range → 206 ; export plage invalide → 422 ; flux complet export → fichier téléchargeable avec `Content-Disposition` UTF-8.
- [ ] Implémenter, commit.

### Task 7: Front — socle, tokens, accueil, analyse
**Files:** `frontend/` (Vite React TS), `src/styles/tokens.css`, `src/api.ts`, `src/App.tsx`, `src/components/UrlBar.tsx`, `TrackHeader.tsx`, `PlaylistPicker.tsx`
- [ ] Champ façon Spotlight, bouton Coller, collage global, états animés, erreurs humaines ; `npm run build` OK ; commit.

### Task 8: Éditeur de découpe
**Files:** `src/components/WaveformEditor.tsx`, `TimeField.tsx`, `Suggestions.tsx`, `src/hooks/useHotkeys.ts`
- [ ] Onde (peaks serveur), région début/fin, champs mm:ss.mmm, Écouter le début/la fin (3 s), boucle, fondus, chips de suggestion, Espace/I/O/L ; commit.

### Task 9: Export, métadonnées, fin
**Files:** `src/components/{MetaEditor,ExportPanel,DoneCard}.tsx`
- [ ] Édition titre/artiste/album, pochette carrée on/off, format + qualité dynamiques avec notes honnêtes, progression SSE, téléchargement ; commit.

### Task 10: Polish + vérification bout en bout
- [ ] Couleur d'accent depuis la pochette, clair/sombre, responsive, focus visibles, `prefers-reduced-motion`.
- [ ] Playwright : flux complet sur lien réel, captures clair/sombre ; README (install, `uv run music`, mise à jour yt-dlp) ; commit.
