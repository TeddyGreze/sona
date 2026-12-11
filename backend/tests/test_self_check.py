"""Auto-contrôle hors ligne du backend (tests de fumée du CI) et rapport de la page (WebView)."""

import json

import pytest
from fastapi.testclient import TestClient

from sona import self_check
from sona.api import create_app
from sona.config import Settings


def test_self_check_exercises_every_bundled_tool(tmp_path):
    result = self_check.run(tmp_path / "work", require_bundled=False)
    assert result["ok"], json.dumps(result, ensure_ascii=False, indent=1)
    names = {c["name"] for c in result["checks"]}
    assert {"ffmpeg", "ffprobe", "runtime JS", "export mp3", "export m4a", "export opus", "export flac",
            "pré-écoute ogg", "garde anti-SSRF"} <= names


def test_self_check_requires_embedded_binaries_in_the_app(tmp_path, monkeypatch):
    monkeypatch.delenv("SONA_BUNDLED_BIN", raising=False)
    result = self_check.run(tmp_path / "work", require_bundled=True)
    assert not result["ok"]
    assert any(c["name"] == "binaires embarqués" and not c["ok"] for c in result["checks"])


PAGE = {"origin": "http://127.0.0.1:8765"}
REPORT = {"userAgent": "Mozilla/5.0 AppleWebKit/605.1.15", "desktop": True, "sourceMime": 'audio/webm; codecs="opus"',
          "previewChoice": "ogg", "canPlay": {"webm": "", "m4a": "", "ogg": "probably", "wav": "maybe"}}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(cache_dir=tmp_path / "c", port=8765)), base_url="http://127.0.0.1:8765") as c:
        yield c


def test_page_report_is_kept_for_the_diagnostic(client):
    assert client.get("/api/system").json()["client"] is None
    assert client.post("/api/diagnostics/client", json=REPORT, headers=PAGE).status_code == 204
    assert client.get("/api/system").json()["client"] == REPORT


@pytest.mark.parametrize("bad", [{**REPORT, "previewChoice": "exe"}, {**REPORT, "userAgent": "x" * 2000},
                                 {**REPORT, "canPlay": {"webm": "certainement"}}])
def test_page_report_is_validated(client, bad):
    assert client.post("/api/diagnostics/client", json=bad, headers=PAGE).status_code == 422
