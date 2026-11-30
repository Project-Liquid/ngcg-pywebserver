"""Filesystem locations used by the server.

Everything the application writes at runtime lives under one data directory.
Set ``GCGUI_DATA_DIR`` to move it, for example when running on a machine where
the project checkout is read-only.
"""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("GCGUI_DATA_DIR", PROJECT_ROOT / "data")).resolve()
RECORDINGS_DIR = DATA_DIR / "recordings"
CONFIGURATIONS_DIR = DATA_DIR / "configurations"


def ensure_data_dirs() -> None:
    """Create the data directories if they do not exist yet."""
    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    CONFIGURATIONS_DIR.mkdir(parents=True, exist_ok=True)


def safe_child(directory: Path, name: str, suffixes: set[str] | None = None) -> Path:
    """Resolve ``name`` inside ``directory`` without allowing path escapes.

    Only a bare file name is accepted. Absolute paths, ``..`` components, and
    separators are rejected before the filesystem is touched. When ``suffixes``
    is supplied, the resolved file must use one of those extensions.
    """
    if not name or name in {".", ".."}:
        raise ValueError("A file name is required")

    candidate = Path(name)
    if candidate.is_absolute() or candidate.name != name:
        raise ValueError("File name must not contain a path")

    directory = directory.resolve()
    path = (directory / name).resolve()
    if path.parent != directory:
        raise ValueError("File name must stay inside the data directory")

    if suffixes is not None and path.suffix.lower() not in suffixes:
        allowed = ", ".join(sorted(suffixes))
        raise ValueError(f"File must use one of these extensions: {allowed}")

    return path
