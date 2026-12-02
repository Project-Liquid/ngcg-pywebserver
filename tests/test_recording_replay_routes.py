"""Tests for the recording and replay API routes."""

from pathlib import Path

from app.api.routes import recording as recording_routes
from app.api.routes import replay as replay_routes
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)

CRTD = """CXXRTL gcgui live capture 2026-03-29T16:24:25.879Z
0.000 R11 01 02
0.100 R11 03 04
"""


def test_recording_routes_start_record_and_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)
    recording_routes.recording_manager.stop()

    started = client.post("/api/recording/start", json={"format": "csv"})
    assert started.status_code == 200
    assert started.json()["active"] is True
    assert started.json()["format"] == "csv"

    status = client.get("/api/recording/status")
    assert status.status_code == 200
    assert status.json()["active"] is True

    recording_routes.recording_manager.record_line("1.0, 2.0")

    stopped = client.post("/api/recording/stop")
    assert stopped.status_code == 200
    assert stopped.json()["active"] is False
    assert stopped.json()["saved_as"] == started.json()["filename"]

    listing = client.get("/api/recording/list")
    assert listing.status_code == 200
    assert len(listing.json()) == 1
    path = tmp_path / listing.json()[0]["filename"]
    assert "1.0, 2.0" in path.read_text(encoding="utf-8")


def test_recording_stop_accepts_a_name(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)
    recording_routes.recording_manager.stop()

    client.post("/api/recording/start", json={"format": "can"})
    recording_routes.recording_manager.record_line("0.0 R11 01 02")

    stopped = client.post("/api/recording/stop", json={"name": "qualifying-run"})

    assert stopped.status_code == 200
    assert stopped.json()["saved_as"] == "qualifying-run.crtd"
    assert (tmp_path / "qualifying-run.crtd").exists()

    recording_routes.recording_manager.stop()


def test_recording_start_defaults_to_can(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)
    recording_routes.recording_manager.stop()

    response = client.post("/api/recording/start")

    assert response.status_code == 200
    assert response.json()["format"] == "can"
    recording_routes.recording_manager.stop()


def test_recording_start_rejects_unknown_format(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)

    response = client.post("/api/recording/start", json={"format": "binary"})

    assert response.status_code == 422


def test_recording_status_is_safe_when_idle(monkeypatch, tmp_path):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)
    recording_routes.recording_manager.stop()

    response = client.get("/api/recording/status")

    assert response.status_code == 200
    assert response.json()["active"] is False


def test_recording_download_returns_file(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)
    path = tmp_path / "sample.crtd"
    path.write_text(CRTD, encoding="utf-8")

    response = client.get("/api/recording/download/sample.crtd")

    assert response.status_code == 200
    assert response.text == CRTD
    assert "attachment" in response.headers["content-disposition"]


def test_recording_delete_removes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)
    path = tmp_path / "sample.csv"
    path.write_text("0.0, 1.0\n", encoding="utf-8")

    response = client.delete("/api/recording/sample.csv")

    assert response.status_code == 204
    assert not path.exists()


def test_recording_delete_refuses_active_file(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)
    recording_routes.recording_manager.stop()
    started = client.post("/api/recording/start", json={"format": "can"})
    filename = started.json()["filename"]

    response = client.delete(f"/api/recording/{filename}")

    assert response.status_code == 409
    recording_routes.recording_manager.stop()


def test_recording_download_and_delete_reject_unsafe_names(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)

    download = client.get("/api/recording/download/notes.txt")
    assert download.status_code == 422

    delete = client.delete("/api/recording/notes.txt")
    assert delete.status_code == 422

    missing = client.delete("/api/recording/missing.crtd")
    assert missing.status_code == 404


def test_replay_routes_load_status_seek_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(replay_routes.replay_manager, "directory", tmp_path)
    (tmp_path / "sample.crtd").write_text(CRTD, encoding="utf-8")

    loaded = client.post("/api/replay/load", json={"filename": "sample.crtd"})
    assert loaded.status_code == 200
    assert loaded.json()["loaded"] is True
    assert loaded.json()["total_messages"] == 2

    status = client.get("/api/replay/status")
    assert status.status_code == 200
    assert status.json()["filename"] == "sample.crtd"

    seeked = client.post("/api/replay/seek", json={"index": 1})
    assert seeked.status_code == 200
    assert seeked.json()["current_index"] == 1

    stepped = client.post("/api/replay/step", json={"index": 0})
    assert stepped.status_code == 200
    assert stepped.json()["current_index"] == 0
    assert stepped.json()["is_playing"] is False

    stopped = client.post("/api/replay/stop")
    assert stopped.status_code == 200
    assert stopped.json()["current_index"] == 0


def test_replay_routes_reject_missing_and_unsafe_files(tmp_path, monkeypatch):
    monkeypatch.setattr(replay_routes.replay_manager, "directory", tmp_path)

    missing = client.post("/api/replay/load", json={"filename": "missing.crtd"})
    assert missing.status_code == 404

    unsafe = client.post("/api/replay/load", json={"filename": "../secret.crtd"})
    assert unsafe.status_code == 422


def test_replay_start_requires_loaded_recording(tmp_path, monkeypatch):
    monkeypatch.setattr(replay_routes.replay_manager, "directory", tmp_path)
    replay_routes.replay_manager.reset()

    response = client.post("/api/replay/start", json={"speed": 1.0})

    assert response.status_code == 409


def test_replay_start_and_pause_with_loaded_recording(tmp_path, monkeypatch):
    monkeypatch.setattr(replay_routes.replay_manager, "directory", tmp_path)
    (tmp_path / "sample.crtd").write_text(CRTD, encoding="utf-8")

    with TestClient(app) as looping_client:
        loaded = looping_client.post(
            "/api/replay/load", json={"filename": "sample.crtd"}
        )
        assert loaded.status_code == 200

        started = looping_client.post("/api/replay/start", json={"speed": 100})
        assert started.status_code == 200
        assert started.json()["is_playing"] is True

        paused = looping_client.post("/api/replay/pause")
        assert paused.status_code == 200
        assert paused.json()["is_playing"] is False

        looping_client.post("/api/replay/stop")


def test_replay_seek_rejects_invalid_index(tmp_path, monkeypatch):
    monkeypatch.setattr(replay_routes.replay_manager, "directory", tmp_path)
    (tmp_path / "sample.crtd").write_text(CRTD, encoding="utf-8")
    client.post("/api/replay/load", json={"filename": "sample.crtd"})

    response = client.post("/api/replay/seek", json={"index": 99})
    assert response.status_code == 422

    step_response = client.post("/api/replay/step", json={"index": 99})
    assert step_response.status_code == 422

    client.post("/api/replay/stop")


def test_replay_recordings_list_uses_recording_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)
    (tmp_path / "old.crtd").write_text(CRTD, encoding="utf-8")

    response = client.get("/api/replay/recordings")

    assert response.status_code == 200
    assert [item["filename"] for item in response.json()] == ["old.crtd"]


def test_recordings_are_created_under_the_configured_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_routes.recording_manager, "directory", tmp_path)
    recording_routes.recording_manager.stop()

    client.post("/api/recording/start", json={"format": "can"})
    recording_routes.recording_manager.stop()

    assert list(Path(tmp_path).glob("*.crtd"))
