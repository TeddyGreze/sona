"""Ce dont l'enveloppe de bureau a besoin côté serveur : arrêt à la demande, CSP du canal Tauri,
remontée des violations de CSP (vérifiées par les tests de fumée sur chaque WebView)."""

import time

import pytest
from fastapi.testclient import TestClient

from sona.api import create_app
from sona.config import Settings

TOKEN = "jeton-du-lancement-0123456789abcdef"
PAGE = {"origin": "http://127.0.0.1:8765"}


def make(tmp_path, token="", stop=None):
    app = create_app(Settings(cache_dir=tmp_path / "c", port=8765, desktop_token=token), stop=stop)
    return TestClient(app, base_url="http://127.0.0.1:8765")


def csp(client):
    header = client.get("/api/health").headers["content-security-policy"]
    return dict(d.strip().split(" ", 1) for d in header.split(";"))


def test_shutdown_is_only_for_the_desktop_shell(tmp_path):
    calls = []
    with make(tmp_path, stop=lambda: calls.append(1)) as c:
        assert c.post("/api/desktop/shutdown").status_code == 404
    with make(tmp_path, TOKEN, stop=lambda: calls.append(1)) as c:
        assert c.post("/api/desktop/shutdown", headers=PAGE).status_code == 403
        res = c.post("/api/desktop/shutdown", headers={"x-sona-token": TOKEN})
        assert res.status_code == 202
        time.sleep(0.4)  # l'arrêt part juste après la réponse
    assert calls == [1]


def test_desktop_csp_allows_only_the_tauri_channel_in_addition(tmp_path):
    with make(tmp_path) as c:
        browser = csp(c)
    with make(tmp_path, TOKEN) as c:
        desktop = csp(c)
    assert browser["connect-src"] == "'self'"
    assert desktop["connect-src"] == "'self' ipc: http://ipc.localhost"
    assert desktop["script-src"] == "'self'"  # inchangé : aucun script inline
    assert {k: v for k, v in desktop.items() if k != "connect-src"} == {k: v for k, v in browser.items() if k != "connect-src"}


def test_csp_violations_are_counted_and_logged(tmp_path):
    with make(tmp_path) as c:
        assert c.get("/api/system").json()["cspViolations"] == 0
        res = c.post("/api/diagnostics/csp", json={"directive": "style-src-elem", "blocked": "inline"}, headers=PAGE)
        assert res.status_code == 204
        system = c.get("/api/system").json()
        assert system["cspViolations"] == 1
        assert any("style-src-elem" in e["message"] for e in system["errors"])


@pytest.mark.parametrize("body", [{"directive": "x" * 500, "blocked": ""}, {"blocked": "inline"}])
def test_csp_reports_are_validated(tmp_path, body):
    with make(tmp_path) as c:
        assert c.post("/api/diagnostics/csp", json=body, headers=PAGE).status_code == 422


def test_other_sites_cannot_report(tmp_path):
    with make(tmp_path) as c:
        res = c.post("/api/diagnostics/csp", json={"directive": "a", "blocked": "b"}, headers={"origin": "https://evil.example"})
        assert res.status_code == 403
