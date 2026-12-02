"""Write incoming serial lines to compatible GCGUI recording files.

Recordings use the same names, headers, and line contents as the original
Electron application so old files and the replay code keep working:

* CAN/CRTD recordings are ``.crtd`` files with a ``CXXRTL`` header line.
* CSV recordings are ``.csv`` files with a ``#`` comment header line.
* Every received line is written exactly once, followed by ``\\n``.

The manager is thread-safe because the serial reader thread calls
``record_line`` while HTTP routes may start or stop the recording.
"""

import logging
import threading
from datetime import UTC, datetime
from pathlib import Path

from app.paths import RECORDINGS_DIR, safe_child
from app.services.broadcast_manager import manager as broadcast_manager

logger = logging.getLogger(__name__)

FORMATS = {"can": "crtd", "csv": "csv"}


class RecordingError(RuntimeError):
    """Raised when a recording cannot be started."""


def _iso_now() -> str:
    return (
        datetime.now(UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _filename_now(extension: str) -> str:
    """Match the Electron ``live-<ISO with : and . replaced>.ext`` name."""
    stamp = _iso_now().replace(":", "-").replace(".", "-")
    return f"live-{stamp}.{extension}"


def _recording_stem(name: str) -> str:
    """Turn a user-supplied name into a safe file stem.

    A known recording extension is removed because the manager always appends
    the extension that matches the active format. Paths are rejected rather
    than silently rewritten, so a typo cannot save a file somewhere else.
    """
    stem = name.strip()
    if not stem:
        raise RecordingError("A recording name is required")
    if "\x00" in stem or "\\" in stem:
        raise RecordingError("Recording name must not contain a path")

    candidate = Path(stem)
    if candidate.is_absolute() or candidate.name != stem:
        raise RecordingError("Recording name must not contain a path")

    if candidate.suffix.lower() in {".crtd", ".csv"}:
        stem = candidate.stem.strip()
    if not stem or stem in {".", ".."}:
        raise RecordingError("A recording name is required")
    return stem


def make_recording_status_message(status: dict) -> dict:
    """Build the stable ``recording_status`` message for browsers."""
    return {"type": "recording_status", **status}


class RecordingManager:
    """Own the active recording file for the process."""

    def __init__(self, directory: Path | None = None, on_status=None):
        self.directory = Path(directory) if directory is not None else RECORDINGS_DIR
        self.on_status = on_status
        self._lock = threading.RLock()
        self._file = None
        self._path: Path | None = None
        self._format: str | None = None
        self._started_at: str | None = None
        self._line_count = 0
        self._last_error: str | None = None

    def start(self, format: str = "can") -> dict:
        """Start a recording, switching formats if one is already active."""
        normalized = format.lower().strip()
        if normalized not in FORMATS:
            raise RecordingError(f"Unsupported recording format: {format}")

        with self._lock:
            if self.is_recording():
                if self._format == normalized:
                    return self.status()
                self.stop()

            self.directory.mkdir(parents=True, exist_ok=True)
            extension = FORMATS[normalized]
            path = self.directory / _filename_now(extension)
            started_at = _iso_now()
            header = (
                f"# gcgui csv live capture {started_at}\n"
                if normalized == "csv"
                else f"CXXRTL gcgui live capture {started_at}\n"
            )

            try:
                file = path.open("w", encoding="utf-8", newline="\n")
                file.write(header)
                file.flush()
            except OSError as error:
                self._last_error = str(error)
                logger.error("Could not start recording %s: %s", path, error)
                raise RecordingError(f"Could not start recording: {error}") from error

            self._file = file
            self._path = path
            self._format = normalized
            self._started_at = started_at
            self._line_count = 0
            self._last_error = None
            logger.info("Recording to %s", path)
            status = self.status()
            self._notify(status)
            return status

    def stop(self, name: str | None = None) -> dict:
        """Stop the active recording and close its file.

        When ``name`` is supplied, the closed file is renamed to that name and
        keeps the recording format's extension. An empty or invalid name keeps
        the original timestamp name; an existing name gets a numeric suffix.
        The returned dictionary includes the final name in ``saved_as``.
        """
        with self._lock:
            was_recording = self._file is not None
            path = self._path
            self._close_locked()

            saved_as = path.name if path is not None else None
            if was_recording and path is not None and name is not None and name.strip():
                try:
                    target = self._named_path(path, name)
                    if target != path:
                        path.rename(target)
                        logger.info("Renamed recording %s to %s", path.name, target.name)
                    saved_as = target.name
                except (RecordingError, OSError) as error:
                    self._last_error = str(error)
                    logger.error("Could not name recording %s: %s", path, error)

            if was_recording and path is not None:
                logger.info("Stopped recording %s", path)
            status = self.status()
            status["saved_as"] = saved_as
            if was_recording:
                self._notify(status)
            return status

    def _named_path(self, path: Path, name: str) -> Path:
        """Return a collision-free path with the recording's own extension."""
        stem = _recording_stem(name)
        target = path.with_name(f"{stem}{path.suffix}")
        counter = 2
        while target != path and target.exists():
            target = path.with_name(f"{stem}-{counter}{path.suffix}")
            counter += 1
        return target

    def is_recording(self) -> bool:
        with self._lock:
            return self._file is not None and not self._file.closed

    def record_line(self, line: str) -> bool:
        """Append one line to the active recording.

        Returns ``True`` when the line was written. A write failure stops the
        recording and is reported through the status callback instead of
        crashing the serial reader.
        """
        with self._lock:
            if self._file is None:
                return False

            frame = line.rstrip("\r\n")
            if not frame:
                return False

            try:
                self._file.write(f"{frame}\n")
                self._file.flush()
            except OSError as error:
                self._last_error = str(error)
                logger.error("Could not write to recording: %s", error)
                self._close_locked()
                self._notify(self.status())
                return False

            self._line_count += 1
            return True

    def status(self) -> dict:
        """Return the current recording state as a plain dictionary."""
        with self._lock:
            return {
                "active": self._file is not None and not self._file.closed,
                "filename": self._path.name if self._path is not None else None,
                "format": self._format,
                "started_at": self._started_at,
                "line_count": self._line_count,
                "error": self._last_error,
            }

    def list_recordings(self) -> list[dict]:
        """List recordings in the data directory, newest first."""
        if not self.directory.exists():
            return []

        recordings = []
        for path in self.directory.iterdir():
            if not path.is_file() or path.suffix.lower() not in {".crtd", ".csv"}:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            recordings.append(
                {
                    "filename": path.name,
                    "format": "csv" if path.suffix.lower() == ".csv" else "can",
                    "size": stat.st_size,
                    "modified": datetime.fromtimestamp(
                        stat.st_mtime, tz=UTC
                    ).isoformat().replace("+00:00", "Z"),
                }
            )

        recordings.sort(key=lambda item: item["modified"], reverse=True)
        return recordings

    def resolve(self, filename: str) -> Path:
        """Return a safe path to a recording in this manager's directory."""
        path = safe_child(self.directory, filename, {".crtd", ".csv"})
        if not path.is_file():
            raise FileNotFoundError(filename)
        return path

    def delete(self, filename: str) -> bool:
        """Delete a finished recording.

        The active recording is protected because deleting an open file is
        surprising and leaves the manager writing to an unlinked path. Returns
        ``False`` when the file was already gone.
        """
        with self._lock:
            try:
                path = self.resolve(filename)
            except FileNotFoundError:
                return False

            if self._path is not None and path == self._path:
                raise RecordingError("Cannot delete the active recording")

            try:
                path.unlink()
            except FileNotFoundError:
                return False
            except OSError as error:
                raise RecordingError(f"Could not delete {filename}: {error}") from error

            logger.info("Deleted recording %s", path.name)
            return True

    def _close_locked(self) -> None:
        file = self._file
        self._file = None
        self._path = None
        self._format = None
        self._started_at = None
        self._line_count = 0
        if file is not None:
            try:
                file.close()
            except OSError as error:
                self._last_error = str(error)
                logger.error("Could not close recording: %s", error)

    def _notify(self, status: dict) -> None:
        callback = self.on_status
        if callback is None:
            return
        try:
            callback(status)
        except Exception:
            logger.exception("Unhandled error while publishing recording status")


def _broadcast_recording_status(status: dict) -> None:
    broadcast_manager.broadcast(make_recording_status_message(status))


recording_manager = RecordingManager(on_status=_broadcast_recording_status)
