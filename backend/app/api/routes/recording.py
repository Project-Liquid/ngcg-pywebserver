"""Recording API routes."""

from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.services.recording_manager import RecordingError, recording_manager

router = APIRouter(prefix="/api/recording", tags=["recording"])


class StartRecordingRequest(BaseModel):
    format: Literal["can", "csv"] = "can"


@router.post("/start")
def begin_recording(request: StartRecordingRequest | None = None) -> dict:
    """Start recording incoming serial lines as CAN/CRTD or CSV."""
    requested_format = request.format if request is not None else "can"
    try:
        return recording_manager.start(requested_format)
    except RecordingError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(error),
        ) from error


@router.post("/stop")
def end_recording() -> dict:
    """Stop the active recording."""
    return recording_manager.stop()


@router.get("/status")
def recording_status() -> dict:
    """Report whether a recording is active."""
    return recording_manager.status()


@router.get("/list")
def recording_list() -> list[dict]:
    """List recordings available on the server."""
    return recording_manager.list_recordings()
