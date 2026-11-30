"""Tests for the CRTD and CSV replay parsers."""

import pytest
from app.parsers import parse_recording
from app.parsers.crtd_parser import parse_crtd
from app.parsers.csv_parser import parse_csv_log

CRTD = """CXXRTL gcgui live capture 2026-03-29T16:24:25.879Z
4611.387 R11 36 7D 96 4F 03 B1 97 38 23
4611.430 R29 00001F2C 02 06 22 00 6A 00 FF FF
not a message
4612.000 T29 01 02
"""

CSV = """# gcgui csv live capture 2026-09-26T13:40:00.000Z
12.345, 512, 23.7
12.545, 508, 23.8
not csv
label, 1, 2
"""


def test_parse_crtd_reads_header_and_messages():
    parsed = parse_crtd(CRTD)

    assert parsed.header == "CXXRTL gcgui live capture 2026-03-29T16:24:25.879Z"
    assert [message.timestamp for message in parsed.messages] == [
        4611.387,
        4611.43,
        4612.0,
    ]
    assert parsed.messages[0].line == "4611.387 R11 36 7D 96 4F 03 B1 97 38 23"
    assert parsed.messages[1].line.startswith("4611.430 R29")
    assert parsed.messages[2].line == "4612.000 T29 01 02"
    assert parsed.duration == 4612.0


def test_parse_crtd_accepts_file_without_header():
    parsed = parse_crtd("0.000 R29 00 01\n0.100 R29 00 02\n")

    assert parsed.header is None
    assert len(parsed.messages) == 2


def test_parse_crtd_skips_invalid_lines():
    parsed = parse_crtd("CXXRTL capture\n\n1.0 R11\n2.0 R11 zz\n3.0 R11 00\n")

    assert len(parsed.messages) == 1
    assert parsed.messages[0].line == "3.0 R11 00"


def test_parse_csv_reads_header_and_numeric_timestamps():
    parsed = parse_csv_log(CSV)

    assert parsed.header == "# gcgui csv live capture 2026-09-26T13:40:00.000Z"
    assert [message.timestamp for message in parsed.messages] == [
        12.345,
        12.545,
        12.645,
    ]
    assert parsed.messages[2].line == "label, 1, 2"
    assert parsed.duration == 12.645


def test_parse_csv_uses_fallback_spacing_for_missing_timestamps():
    parsed = parse_csv_log("first, 1\nsecond, 2\n")

    assert [message.timestamp for message in parsed.messages] == [0.0, 0.1]


def test_parse_csv_ignores_lines_without_commas():
    parsed = parse_csv_log("# header\n1.0, 2\nplain text\n")

    assert len(parsed.messages) == 1


def test_parse_recording_dispatches_by_extension():
    assert parse_recording(CRTD, "capture.crtd").messages
    assert parse_recording(CSV, "capture.csv").messages


def test_parse_recording_rejects_unknown_extension():
    with pytest.raises(ValueError, match="Unsupported recording type"):
        parse_recording("data", "capture.txt")
