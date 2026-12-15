"""Tests for datastream configuration routes."""

from app.api.routes import datastreams as datastream_routes
from app.main import app
from app.services.datastream_manager import DatastreamManager
from fastapi.testclient import TestClient

client = TestClient(app)


def make_manager(tmp_path):
    manager = DatastreamManager(path=tmp_path / "datastreams.json")
    return manager


def test_datastream_routes_return_detected_streams(tmp_path, monkeypatch):
    manager = make_manager(tmp_path)
    manager.handle_line("12.345, 512, 23.7")
    monkeypatch.setattr(datastream_routes, "datastream_manager", manager)

    response = client.get("/api/datastreams?mode=csv")

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "csv"
    assert body["count"] == 3
    assert [stream["key"] for stream in body["streams"]] == [
        "time",
        "datapoint 1",
        "datapoint 2",
    ]


def test_datastream_routes_save_names_and_persist(tmp_path, monkeypatch):
    manager = make_manager(tmp_path)
    manager.handle_line("12.345, 512")
    monkeypatch.setattr(datastream_routes, "datastream_manager", manager)

    response = client.put(
        "/api/datastreams",
        json={"mode": "csv", "names": {"datapoint 1": "Pressure"}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["streams"][1]["name"] == "Pressure"
    assert body["streams"][1]["custom_name"] == "Pressure"
    assert (tmp_path / "datastreams.json").is_file()

    reloaded = DatastreamManager(path=tmp_path / "datastreams.json")
    assert reloaded.status("csv")["streams"][1]["name"] == "Pressure"


def test_datastream_routes_reject_invalid_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(
        datastream_routes, "datastream_manager", make_manager(tmp_path)
    )

    get_response = client.get("/api/datastreams?mode=binary")
    put_response = client.put(
        "/api/datastreams",
        json={"mode": "binary", "names": {}},
    )

    assert get_response.status_code == 422
    assert put_response.status_code == 422


def test_datastream_routes_reject_long_names(tmp_path, monkeypatch):
    manager = make_manager(tmp_path)
    manager.handle_line("1.0, 2.0")
    monkeypatch.setattr(datastream_routes, "datastream_manager", manager)

    response = client.put(
        "/api/datastreams",
        json={"mode": "csv", "names": {"datapoint 1": "x" * 65}},
    )

    assert response.status_code == 422
