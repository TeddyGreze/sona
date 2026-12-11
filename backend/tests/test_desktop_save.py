"""Enregistrement natif de l'application de bureau : l'enveloppe ouvre la boîte de dialogue système, puis
transmet le chemin choisi avec le jeton du lancement. La page, elle, ne connaît jamais ce jeton."""

import zipfile

import pytest

from sona import desktop

from .test_api import batch_body, client, events, ready_track  # noqa: F401

TOKEN = "jeton-du-lancement-0123456789abcdef"
AUTH = {"x-sona-token": TOKEN}


@pytest.fixture
def app(monkeypatch, request):
    monkeypatch.setenv("SONA_DESKTOP_TOKEN", TOKEN)
    return request.getfixturevalue("client")


def done_export(c):
    track_id, _ = ready_track(c)
    export_id = c.post(f"/api/tracks/{track_id}/export", json={
        "start": 0, "end": 4, "fadeIn": 0, "fadeOut": 0, "format": "mp3", "quality": "192",
        "title": "One More Time", "artist": "Daft Punk", "album": "", "squareCover": True, "includeCover": False,
    }).json()["id"]
    assert events(c, f"/api/exports/{export_id}/events")[-1]["status"] == "done"
    return export_id


def done_batch(c):
    ids = [ready_track(c)[0] for _ in range(2)]
    batch_id = c.post("/api/batches", json=batch_body(ids)).json()["id"]
    assert events(c, f"/api/batches/{batch_id}/events")[-1]["status"] == "done"
    return batch_id


class TestFreeName:
    def test_unused_name_is_kept(self, tmp_path):
        assert desktop.free_name(tmp_path, "a.mp3") == "a.mp3"

    def test_existing_files_are_never_overwritten(self, tmp_path):
        (tmp_path / "a.mp3").write_bytes(b"")
        assert desktop.free_name(tmp_path, "a.mp3") == "a (2).mp3"
        (tmp_path / "a (2).mp3").write_bytes(b"")
        assert desktop.free_name(tmp_path, "a.mp3") == "a (3).mp3"

    def test_name_without_extension(self, tmp_path):
        (tmp_path / "notes").write_bytes(b"")
        assert desktop.free_name(tmp_path, "notes") == "notes (2)"


def test_routes_do_not_exist_outside_the_desktop_app(client, tmp_path):
    res = client.post("/api/desktop/save", json={"kind": "zip", "id": "x", "path": str(tmp_path / "a.zip")}, headers=AUTH)
    assert res.status_code == 404


def test_the_page_cannot_write_without_the_token(app, tmp_path):
    export_id = done_export(app)
    body = {"kind": "export", "id": export_id, "path": str(tmp_path / "a.mp3")}
    page = {"origin": "http://127.0.0.1:8765"}
    assert app.post("/api/desktop/save", json=body, headers=page).status_code == 403
    assert app.post("/api/desktop/save", json=body, headers={**page, "x-sona-token": "devine"}).status_code == 403
    assert not (tmp_path / "a.mp3").exists()


def test_token_is_never_sent_to_the_page(app):
    for path in ("/api/settings", "/api/system", "/api/health"):
        assert TOKEN not in app.get(path).text


def test_save_track_to_the_chosen_path(app, tmp_path):
    export_id = done_export(app)
    dest = tmp_path / "Mes morceaux" / "One More Time.mp3"
    dest.parent.mkdir()
    res = app.post("/api/desktop/save", json={"kind": "export", "id": export_id, "path": str(dest)}, headers=AUTH)
    assert res.status_code == 200, res.text
    assert res.json()["name"] == "One More Time.mp3"
    assert dest.read_bytes() == app.get(f"/api/exports/{export_id}/file").content
    assert [p.name for p in dest.parent.iterdir()] == ["One More Time.mp3"]  # aucun fichier temporaire laissé


@pytest.mark.parametrize("make_path", [
    lambda tmp: "relatif/a.mp3",
    lambda tmp: str(tmp / "dossier-absent" / "a.mp3"),
    lambda tmp: str(tmp),  # un dossier, pas un fichier
])
def test_invalid_destinations_are_refused(app, tmp_path, make_path):
    export_id = done_export(app)
    res = app.post("/api/desktop/save", json={"kind": "export", "id": export_id, "path": make_path(tmp_path)}, headers=AUTH)
    assert res.status_code == 422


def test_missing_lyrics_is_a_clear_404(app, tmp_path):
    export_id = done_export(app)
    res = app.post("/api/desktop/save", json={"kind": "exportLrc", "id": export_id, "path": str(tmp_path / "a.lrc")}, headers=AUTH)
    assert res.status_code == 404 and "paroles" in res.json()["detail"].lower()


def test_save_zip(app, tmp_path):
    batch_id = done_batch(app)
    dest = tmp_path / "lot.zip"
    res = app.post("/api/desktop/save", json={"kind": "zip", "id": batch_id, "path": str(dest)}, headers=AUTH)
    assert res.status_code == 200, res.text
    with zipfile.ZipFile(dest) as zf:
        assert zf.namelist() == ["Daft Punk - One More Time.mp3", "Daft Punk - One More Time (2).mp3"]


def test_save_batch_file(app, tmp_path):
    batch_id = done_batch(app)
    dest = tmp_path / "x.mp3"
    res = app.post("/api/desktop/save", json={"kind": "batchFile", "id": batch_id, "index": 1, "path": str(dest)}, headers=AUTH)
    assert res.status_code == 200 and dest.stat().st_size > 0


def test_save_whole_batch_into_a_folder_without_overwriting(app, tmp_path):
    batch_id = done_batch(app)
    folder = tmp_path / "Musique"
    folder.mkdir()
    (folder / "Daft Punk - One More Time.mp3").write_bytes(b"deja la")
    res = app.post("/api/desktop/save-folder", json={"batchId": batch_id, "dir": str(folder)}, headers=AUTH)
    assert res.status_code == 200, res.text
    assert res.json()["saved"] == ["Daft Punk - One More Time (2).mp3", "Daft Punk - One More Time (3).mp3"]
    assert (folder / "Daft Punk - One More Time.mp3").read_bytes() == b"deja la"
    assert sorted(p.name for p in folder.iterdir()) == [
        "Daft Punk - One More Time (2).mp3", "Daft Punk - One More Time (3).mp3", "Daft Punk - One More Time.mp3"]


def test_folder_must_exist(app, tmp_path):
    batch_id = done_batch(app)
    res = app.post("/api/desktop/save-folder", json={"batchId": batch_id, "dir": str(tmp_path / "absent")}, headers=AUTH)
    assert res.status_code == 422


def test_batch_state_gives_the_page_the_unnumbered_name(client):
    """Le mode navigateur numérote lui aussi une seule fois face au dossier choisi."""
    ids = [ready_track(client)[0] for _ in range(2)]
    batch_id = client.post("/api/batches", json=batch_body(ids)).json()["id"]
    items = events(client, f"/api/batches/{batch_id}/events")[-1]["items"]
    assert [i["filename"] for i in items] == ["Daft Punk - One More Time.mp3", "Daft Punk - One More Time (2).mp3"]
    assert [i["baseName"] for i in items] == ["Daft Punk - One More Time.mp3"] * 2


def test_save_one_batch_file_into_a_folder(app, tmp_path):
    """Écriture au fil de l'eau : chaque fichier du lot part dans le dossier dès qu'il est prêt."""
    batch_id = done_batch(app)
    folder = tmp_path / "Musique"
    folder.mkdir()
    for index in (1, 0):
        res = app.post("/api/desktop/save-folder", json={"batchId": batch_id, "dir": str(folder), "index": index}, headers=AUTH)
        assert res.status_code == 200, res.text
    assert sorted(p.name for p in folder.iterdir()) == ["Daft Punk - One More Time (2).mp3", "Daft Punk - One More Time.mp3"]


def test_unknown_batch_index_is_404(app, tmp_path):
    batch_id = done_batch(app)
    res = app.post("/api/desktop/save-folder", json={"batchId": batch_id, "dir": str(tmp_path), "index": 9}, headers=AUTH)
    assert res.status_code == 404
