"""Tests for the single-page-app static file fallback."""

from app.main import SPAStaticFiles
from fastapi import FastAPI
from fastapi.testclient import TestClient


def make_client(tmp_path):
    (tmp_path / "index.html").write_text("<html>dashboard</html>", encoding="utf-8")
    (tmp_path / "asset.js").write_text("console.log('ok')", encoding="utf-8")

    app = FastAPI()
    app.mount("/", SPAStaticFiles(directory=tmp_path, html=True), name="frontend")
    return TestClient(app)


def test_client_route_serves_index(tmp_path):
    client = make_client(tmp_path)

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert "dashboard" in response.text


def test_assets_are_served_normally(tmp_path):
    client = make_client(tmp_path)

    response = client.get("/asset.js")

    assert response.status_code == 200
    assert response.text == "console.log('ok')"


def test_unknown_api_path_still_returns_404(tmp_path):
    client = make_client(tmp_path)

    response = client.get("/api/unknown")

    assert response.status_code == 404
