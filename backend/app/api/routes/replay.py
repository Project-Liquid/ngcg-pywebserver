"""Replay API routes."""

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.services.replay_manager import ReplayError, replay_manager

router = APIRouter(prefix="/api/replay", tags=["replay"])


class LoadReplayRequest(BaseModel):
    filename: str = Field(min_length=1)


class StartReplayRequest(BaseModel):
    speed: float = Field(default=1.0, gt=0, le=100)


class SeekReplayRequest(BaseModel):
    index: int = Field(ge=0)


@router.get("/recordings")
def list_replay_recordings() -> list[dict]:
    """List recordings that can be loaded for replay."""
    return replay_manager.list_recordings()


@router.post("/load")
async def load_recording(request: LoadReplayRequest) -> dict:
    """Load a recording by file name from the recordings directory."""
    try:
        return await replay_manager.load(request.filename)
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recording not found: {request.filename}",
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except ReplayError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post("/start")
async def start_replay(request: StartReplayRequest) -> dict:
    """Start or resume replay."""
    try:
        return await replay_manager.start(request.speed)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except ReplayError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


@router.post("/pause")
async def pause_replay() -> dict:
    """Pause replay at the current position."""
    return await replay_manager.pause()


@router.post("/stop")
async def stop_replay() -> dict:
    """Stop replay and return to the start of the recording."""
    return await replay_manager.stop()


@router.get("/status")
def replay_status() -> dict:
    """Report the current replay state."""
    return replay_manager.status()


@router.post("/seek")
async def seek_replay(request: SeekReplayRequest) -> dict:
    """Move the replay position to a message index."""
    try:
        return await replay_manager.seek(request.index)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error


@router.post("/step")
async def step_replay(request: SeekReplayRequest) -> dict:
    """Pause at a message index and emit that message."""
    try:
        return await replay_manager.step(request.index)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except ReplayError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
