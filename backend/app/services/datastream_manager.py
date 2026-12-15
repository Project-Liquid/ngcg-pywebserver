"""Track auto-detected CSV/CRTD datastreams and their configured names.

Each field of an incoming CSV or CRTD line is represented by one
:class:`Datastream`. The number of streams per mode grows to the widest line
seen, and custom names are persisted in ``data/datastreams.json``. When no
name is saved, a stream uses its default name such as ``time`` or
``datapoint 1``.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from app.paths import DATA_DIR
from app.services.broadcast_manager import manager as broadcast_manager
from app.services.datastream import (
    DEFAULT_MODE,
    MAX_STREAMS,
    MODES,
    Datastream,
    extract_fields,
    make_default_stream,
    normalize_mode,
    normalize_name,
)

logger = logging.getLogger(__name__)

DATASTREAMS_FILENAME = "datastreams.json"


class DatastreamError(RuntimeError):
    """Raised when datastream configuration cannot be saved."""


def make_datastreams_status_message(status: dict) -> dict:
    """Build the stable ``datastreams_status`` message for browsers."""
    return {"type": "datastreams_status", **status}


class DatastreamManager:
    """Own the detected datastreams for the running server."""

    def __init__(
        self,
        path: Path | None = None,
        on_change: Callable[[dict], None] | None = None,
    ):
        self.path = (
            Path(path) if path is not None else DATA_DIR / DATASTREAMS_FILENAME
        )
        self.on_change = on_change
        self._lock = threading.RLock()
        self._streams: dict[str, list[Datastream]] = {mode: [] for mode in MODES}
        self._active_mode = DEFAULT_MODE
        self._load()

    def handle_line(
        self,
        line: str,
        timestamp: datetime | None = None,
        *,
        mode: str | None = None,
    ) -> dict | None:
        """Update datastreams from one raw CSV/CRTD line.

        Returns the current status dictionary when the line was recognized,
        or ``None`` when it did not look like CSV or CRTD data. An explicit
        ``mode`` forces a mode; otherwise the line shape selects it.
        """
        extracted = extract_fields(line, mode)
        if extracted is None:
            return None

        resolved_mode, fields = extracted
        line_timestamp = timestamp if timestamp is not None else datetime.now(UTC)
        changed = False
        with self._lock:
            if self._active_mode != resolved_mode:
                self._active_mode = resolved_mode
                changed = True

            streams = self._streams[resolved_mode]
            if len(fields) > len(streams):
                if len(fields) > MAX_STREAMS:
                    logger.warning(
                        "Ignoring datastream fields beyond %s in %s mode",
                        MAX_STREAMS,
                        resolved_mode,
                    )
                new_count = min(len(fields), MAX_STREAMS)
                streams.extend(
                    make_default_stream(resolved_mode, index)
                    for index in range(len(streams), new_count)
                )
                changed = True

            for index, stream in enumerate(streams):
                value = fields[index] if index < len(fields) else None
                stream.update(value, line_timestamp)

            state = self._status_locked(resolved_mode)

        if changed:
            self._notify(state)
        return state

    def status(self, mode: str | None = None) -> dict:
        """Return the current stream list for one mode (default: active)."""
        with self._lock:
            resolved_mode = (
                normalize_mode(mode) if mode is not None else self._active_mode
            )
            return self._status_locked(resolved_mode)

    def set_names(self, mode: str, names: dict[str, str]) -> dict:
        """Save custom names for a mode. Blank values restore defaults."""
        resolved_mode = normalize_mode(mode)
        if not isinstance(names, dict):
            raise TypeError("names must be an object of key to name")

        cleaned: dict[str, str] = {}
        for key, value in names.items():
            if not isinstance(key, str):
                raise TypeError("names keys must be strings")
            cleaned[key] = normalize_name(value)

        with self._lock:
            known = {stream.key: stream for stream in self._streams[resolved_mode]}
            previous = {
                key: known[key].custom_name for key in cleaned if key in known
            }
            for key, value in cleaned.items():
                stream = known.get(key)
                if stream is not None:
                    stream.set_name(value)
            try:
                self._save_locked()
            except OSError as error:
                # Keep memory consistent with the file when the write fails.
                for key, custom_name in previous.items():
                    known[key].custom_name = custom_name
                raise DatastreamError(
                    f"Could not save datastream names: {error}"
                ) from error
            state = self._status_locked(resolved_mode)

        self._notify(state)
        return state

    def _status_locked(self, mode: str) -> dict:
        streams = self._streams[mode]
        return {
            "active_mode": self._active_mode,
            "mode": mode,
            "count": len(streams),
            "streams": [stream.snapshot() for stream in streams],
        }

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            logger.warning(
                "Could not read datastream config %s: %s", self.path, error
            )
            return
        if not isinstance(payload, dict):
            logger.warning("Ignoring datastream config %s: not an object", self.path)
            return

        active_mode = payload.get("active_mode")
        if active_mode in MODES:
            self._active_mode = active_mode

        modes = payload.get("modes")
        if not isinstance(modes, dict):
            return
        for mode in MODES:
            entry = modes.get(mode)
            if not isinstance(entry, dict):
                continue
            count = entry.get("count")
            if (
                isinstance(count, int)
                and not isinstance(count, bool)
                and 0 <= count <= MAX_STREAMS
            ):
                self._streams[mode] = [
                    make_default_stream(mode, index) for index in range(count)
                ]

            names = entry.get("names")
            if not isinstance(names, dict):
                continue
            by_key = {stream.key: stream for stream in self._streams[mode]}
            for key, value in names.items():
                if not isinstance(key, str) or not isinstance(value, str):
                    continue
                stream = by_key.get(key)
                if stream is None:
                    continue
                try:
                    stream.set_name(value)
                except ValueError:
                    logger.warning("Ignoring invalid datastream name for %s", key)

    def _save_locked(self) -> None:
        payload = {
            "version": 1,
            "active_mode": self._active_mode,
            "modes": {
                mode: {
                    "count": len(self._streams[mode]),
                    "names": {
                        stream.key: stream.custom_name
                        for stream in self._streams[mode]
                        if stream.custom_name
                    },
                }
                for mode in MODES
            },
        }
        content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f".{self.path.name}.tmp")
        try:
            temporary.write_text(content, encoding="utf-8")
            temporary.replace(self.path)
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        logger.info("Saved datastream config %s", self.path)

    def _notify(self, status: dict) -> None:
        callback = self.on_change
        if callback is None:
            return
        try:
            callback(status)
        except Exception:
            logger.exception("Unhandled error while publishing datastream status")


def _broadcast_datastreams_status(status: dict) -> None:
    broadcast_manager.broadcast(make_datastreams_status_message(status))


datastream_manager = DatastreamManager(on_change=_broadcast_datastreams_status)
