"""Routes and examples for Python-rendered pages.

A Python page is an ordinary FastAPI route that returns an HTML template. It
can call the shared managers directly, so it does not need to make HTTP
requests to this same server. The example below shows both a status lookup and
a recent raw-serial-data lookup.
"""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.api.routes.serial import serial_manager
from app.services.data_manager import data_manager
from app.services.recording_manager import recording_manager

router = APIRouter(tags=["pages"])

# Templates live next to the Python package, not in the project root. Keeping
# the path relative to this file means the server works from any directory.
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=TEMPLATES_DIR)


def get_raw_serial_data(limit: int = 25) -> list[dict[str, str]]:
    """Return recent raw serial messages for a page.

    This is a normal Python function. Call it from a route and pass the result
    to a template. The data comes from the same in-memory buffer that feeds
    the live WebSocket, so live and replayed lines both appear here.
    """
    return data_manager.recent_lines(limit)


@router.get("/example", response_class=HTMLResponse)
def example_page(request: Request) -> HTMLResponse:
    """Render the example page with lorem ipsum and real backend data."""
    return templates.TemplateResponse(
        request=request,
        name="example.html",
        context={
            "recording": recording_manager.status(),
            "serial": serial_manager.status(),
            "recent_lines": get_raw_serial_data(25),
        },
    )
