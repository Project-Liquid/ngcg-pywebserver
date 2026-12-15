"""Route incoming serial lines to recording and browser clients."""

import threading
from collections import deque
from datetime import UTC, datetime

from app.services.broadcast_manager import manager as broadcast_manager
from app.services.datastream_manager import datastream_manager
from app.services.recording_manager import recording_manager


def make_serial_data_message(
    line: str, timestamp: datetime | None = None
) -> dict[str, str]:
    """Build the stable ``serial_data`` message sent to browser clients."""
    if timestamp is None:
        timestamp = datetime.now(UTC)
    elif timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    else:
        timestamp = timestamp.astimezone(UTC)

    return {
        "type": "serial_data",
        "timestamp": timestamp.isoformat().replace("+00:00", "Z"),
        "data": line,
    }


def make_serial_status_message(
    connected: bool,
    port: str | None = None,
    baud_rate: int | None = None,
    error: str | None = None,
) -> dict:
    """Build the stable ``serial_status`` message sent to browser clients."""
    message: dict = {"type": "serial_status", "connected": bool(connected)}
    if port is not None:
        message["port"] = port
    if baud_rate is not None:
        message["baud_rate"] = baud_rate
    if error:
        message["error"] = error
    return message


class DataManager:
    """Single distribution point for incoming serial lines.

    The optional managers are duck-typed. A recording manager must provide
    ``is_recording() -> bool`` and ``record_line(line)``. A broadcast manager
    must provide ``broadcast(message)``. A datastream manager must provide
    ``handle_line(line, timestamp)``.

    The serial manager should hand every received line to ``handle_line``.
    That method preserves the line, sends it to the recording manager when a
    recording is active, updates the parsed datastreams, and sends the
    formatted message to the broadcast manager for connected browser clients.
    """

    def __init__(
        self,
        recording_manager=None,
        broadcast_manager=None,
        datastream_manager=None,
        history_size: int = 500,
    ):
        self.recording_manager = recording_manager
        self.broadcast_manager = broadcast_manager
        self.datastream_manager = datastream_manager
        # Keep a small in-memory history so a Python page can show recent
        # lines on its first render. It is cleared when the server restarts.
        self._history: deque[dict[str, str]] = deque(maxlen=max(1, history_size))
        self._history_lock = threading.Lock()

    def handle_line(
        self,
        line: str,
        timestamp: datetime | None = None,
        *,
        record: bool = True,
    ) -> dict[str, str]:
        """Process one incoming serial line and return its broadcast message.

        A trailing line ending is removed, matching the original Electron
        reader. The rest of the line is preserved exactly as received.

        Replayed lines call this with ``record=False`` so replaying a file does
        not append the same data to an active recording.
        """
        raw_line = line.rstrip("\r\n")
        if timestamp is None:
            # Resolve the wall-clock time once so the raw message and the
            # datastream updates describe the same instant.
            timestamp = datetime.now(UTC)
        message = make_serial_data_message(raw_line, timestamp)

        with self._history_lock:
            self._history.append(message)

        if (
            record
            and self.recording_manager is not None
            and self.recording_manager.is_recording()
        ):
            self.recording_manager.record_line(raw_line)

        if self.datastream_manager is not None:
            self.datastream_manager.handle_line(raw_line, timestamp)

        if self.broadcast_manager is not None:
            self.broadcast_manager.broadcast(message)

        return message

    def recent_lines(self, limit: int = 100) -> list[dict[str, str]]:
        """Return the most recent serial messages, oldest first.

        Both live and replayed lines are included because both travel through
        ``handle_line``. The returned dictionaries match the WebSocket
        ``serial_data`` message shape.
        """
        if limit <= 0:
            return []

        with self._history_lock:
            items = list(self._history)
        return [dict(item) for item in items[-limit:]]


# The running server uses one data manager so recording and every browser see
# the same serial stream.
data_manager = DataManager(
    recording_manager=recording_manager,
    broadcast_manager=broadcast_manager,
    datastream_manager=datastream_manager,
)
