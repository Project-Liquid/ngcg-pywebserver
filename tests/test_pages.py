"""Tests for the Python-rendered example page."""

from app.main import app
from app.pages import routes as pages
from fastapi.testclient import TestClient

client = TestClient(app)


def test_example_page_renders_backend_values(monkeypatch):
    monkeypatch.setattr(
        pages.recording_manager,
        "status",
        lambda: {
            "active": True,
            "filename": "live-test.crtd",
            "format": "can",
            "started_at": "2026-01-01T12:00:00Z",
            "line_count": 7,
            "error": None,
        },
    )
    monkeypatch.setattr(
        pages.serial_manager,
        "status",
        lambda: {
            "connected": True,
            "port": "/dev/ttyUSB0",
            "baud_rate": 115200,
            "error": None,
        },
    )
    monkeypatch.setattr(
        pages.data_manager,
        "recent_lines",
        lambda limit: [
            {
                "type": "serial_data",
                "timestamp": "2026-01-01T12:00:01Z",
                "data": "hello from serial",
            }
        ],
    )

    response = client.get("/example")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Lorem ipsum" in response.text
    assert "live-test.crtd" in response.text
    assert "/dev/ttyUSB0" in response.text
    assert "hello from serial" in response.text


def test_example_page_handles_empty_state(monkeypatch):
    monkeypatch.setattr(
        pages.recording_manager,
        "status",
        lambda: {
            "active": False,
            "filename": None,
            "format": None,
            "started_at": None,
            "line_count": 0,
            "error": None,
        },
    )
    monkeypatch.setattr(
        pages.serial_manager,
        "status",
        lambda: {
            "connected": False,
            "port": None,
            "baud_rate": 115200,
            "error": None,
        },
    )
    monkeypatch.setattr(pages.data_manager, "recent_lines", lambda limit: [])

    response = client.get("/example")

    assert response.status_code == 200
    assert "No serial lines yet" in response.text
