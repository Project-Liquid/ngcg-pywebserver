"""Recording API routes."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.services.recording_manager import RecordingError, recording_manager

router = APIRouter(prefix="/api/recording", tags=["recording"])


class StartRecordingRequest(BaseModel):
    format: Literal["can", "csv"] = "can"


class StopRecordingRequest(BaseModel):
    name: str | None = None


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
def end_recording(request: StopRecordingRequest | None = None) -> dict:
    """Stop the active recording, optionally naming the saved file."""
    name = request.name if request is not None else None
    return recording_manager.stop(name)


@router.get("/status")
def recording_status() -> dict:
    """Report whether a recording is active."""
    return recording_manager.status()


@router.get("/list")
def recording_list() -> list[dict]:
    """List recordings available on the server."""
    return recording_manager.list_recordings()


@router.get("/download/{filename}")
def download_recording(filename: str) -> FileResponse:
    """Download one finished recording as a file."""
    try:
        path = recording_manager.resolve(filename)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recording not found: {filename}",
        ) from error

    media_type = "text/csv" if path.suffix.lower() == ".csv" else "text/plain"
    return FileResponse(path, media_type=media_type, filename=path.name)


@router.delete("/{filename}", status_code=status.HTTP_204_NO_CONTENT)
def delete_recording(filename: str) -> Response:
    """Delete one finished recording."""
    try:
        deleted = recording_manager.delete(filename)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recording not found: {filename}",
        ) from error
    except RecordingError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recording not found: {filename}",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
