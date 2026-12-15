"""FastAPI application entry point."""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes.config import router as config_router
from app.api.routes.datastreams import router as datastreams_router
from app.api.routes.network import router as network_router
from app.api.routes.recording import router as recording_router
from app.api.routes.replay import router as replay_router
from app.api.routes.serial import router as serial_router
from app.api.routes.serial import serial_manager
from app.api.websocket import router as websocket_router
from app.pages.routes import router as pages_router
from app.paths import PROJECT_ROOT, ensure_data_dirs
from app.services.broadcast_manager import manager as broadcast_manager
from app.services.recording_manager import recording_manager
from app.services.replay_manager import replay_manager

logger = logging.getLogger(__name__)

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Prepare shared services and release hardware on shutdown."""
    ensure_data_dirs()
    broadcast_manager.set_loop(asyncio.get_running_loop())
    logger.info("GCGUI server ready; data directory: %s", PROJECT_ROOT / "data")
    try:
        yield
    finally:
        await replay_manager.shutdown()
        recording_manager.stop()
        serial_manager.disconnect()
        logger.info("GCGUI server stopped")


app = FastAPI(title="GCGUI Web Server", lifespan=lifespan)
app.include_router(serial_router)
app.include_router(network_router)
app.include_router(recording_router)
app.include_router(replay_router)
app.include_router(config_router)
app.include_router(datastreams_router)
app.include_router(pages_router)
app.include_router(websocket_router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


class SPAStaticFiles(StaticFiles):
    """Serve ``index.html`` for client-side routes such as ``/dashboard``."""

    async def get_response(self, path: str, scope):
        if path == "ws" or path.startswith(("api/", "ws/")):
            raise StarletteHTTPException(status_code=404)

        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404:
                raise
            return await super().get_response("index.html", scope)


# Serve the built React app when it exists. During development, Vite serves the
# frontend and proxies /api and /ws to this server instead.
if FRONTEND_DIST.is_dir():
    app.mount(
        "/",
        SPAStaticFiles(directory=Path(FRONTEND_DIST), html=True),
        name="frontend",
    )
