"""Dashboard configuration API routes."""

from typing import Any

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.services.config_manager import ConfigError, config_store

router = APIRouter(prefix="/api/config", tags=["config"])


class SaveConfigRequest(BaseModel):
    name: str = Field(min_length=1, max_length=70)
    config: dict[str, Any]


@router.get("")
def list_configs() -> list[dict]:
    """List saved dashboard configurations."""
    return config_store.list_configs()


@router.get("/{name}")
def load_config(name: str) -> dict:
    """Load one dashboard configuration."""
    try:
        return config_store.load(name)
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Configuration not found: {name}",
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except ConfigError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post("")
def save_config(request: SaveConfigRequest) -> dict:
    """Save a dashboard configuration by name."""
    try:
        return config_store.save(request.name, request.config)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except ConfigError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT)
def delete_config(name: str) -> Response:
    """Delete a dashboard configuration."""
    try:
        deleted = config_store.delete(name)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except ConfigError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(error),
        ) from error

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Configuration not found: {name}",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
