"""Routes and examples for Python-rendered pages.

A Python page is an ordinary FastAPI route that returns an HTML template. It
can call the shared managers directly, so it does not need to make HTTP
requests to this same server. The example below shows both a status lookup and
a recent raw-serial-data lookup.
"""

import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates

from app.api.routes.serial import serial_manager
from app.paths import DATA_DIR
from app.services.data_manager import data_manager
from app.services.recording_manager import recording_manager

router = APIRouter(tags=["pages"])

# Templates live next to the Python package, not in the project root. Keeping
# the path relative to this file means the server works from any directory.
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=TEMPLATES_DIR)

# The file browser is read-only and rooted at the runtime data directory. This
# keeps recordings and configurations downloadable without exposing the source
# tree or arbitrary server files.
FILES_ROOT = DATA_DIR

# Maximum number of seconds a user Python script may run from /files.
PYTHON_EXECUTE_TIMEOUT = 30.0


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


def _resolve_files_path(relative: str) -> Path:
    """Resolve a query-string path inside :data:`FILES_ROOT`.

    Absolute paths, ``..`` components, backslashes, and symlinks that escape
    the root are rejected with ``404`` so the page cannot read arbitrary files.
    """
    root = FILES_ROOT.resolve()
    relative = relative or ""
    if not relative or relative == ".":
        return root
    if "\x00" in relative or "\\" in relative:
        raise HTTPException(status_code=404, detail="File not found")

    candidate = Path(relative)
    if candidate.is_absolute():
        raise HTTPException(status_code=404, detail="File not found")

    resolved = (root / candidate).resolve()
    if resolved != root and root not in resolved.parents:
        raise HTTPException(status_code=404, detail="File not found")
    if not resolved.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return resolved


def _format_size(size: int) -> str:
    """Format a byte count using short binary units."""
    if size < 1024:
        return f"{size} B"
    value = float(size)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
    return f"{value:.1f} TB"


def _file_entry(entry: Path, root: Path) -> dict | None:
    """Build one row for the file browser, or skip an unsafe entry."""
    try:
        resolved = entry.resolve(strict=True)
        stat = resolved.stat()
    except OSError:
        return None

    if resolved != root and root not in resolved.parents:
        return None

    is_dir = resolved.is_dir()
    relative = resolved.relative_to(root).as_posix()
    suffix = "" if is_dir else resolved.suffix.lower()
    return {
        "name": entry.name,
        "is_dir": is_dir,
        "suffix": suffix,
        "size_label": "" if is_dir else _format_size(stat.st_size),
        "modified": datetime.fromtimestamp(stat.st_mtime, tz=UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "url": "/files?path=" + quote(relative),
        "download_url": None
        if is_dir
        else "/files/download?path=" + quote(relative),
        "execute_url": "/files/execute?path=" + quote(relative)
        if suffix == ".py"
        else None,
    }


def _files_context(root: Path, directory: Path) -> dict:
    """Build the template context for a directory listing."""
    try:
        children = list(directory.iterdir())
    except OSError as error:
        raise HTTPException(
            status_code=403,
            detail=f"Could not read this folder: {error}",
        ) from error

    entries = [
        entry for entry in (_file_entry(child, root) for child in children) if entry
    ]
    entries.sort(key=lambda item: (not item["is_dir"], item["name"].lower()))

    parts = [] if directory == root else list(directory.relative_to(root).parts)
    breadcrumbs = [{"name": "data", "url": "/files"}]
    current: list[str] = []
    for part in parts:
        current.append(part)
        breadcrumbs.append(
            {"name": part, "url": "/files?path=" + quote("/".join(current))}
        )

    parent_url = None
    if parts:
        parent = "/".join(parts[:-1])
        parent_url = "/files" if not parent else "/files?path=" + quote(parent)

    return {
        "entries": entries,
        "breadcrumbs": breadcrumbs,
        "parent_url": parent_url,
        "directory": str(directory),
        "relative_path": "/".join(parts),
    }


@router.get("/files", response_class=HTMLResponse)
def files_page(request: Request, path: str = "") -> HTMLResponse:
    """Browse and download files under the server's data directory."""
    root = FILES_ROOT.resolve()
    directory = _resolve_files_path(path)
    if not directory.is_dir():
        raise HTTPException(status_code=404, detail="Folder not found")

    return templates.TemplateResponse(
        request=request,
        name="files.html",
        context=_files_context(root, directory),
    )


def _output_text(value: str | bytes | None) -> str:
    """Normalize captured subprocess output to text."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


@router.post("/files/execute", response_class=HTMLResponse)
def execute_python_file(request: Request, path: str = "") -> HTMLResponse:
    """Run a Python file under the data directory and show its output."""
    root = FILES_ROOT.resolve()
    resolved = _resolve_files_path(path)
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    if resolved.suffix.lower() != ".py":
        raise HTTPException(status_code=400, detail="Only .py files can be executed")

    stdout = ""
    stderr = ""
    returncode: int | None = None
    timed_out = False

    try:
        completed = subprocess.run(
            [sys.executable, str(resolved)],
            cwd=str(resolved.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=PYTHON_EXECUTE_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        timed_out = True
        stdout = _output_text(error.stdout)
        stderr = _output_text(error.stderr)
        timeout_message = f"Timed out after {PYTHON_EXECUTE_TIMEOUT:g} seconds."
        stderr = f"{stderr.rstrip()}\n{timeout_message}".lstrip()
    except OSError as error:
        returncode = -1
        stderr = f"Could not start Python: {error}"
    else:
        returncode = completed.returncode
        stdout = _output_text(completed.stdout)
        stderr = _output_text(completed.stderr)

    execution = {
        "name": resolved.name,
        "relative_path": resolved.relative_to(root).as_posix(),
        "returncode": returncode,
        "timed_out": timed_out,
        "stdout": stdout,
        "stderr": stderr,
    }
    context = _files_context(root, resolved.parent)
    context["execution"] = execution
    return templates.TemplateResponse(
        request=request,
        name="files.html",
        context=context,
    )


@router.get("/files/download")
def download_file(path: str = "") -> FileResponse:
    """Download one file from the read-only file browser."""
    resolved = _resolve_files_path(path)
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(resolved, filename=resolved.name)
