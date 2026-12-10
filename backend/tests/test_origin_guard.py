import pytest
from fastapi.testclient import TestClient

from music.api import create_app
from music.config import Settings


def make(dev=False):
    return TestClient(create_app(Settings(port=8765, dev=dev)), base_url="http://127.0.0.1:8765")


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173"])
def test_dev_origins_refused_by_default(origin):
    with make() as c:
        # Requête « simple » sans corps : le navigateur l'envoie sans pré-vérification CORS.
        assert c.post("/api/system/cache/clear", headers={"Origin": origin}).status_code == 403


def test_dev_origins_allowed_only_in_dev_mode():
    with make(dev=True) as c:
        assert c.post("/api/system/cache/clear", headers={"Origin": "http://localhost:5173"}).status_code == 200


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_cross_site_requests_refused_even_for_get(site):
    with make() as c:
        res = c.get("/api/search", params={"q": "x"}, headers={"Sec-Fetch-Site": site})
        assert res.status_code == 403
        assert c.get("/api/settings", headers={"Sec-Fetch-Site": site}).status_code == 403


@pytest.mark.parametrize("site", ["same-origin", "none", None])
def test_same_origin_and_direct_navigation_allowed(site):
    headers = {"Sec-Fetch-Site": site} if site else {}
    with make() as c:
        assert c.get("/api/settings", headers=headers).status_code == 200


def test_static_page_can_still_be_opened_from_a_link():
    # Ouvrir l'appli depuis un lien (autre site) reste possible : seule l'API est protégée.
    with make() as c:
        assert c.get("/api/health", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert c.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code in (200, 404)
