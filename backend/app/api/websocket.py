"""WebSocket endpoint for live browser updates."""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.routes.serial import serial_status_message
from app.services.broadcast_manager import manager
from app.services.datastream_manager import (
    datastream_manager,
    make_datastreams_status_message,
)
from app.services.recording_manager import (
    make_recording_status_message,
    recording_manager,
)
from app.services.replay_manager import make_replay_status_message, replay_manager

router = APIRouter()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Keep one browser connected and registered for serial broadcasts."""
    await websocket.accept()
    manager.register(websocket)
    await manager.send_personal(
        {"type": "hello", "message": "WebSocket connected"}, websocket
    )
    await manager.send_personal(
        make_datastreams_status_message(datastream_manager.status()), websocket
    )
    await manager.send_personal(serial_status_message(), websocket)
    await manager.send_personal(
        make_recording_status_message(recording_manager.status()), websocket
    )
    await manager.send_personal(
        make_replay_status_message(replay_manager.status()), websocket
    )
    try:
        while True:
            message = await websocket.receive_text()
            if message.strip() == "ping":
                await manager.send_personal({"type": "pong"}, websocket)
    except WebSocketDisconnect:
        pass
    finally:
        manager.unregister(websocket)
