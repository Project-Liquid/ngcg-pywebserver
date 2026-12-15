"""Datastream naming API routes."""

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.services.datastream_manager import DatastreamError, datastream_manager

router = APIRouter(prefix="/api/datastreams", tags=["datastreams"])


class SaveDatastreamsRequest(BaseModel):
    mode: str = Field(min_length=1, max_length=16)
    names: dict[str, str] = Field(default_factory=dict)


@router.get("")
def get_datastreams(
    mode: str | None = Query(default=None),
) -> dict:
    """Return detected datastreams and their configured names."""
    try:
        return datastream_manager.status(mode)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error


@router.put("")
def save_datastreams(request: SaveDatastreamsRequest) -> dict:
    """Save custom names for the detected fields of one mode."""
    try:
        return datastream_manager.set_names(request.mode, request.names)
    except (TypeError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except DatastreamError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(error),
        ) from error
