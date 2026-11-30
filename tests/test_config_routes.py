"""Tests for dashboard configuration storage and routes."""

from pathlib import Path

from app.api.routes import config as config_routes
from app.main import app
from app.services.config_manager import ConfigError, ConfigStore
from fastapi.testclient import TestClient

client = TestClient(app)


def test_config_store_save_load_list_delete(tmp_path):
    store = ConfigStore(directory=tmp_path)
    config = {"version": "1.0.0", "shapes": [{"id": 1, "type": "frame-grid"}]}

    saved = store.save("my-dash", config)

    assert saved["name"] == "my-dash"
    assert (tmp_path / "my-dash.json").is_file()
    assert store.load("my-dash.json") == config
    assert store.list_configs()[0]["name"] == "my-dash"
    assert store.delete("my-dash") is True
    assert store.delete("my-dash") is False


def test_config_store_rejects_invalid_names(tmp_path):
    store = ConfigStore(directory=tmp_path)

    for name in ["../evil", "/etc/passwd", "bad name", "", "."]:
        try:
            store.resolve(name)
        except ValueError:
            pass
        else:
            raise AssertionError(f"{name!r} should be rejected")


def test_config_store_rejects_invalid_shapes(tmp_path):
    store = ConfigStore(directory=tmp_path)

    try:
        store.save("bad", {"shapes": "not a list"})
    except ConfigError as error:
        assert "shapes" in str(error)
    else:
        raise AssertionError("invalid shapes should be rejected")


def test_config_store_list_handles_missing_directory(tmp_path):
    store = ConfigStore(directory=tmp_path / "missing")

    assert store.list_configs() == []


def test_config_routes_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(config_routes.config_store, "directory", tmp_path)
    config = {"version": "1.0.0", "shapes": [{"id": 1, "type": "frame-grid"}]}

    response = client.post(
        "/api/config", json={"name": "dashboard", "config": config}
    )
    assert response.status_code == 200
    assert response.json()["name"] == "dashboard"

    listing = client.get("/api/config")
    assert listing.status_code == 200
    assert [item["name"] for item in listing.json()] == ["dashboard"]

    loaded = client.get("/api/config/dashboard")
    assert loaded.status_code == 200
    assert loaded.json() == config

    deleted = client.delete("/api/config/dashboard")
    assert deleted.status_code == 204
    assert client.get("/api/config/dashboard").status_code == 404


def test_config_routes_reject_path_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(config_routes.config_store, "directory", tmp_path)

    response = client.get("/api/config/..%2Fsecret")

    assert response.status_code in {404, 422}


def test_config_routes_reject_invalid_shapes(tmp_path, monkeypatch):
    monkeypatch.setattr(config_routes.config_store, "directory", tmp_path)

    response = client.post(
        "/api/config", json={"name": "bad", "config": {"shapes": "nope"}}
    )

    assert response.status_code == 400


def test_config_routes_delete_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(config_routes.config_store, "directory", tmp_path)

    response = client.delete("/api/config/missing")

    assert response.status_code == 404


def test_config_store_writes_atomically(tmp_path):
    store = ConfigStore(directory=tmp_path)

    store.save("one", {"shapes": []})

    assert Path(tmp_path / "one.json").is_file()
    assert list(tmp_path.glob(".*.tmp")) == []
