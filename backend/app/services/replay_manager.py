"""Replay saved recordings to every connected browser.

Replay follows the original Electron behavior: each message is emitted as
normal serial data, the delay between messages follows the timestamps in the
file and the selected speed, and long gaps are capped at 100 ms so a recording
with sparse timestamps does not stall.
"""

import asyncio
import logging
from pathlib import Path

from app.parsers import ParsedRecording, ReplayLine, parse_recording
from app.paths import RECORDINGS_DIR, safe_child
from app.services.broadcast_manager import manager as broadcast_manager
from app.services.data_manager import data_manager
from app.services.recording_manager import recording_manager

logger = logging.getLogger(__name__)

MAX_STEP_DELAY_S = 0.1
MIN_SPEED = 0.05
MAX_SPEED = 100.0


class ReplayError(RuntimeError):
    """Raised when a recording cannot be loaded or replayed."""


def make_replay_status_message(status: dict) -> dict:
    """Build the stable ``replay_status`` message for browsers."""
    return {"type": "replay_status", **status}


class ReplayManager:
    """Load one recording and stream its lines back out at the right pace."""

    def __init__(
        self,
        directory: Path | None = None,
        line_sink=None,
        on_status=None,
    ):
        self.directory = Path(directory) if directory is not None else RECORDINGS_DIR
        self.line_sink = line_sink or data_manager.handle_line
        self.on_status = on_status

        self._messages: list[ReplayLine] = []
        self._header: str | None = None
        self._filename: str | None = None
        self._format: str | None = None
        self._index = 0
        self._speed = 1.0
        self._playing = False
        self._completed = False
        self._last_error: str | None = None
        self._task: asyncio.Task | None = None

    async def load(self, filename: str) -> dict:
        """Load a recording from the data directory and reset replay state."""
        path = self.resolve(filename)
        try:
            content = await asyncio.to_thread(
                path.read_text, encoding="utf-8", errors="replace"
            )
        except OSError as error:
            self._last_error = str(error)
            raise ReplayError(f"Could not read {filename}: {error}") from error

        parsed: ParsedRecording = parse_recording(content, path.name)
        if not parsed.messages:
            raise ReplayError(f"{filename} contains no replayable lines")

        await self._cancel_task()
        self._messages = parsed.messages
        self._header = parsed.header
        self._filename = path.name
        self._format = "csv" if path.suffix.lower() == ".csv" else "can"
        self._index = 0
        self._playing = False
        self._completed = False
        self._last_error = None

        logger.info("Loaded %s messages from %s", len(self._messages), path.name)
        status = self.status()
        self._notify(status)
        return status

    async def start(self, speed: float = 1.0) -> dict:
        """Start or resume replay at the selected speed."""
        if not self._messages:
            raise ReplayError("No recording is loaded")
        if not MIN_SPEED <= speed <= MAX_SPEED:
            raise ValueError(f"Speed must be between {MIN_SPEED} and {MAX_SPEED}")

        if self._task is not None and not self._task.done():
            return self.status()

        if self._index >= len(self._messages):
            self._index = 0

        self._speed = float(speed)
        self._playing = True
        self._completed = False
        self._last_error = None
        self._task = asyncio.create_task(self._run(), name="gcgui-replay")
        logger.info("Starting replay of %s at %sx", self._filename, self._speed)

        status = self.status()
        self._notify(status)
        return status

    async def pause(self) -> dict:
        """Pause replay without losing the current position."""
        await self._cancel_task()
        self._playing = False
        status = self.status()
        self._notify(status)
        return status

    async def stop(self) -> dict:
        """Stop replay and reset to the beginning of the recording."""
        await self._cancel_task()
        self._playing = False
        self._index = 0
        self._completed = False
        status = self.status()
        self._notify(status)
        return status

    async def seek(self, index: int) -> dict:
        """Move the replay position to a message index."""
        if index < 0 or index >= len(self._messages):
            raise ValueError("Replay position is outside the recording")
        self._index = index
        self._completed = False
        status = self.status()
        self._notify(status)
        return status

    async def step(self, index: int) -> dict:
        """Pause at an index and emit that message so widgets update."""
        if not self._messages:
            raise ReplayError("No recording is loaded")
        if index < 0 or index >= len(self._messages):
            raise ValueError("Replay position is outside the recording")

        await self._cancel_task()
        self._playing = False
        self._completed = False
        self._index = index
        self.line_sink(self._messages[index].line, record=False)

        status = self.status()
        self._notify(status)
        return status

    async def shutdown(self) -> None:
        """Stop the replay loop during server shutdown without broadcasting."""
        await self._cancel_task()
        self._playing = False
        self.reset()

    def reset(self) -> None:
        """Forget the loaded recording. Do not call while replay is running."""
        if self._task is not None and not self._task.done():
            raise ReplayError("Cannot reset while replay is running")

        self._messages = []
        self._header = None
        self._filename = None
        self._format = None
        self._index = 0
        self._speed = 1.0
        self._playing = False
        self._completed = False
        self._last_error = None

    def status(self) -> dict:
        """Return the current replay state as a plain dictionary."""
        total = len(self._messages)
        duration = self._messages[-1].timestamp if total else 0.0
        current_time = (
            self._messages[min(self._index, total - 1)].timestamp if total else 0.0
        )
        return {
            "loaded": bool(total),
            "filename": self._filename,
            "format": self._format,
            "is_playing": self._playing,
            "current_index": self._index,
            "total_messages": total,
            "playback_speed": self._speed,
            "completed": self._completed,
            "duration": duration,
            "current_time": current_time,
            "error": self._last_error,
        }

    def list_recordings(self) -> list[dict]:
        """Return recordings available for replay."""
        return recording_manager.list_recordings()

    def resolve(self, filename: str) -> Path:
        """Resolve a recording name without allowing path traversal."""
        path = safe_child(self.directory, filename, {".crtd", ".csv"})
        if not path.is_file():
            raise FileNotFoundError(filename)
        return path

    async def _run(self) -> None:
        try:
            while self._playing and self._index < len(self._messages):
                message = self._messages[self._index]
                self.line_sink(message.line, record=False)
                self._index += 1

                if self._index % 100 == 0:
                    self._notify(self.status())

                if self._index >= len(self._messages):
                    break

                next_message = self._messages[self._index]
                delay = max(
                    0.0,
                    (next_message.timestamp - message.timestamp) / self._speed,
                )
                await asyncio.sleep(min(delay, MAX_STEP_DELAY_S))

            if self._playing and self._index >= len(self._messages):
                self._playing = False
                self._completed = True
                logger.info("Replay completed: %s", self._filename)
                self._notify(self.status())
        finally:
            if self._task is asyncio.current_task():
                self._task = None

    async def _cancel_task(self) -> None:
        task = self._task
        self._task = None
        if task is None or task.done():
            return

        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    def _notify(self, status: dict) -> None:
        callback = self.on_status
        if callback is None:
            return
        try:
            callback(status)
        except Exception:
            logger.exception("Unhandled error while publishing replay status")


def _broadcast_replay_status(status: dict) -> None:
    broadcast_manager.broadcast(make_replay_status_message(status))


replay_manager = ReplayManager(on_status=_broadcast_replay_status)
