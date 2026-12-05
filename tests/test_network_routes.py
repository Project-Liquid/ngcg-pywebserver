"""Tests for backend/app/api/routes/network.py."""

from app.api.routes import network
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app, base_url="http://testserver:8000")


def test_local_ipv4_addresses_filters_and_deduplicates(monkeypatch):
    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

        def connect(self, address):
            self.address = address

        def getsockname(self):
            return ("192.168.1.42", 12345)

    monkeypatch.setattr(network.socket, "socket", lambda *args, **kwargs: FakeSocket())
    monkeypatch.setattr(
        network.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (None, None, None, None, ("192.168.1.42", 0)),
            (None, None, None, None, ("127.0.0.1", 0)),
            (None, None, None, None, ("169.254.10.2", 0)),
            (None, None, None, None, ("10.0.0.5", 0)),
        ],
    )

    assert network.local_ipv4_addresses() == ["192.168.1.42", "10.0.0.5"]


def test_network_info_lists_lan_urls(monkeypatch):
    monkeypatch.setattr(
        network,
        "local_ipv4_addresses",
        lambda: ["192.168.1.42", "10.0.0.5"],
    )

    response = client.get("/api/network/info")

    assert response.status_code == 200
    body = response.json()
    assert body["urls"] == [
        "http://192.168.1.42:8000",
        "http://10.0.0.5:8000",
    ]
    assert body["primary_url"] == "http://192.168.1.42:8000"
    assert body["port"] == 8000
    assert isinstance(body["hostname"], str)
    assert body["served_on_loopback"] is False


def test_network_info_without_lan_address(monkeypatch):
    monkeypatch.setattr(network, "local_ipv4_addresses", list)

    response = client.get("/api/network/info")

    assert response.status_code == 200
    body = response.json()
    assert body["urls"] == []
    assert body["primary_url"] is None


def test_network_info_flags_loopback_browser(monkeypatch):
    monkeypatch.setattr(network, "local_ipv4_addresses", lambda: ["192.168.1.42"])
    loopback_client = TestClient(app, base_url="http://127.0.0.1:8000")

    response = loopback_client.get("/api/network/info")

    assert response.status_code == 200
    assert response.json()["served_on_loopback"] is True


def test_network_info_omits_default_port(monkeypatch):
    monkeypatch.setattr(network, "local_ipv4_addresses", lambda: ["192.168.1.42"])
    default_port_client = TestClient(app)

    response = default_port_client.get("/api/network/info")

    assert response.status_code == 200
    body = response.json()
    assert body["port"] == 80
    assert body["urls"] == ["http://192.168.1.42"]
