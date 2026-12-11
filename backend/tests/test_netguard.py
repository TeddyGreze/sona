import http.server
import socket
import threading

import httpx
import pytest

from sona import extract, netguard

REAL_GETADDRINFO = socket.getaddrinfo


@pytest.fixture
def fake_dns(monkeypatch):
    """« evil.test » et « rebind.test » résolvent vers 127.0.0.1, « pub.test » vers une IP publique."""
    table = {"evil.test": "127.0.0.1", "rebind.test": "127.0.0.1", "lan.test": "192.168.1.1", "pub.test": "93.184.216.34", "v6.test": "::1"}

    def getaddrinfo(host, port, *args, **kwargs):
        if host in table:
            ip = table[host]
            family = socket.AF_INET6 if ":" in ip else socket.AF_INET
            addr = (ip, port or 0, 0, 0) if family == socket.AF_INET6 else (ip, port or 0)
            return [(family, socket.SOCK_STREAM, 6, "", addr)]
        return REAL_GETADDRINFO(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.mark.parametrize(
    "ip,public",
    [
        ("93.184.216.34", True), ("2606:4700::1111", True),
        ("127.0.0.1", False), ("10.1.2.3", False), ("172.16.0.1", False), ("192.168.1.1", False),
        ("169.254.169.254", False), ("100.64.0.1", False), ("0.0.0.0", False), ("::1", False),
        ("fe80::1", False), ("fd00::1", False), ("::ffff:127.0.0.1", False), ("224.0.0.1", False),
    ],
)
def test_is_public_ip(ip, public):
    assert netguard.is_public_ip(ip) is public


@pytest.mark.parametrize("url", ["http://evil.test/", "https://lan.test:8443/x", "http://v6.test/"])
def test_check_url_rejects_names_resolving_to_private(fake_dns, url):
    with pytest.raises(netguard.BlockedAddress):
        netguard.check_url(url)


def test_check_url_accepts_public(fake_dns):
    netguard.check_url("https://pub.test/a")


def test_http_client_blocks_redirect_to_local(fake_dns):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        if request.url.host == "pub.test":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1:9/interne"})
        return httpx.Response(200, content=b"secret")

    with netguard.client(transport=httpx.MockTransport(handler), follow_redirects=True) as c:
        with pytest.raises(httpx.HTTPError):
            c.get("https://pub.test/thumb.jpg")
    assert seen == ["https://pub.test/thumb.jpg"]  # la cible locale n'est jamais contactée


class _Recorder(http.server.BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self):
        _Recorder.hits.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html><body>interne</body></html>")

    def log_message(self, *a):
        pass


@pytest.fixture
def local_service():
    _Recorder.hits = []
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Recorder)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


def test_ytdlp_cannot_reach_local_service_through_dns(fake_dns, local_service):
    with pytest.raises(extract.SourceError, match="adresse locale"):
        extract.analyze(f"http://rebind.test:{local_service}/page")
    assert _Recorder.hits == []


def test_thumbnail_redirect_to_local_is_not_followed(fake_dns, local_service, monkeypatch):
    def handler(request):
        if request.url.host == "pub.test":
            return httpx.Response(302, headers={"Location": f"http://127.0.0.1:{local_service}/interne-secret"})
        return httpx.Response(200, content=b"x", headers={"content-type": "image/png"})

    monkeypatch.setattr(netguard, "_default_transport", lambda: httpx.MockTransport(handler))
    assert extract.fetch_cover({"thumbnail": "https://pub.test/redirect"}) is None
    assert _Recorder.hits == []


def test_create_track_rejects_local_hostname(fake_dns):
    from fastapi.testclient import TestClient

    from sona.api import create_app
    from sona.config import Settings

    with TestClient(create_app(Settings(port=8765)), base_url="http://127.0.0.1:8765") as c:
        res = c.post("/api/tracks", json={"url": "http://evil.test/video"})
    assert res.status_code == 422 and "locale" in res.json()["detail"]


def test_guard_follows_the_yt_dlp_copy_actually_loaded():
    """Retour à la version embarquée après l'échec d'une mise à jour : la garde doit s'appliquer au module
    réellement chargé, pas seulement au premier."""
    import urllib3.util.connection
    from yt_dlp.networking import _urllib

    netguard.install_ytdlp_guard()
    assert netguard.ytdlp_guard_active()
    for module in (_urllib, urllib3.util.connection):  # une autre copie des modules, sans la garde
        module.create_connection = module.create_connection.__wrapped__
    assert not netguard.ytdlp_guard_active()
    netguard.install_ytdlp_guard()
    assert netguard.ytdlp_guard_active()
    netguard.install_ytdlp_guard()  # idempotent : pas de double enveloppe
    assert not getattr(getattr(_urllib.create_connection, "__wrapped__", None), "_sona_guard", False)
