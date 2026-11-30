"""Parse CSV recordings produced by GCGUI live capture.

A recording looks like this::

    # gcgui csv live capture 2026-09-26T13:40:00.000Z
    12.345, 512, 23.7
    12.545, 508, 23.8

The first column is used as the timestamp when it is numeric. Lines without a
numeric first column are given an even 100 ms spacing so they still replay in
order, matching the original JavaScript parser.
"""

import math

from app.parsers.crtd_parser import ParsedRecording, ReplayLine

FALLBACK_INTERVAL_S = 0.1


def parse_csv_log(content: str) -> ParsedRecording:
    """Parse CSV log text into replayable lines."""
    lines = content.splitlines()

    header: str | None = None
    messages: list[ReplayLine] = []
    last_timestamp = 0.0
    has_timestamp = False

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(("#", "CXX")):
            if header is None and line.startswith("#"):
                header = line
            continue
        if "," not in line:
            continue

        cells = [cell.strip() for cell in line.split(",")]
        if len(cells) < 2:
            continue

        fallback = last_timestamp + FALLBACK_INTERVAL_S if has_timestamp else 0.0
        try:
            timestamp = float(cells[0])
        except ValueError:
            timestamp = fallback
        if not math.isfinite(timestamp):
            timestamp = fallback

        messages.append(ReplayLine(timestamp=timestamp, line=line))
        last_timestamp = timestamp
        has_timestamp = True

    return ParsedRecording(header=header, messages=messages)
