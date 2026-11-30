"""Parse CRTD (CAN Real-Time Data) recordings.

The format is produced by the original GCGUI live capture:

    CXXRTL gcgui live capture 2026-03-29T16:24:25.879Z
    4611.387 R11 36 7D 96 4F 03 B1 97 38 23
    4611.430 R29 00001F2C 02 06 22 00 6A 00 FF FF

Only lines that contain a numeric timestamp, a CAN id, and at least one data
byte are replayed. The original line text is preserved so recorded data is
never rewritten during replay.
"""

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ReplayLine:
    """One timestamped line ready for the replay loop."""

    timestamp: float
    line: str


@dataclass
class ParsedRecording:
    """A parsed recording and its optional provenance header."""

    header: str | None = None
    messages: list[ReplayLine] = field(default_factory=list)

    @property
    def duration(self) -> float:
        """Timestamp of the last message, matching the Electron replay."""
        if not self.messages:
            return 0.0
        return self.messages[-1].timestamp


def _parse_crtd_line(line: str) -> ReplayLine | None:
    parts = line.split()
    if len(parts) < 3:
        return None

    try:
        timestamp = float(parts[0])
    except ValueError:
        return None
    if not math.isfinite(timestamp):
        return None

    can_id = parts[1]
    if can_id[:1] in {"R", "T"}:
        can_id = can_id[1:]
    if not can_id:
        return None

    data_bytes = []
    for token in parts[2:]:
        try:
            data_bytes.append(int(token, 16))
        except ValueError:
            continue
    if not data_bytes:
        return None

    return ReplayLine(timestamp=timestamp, line=line)


def parse_crtd(content: str) -> ParsedRecording:
    """Parse CRTD text into replayable lines."""
    lines = content.splitlines()

    header: str | None = None
    start = 0
    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("CXXRTL"):
            header = line
            start = index + 1
        break

    messages: list[ReplayLine] = []
    for raw_line in lines[start:]:
        line = raw_line.strip()
        if not line or line.startswith("CXX"):
            continue
        message = _parse_crtd_line(line)
        if message is not None:
            messages.append(message)

    return ParsedRecording(header=header, messages=messages)
