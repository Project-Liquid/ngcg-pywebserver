"""Parsers shared by recording and replay."""

from pathlib import Path

from app.parsers.crtd_parser import ParsedRecording, ReplayLine, parse_crtd
from app.parsers.csv_parser import parse_csv_log

__all__ = [
    "ParsedRecording",
    "ReplayLine",
    "parse_crtd",
    "parse_csv_log",
    "parse_recording",
]


def parse_recording(content: str, filename: str | Path) -> ParsedRecording:
    """Parse a recording based on its file extension."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".crtd":
        return parse_crtd(content)
    if suffix == ".csv":
        return parse_csv_log(content)
    raise ValueError(f"Unsupported recording type: {suffix or 'unknown'}")
