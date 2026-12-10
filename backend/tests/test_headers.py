import pytest
from fastapi.testclient import TestClient

from music.api import create_app
from music.config import Settings


@pytest.fixture
def client():
    with TestClient(create_app(Settings(port=8765)), base_url="http://127.0.0.1:8765") as c:
        yield c


def directives(csp: str) -> dict[str, list[str]]:
    out = {}
    for part in csp.split(";"):
        bits = part.split()
        if bits:
            out[bits[0]] = bits[1:]
    return out


@pytest.mark.parametrize("path,headers", [("/api/health", {}), ("/", {}), ("/api/health", {"Host": "evil.example"})])
def test_security_headers_everywhere(client, path, headers):
    res = client.get(path, headers=headers)
    h = res.headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert h["referrer-policy"] == "no-referrer"
    assert h["cross-origin-resource-policy"] == "same-origin"
    assert h["cross-origin-opener-policy"] == "same-origin"
    csp = directives(h["content-security-policy"])
    assert csp["default-src"] == ["'self'"]
    assert csp["script-src"] == ["'self'"]                     # aucun script inline ni eval
    assert "'unsafe-inline'" in csp["style-src"]                 # animations et positions de la forme d'onde
    assert csp["media-src"] == ["'self'", "blob:"]               # pré-écoute
    assert csp["connect-src"] == ["'self'"]
    assert csp["frame-ancestors"] == ["'none'"]
    assert csp["object-src"] == ["'none'"] and csp["base-uri"] == ["'none'"]
