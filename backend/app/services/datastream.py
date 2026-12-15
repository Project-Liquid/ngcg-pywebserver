"""Datastreams for the fields of raw CSV and CRTD lines.

The browser still receives raw ``serial_data`` messages. This module provides
a small server-side model of the same data: one :class:`Datastream` per field
so names can be configured once and other pages or services can read the
latest value without splitting raw text again.

CSV fields follow the browser parser:

* column 0 -> ``time``
* column N -> ``datapoint N``

CRTD fields follow the raw line layout:

* token 0 -> ``time``
* next token -> ``frame`` when it looks like ``R11``, ``R29``, ``T29``, ...
* next token -> ``can_id``
* remaining tokens -> ``byte 1``, ``byte 2``, ...

Values stay as raw text so leading zeroes and hexadecimal casing are never
rewritten.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime

MODES = ("can", "csv")
DEFAULT_MODE = "can"
MAX_STREAMS = 128
MAX_NAME_LENGTH = 64

_FRAME_RE = re.compile(r"^\d?[RT]\d{2}$")
_HEX_RE = re.compile(r"^[0-9A-Fa-f]+$")
_BYTE_RE = re.compile(r"^[0-9A-Fa-f]{1,2}$")


def _iso_timestamp(timestamp: datetime | None = None) -> str:
    """Return a UTC ISO timestamp, treating a naive value as UTC."""
    if timestamp is None:
        timestamp = datetime.now(UTC)
    elif timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    else:
        timestamp = timestamp.astimezone(UTC)
    return timestamp.isoformat().replace("+00:00", "Z")


def normalize_mode(mode: str) -> str:
    """Return the canonical mode name (``can`` or ``csv``)."""
    value = str(mode).strip().lower()
    if value in {"can", "crtd"}:
        return "can"
    if value == "csv":
        return "csv"
    raise ValueError("Mode must be 'can' (CRTD) or 'csv'")


def normalize_name(name: str) -> str:
    """Validate and trim a user-supplied datastream name."""
    if not isinstance(name, str):
        raise TypeError("Datastream names must be strings")
    value = name.strip()
    if len(value) > MAX_NAME_LENGTH:
        raise ValueError(
            f"Datastream names must be at most {MAX_NAME_LENGTH} characters"
        )
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ValueError("Datastream names must not contain control characters")
    return value


class Datastream:
    """One field in the raw CSV or CRTD stream.

    ``key`` identifies the field position and stays stable when the user
    renames it. ``default_name`` is used until a custom name is saved.
    """

    def __init__(
        self,
        mode: str,
        index: int,
        key: str,
        default_name: str,
    ):
        self.mode = mode
        self.index = index
        self.key = key
        self.default_name = default_name
        self.custom_name = ""
        self.value: str | None = None
        self.updated_at: str | None = None

    @property
    def name(self) -> str:
        """The configured name, or the default when none is provided."""
        return self.custom_name or self.default_name

    def set_name(self, name: str) -> None:
        """Set a custom name. An empty string restores the default."""
        self.custom_name = normalize_name(name)

    def update(self, value: str | None, timestamp: datetime | None = None) -> None:
        """Store the latest raw value for this field."""
        self.value = value
        self.updated_at = _iso_timestamp(timestamp)

    def snapshot(self) -> dict:
        """Return a JSON-ready description of this datastream."""
        return {
            "key": self.key,
            "index": self.index,
            "name": self.name,
            "default_name": self.default_name,
            "custom_name": self.custom_name,
            "value": self.value,
            "updated_at": self.updated_at,
        }


def make_default_stream(mode: str, index: int) -> Datastream:
    """Create the datastream for one field position with its default name."""
    normalized = normalize_mode(mode)
    if normalized == "csv":
        if index == 0:
            return Datastream(normalized, index, "time", "time")
        key = f"datapoint {index}"
        return Datastream(normalized, index, key, key)

    if index == 0:
        return Datastream(normalized, index, "time", "time")
    if index == 1:
        return Datastream(normalized, index, "frame", "frame")
    if index == 2:
        return Datastream(normalized, index, "can_id", "can_id")
    key = f"byte {index - 2}"
    return Datastream(normalized, index, key, key)


def _csv_fields(line: str) -> list[str | None] | None:
    if "," not in line:
        return None
    cells = [cell.strip() for cell in line.split(",")]
    if len(cells) < 2:
        return None
    return cells


def _crtd_fields(line: str) -> list[str | None] | None:
    tokens = line.split()
    if len(tokens) < 3:
        return None

    try:
        timestamp = float(tokens[0])
    except ValueError:
        return None
    if not math.isfinite(timestamp):
        return None

    index = 1
    frame: str | None = None
    if index < len(tokens) and _FRAME_RE.fullmatch(tokens[index]):
        frame = tokens[index]
        index += 1

    if index >= len(tokens):
        return None
    can_id = tokens[index]
    if not _HEX_RE.fullmatch(can_id):
        return None
    index += 1

    data_bytes = tokens[index:]
    if not data_bytes or not all(_BYTE_RE.fullmatch(token) for token in data_bytes):
        return None

    return [tokens[0], frame, can_id, *data_bytes]


def extract_fields(
    line: str,
    mode: str | None = None,
) -> tuple[str, list[str | None]] | None:
    """Split one raw line into ``(mode, fields)``, or ``None`` if unusable.

    When ``mode`` is omitted, a line containing a comma is treated as CSV;
    otherwise a valid CRTD line is detected by its timestamp and CAN fields.
    """
    if mode is not None:
        normalized = normalize_mode(mode)
        fields = _csv_fields(line) if normalized == "csv" else _crtd_fields(line)
        if fields is None:
            return None
        return normalized, fields

    csv_fields = _csv_fields(line)
    if csv_fields is not None:
        return "csv", csv_fields

    crtd_fields = _crtd_fields(line)
    if crtd_fields is not None:
        return "can", crtd_fields

    return None
