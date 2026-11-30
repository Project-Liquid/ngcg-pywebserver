"""Tests for backend/app/api/websocket.py."""

from app.main import app
from app.services.broadcast_manager import manager
from fastapi.testclient import TestClient

client = TestClient(app)


def receive_initial_messages(websocket):
    """Read the four messages sent when a browser connects."""
    return [websocket.receive_json() for _ in range(4)]


def test_websocket_sends_hello_message():
    with client.websocket_connect("/ws") as websocket:
        messages = receive_initial_messages(websocket)

    assert messages[0] == {"type": "hello", "message": "WebSocket connected"}


def test_websocket_sends_initial_serial_status():
    with client.websocket_connect("/ws") as websocket:
        messages = receive_initial_messages(websocket)

    status = messages[1]
    assert status["type"] == "serial_status"
    assert status["connected"] is False


def test_websocket_sends_initial_recording_and_replay_status():
    with client.websocket_connect("/ws") as websocket:
        messages = receive_initial_messages(websocket)

    recording = messages[2]
    replay = messages[3]
    assert recording["type"] == "recording_status"
    assert recording["active"] is False
    assert replay["type"] == "replay_status"
    assert "loaded" in replay
    assert "is_playing" in replay


def test_websocket_answers_ping():
    with client.websocket_connect("/ws") as websocket:
        receive_initial_messages(websocket)
        websocket.send_text("ping")

        message = websocket.receive_json()

    assert message == {"type": "pong"}


def test_websocket_unregisters_on_disconnect():
    with client.websocket_connect("/ws") as websocket:
        receive_initial_messages(websocket)
        assert len(manager.active_connections) == 1

    assert manager.active_connections == set()
