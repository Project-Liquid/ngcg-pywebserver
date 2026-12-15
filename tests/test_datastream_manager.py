"""Tests for backend/app/services/datastream.py and datastream_manager.py."""

from datetime import UTC, datetime

import pytest
from app.services.datastream import Datastream, extract_fields, normalize_mode
from app.services.datastream_manager import DatastreamError, DatastreamManager


def test_datastream_uses_default_name_until_renamed():
    stream = Datastream("csv", 1, "datapoint 1", "datapoint 1")

    assert stream.name == "datapoint 1"

    stream.set_name("Temperature")
    assert stream.name == "Temperature"
    assert stream.snapshot()["custom_name"] == "Temperature"

    stream.set_name("")
    assert stream.name == "datapoint 1"


def test_extract_csv_fields_uses_frontend_names():
    extracted = extract_fields("12.345, 512, 23.7")

    assert extracted == ("csv", ["12.345", "512", "23.7"])


def test_extract_crtd_fields_includes_frame_can_id_and_bytes():
    extracted = extract_fields("4611.387 R11 36 7D 96 4F 03 B1 97 38 23")

    assert extracted == (
        "can",
        ["4611.387", "R11", "36", "7D", "96", "4F", "03", "B1", "97", "38", "23"],
    )


def test_extract_crtd_accepts_missing_frame_marker():
    extracted = extract_fields("1.000 202C 00 01")

    assert extracted == ("can", ["1.000", None, "202C", "00", "01"])


def test_extract_fields_ignores_unrelated_lines():
    assert extract_fields("plain text") is None
    assert extract_fields("CXXRTL gcgui live capture") is None
    assert extract_fields("1.0 R11 zz") is None


def test_normalize_mode_accepts_crtd_alias():
    assert normalize_mode("crtd") == "can"
    assert normalize_mode("CAN") == "can"
    assert normalize_mode("csv") == "csv"
    with pytest.raises(ValueError):
        normalize_mode("binary")


def test_manager_defaults_to_can_mode_before_any_data(tmp_path):
    manager = DatastreamManager(path=tmp_path / "datastreams.json")

    assert manager.status()["active_mode"] == "can"
    assert manager.status()["count"] == 0


def test_manager_auto_detects_csv_streams_and_default_names(tmp_path):
    manager = DatastreamManager(path=tmp_path / "datastreams.json")

    status = manager.handle_line("12.345, 512, 23.7")

    assert status is not None
    assert status["active_mode"] == "csv"
    assert status["mode"] == "csv"
    assert status["count"] == 3
    assert [stream["key"] for stream in status["streams"]] == [
        "time",
        "datapoint 1",
        "datapoint 2",
    ]
    assert [stream["name"] for stream in status["streams"]] == [
        "time",
        "datapoint 1",
        "datapoint 2",
    ]
    assert [stream["value"] for stream in status["streams"]] == [
        "12.345",
        "512",
        "23.7",
    ]


def test_manager_grows_to_widest_crtd_line(tmp_path):
    manager = DatastreamManager(path=tmp_path / "datastreams.json")

    manager.handle_line("1.0 R11 36 7D")
    status = manager.handle_line("1.1 R11 36 7D 96 4F")

    assert status is not None
    assert status["count"] == 6
    assert [stream["key"] for stream in status["streams"]] == [
        "time",
        "frame",
        "can_id",
        "byte 1",
        "byte 2",
        "byte 3",
    ]
    assert [stream["value"] for stream in status["streams"]] == [
        "1.1",
        "R11",
        "36",
        "7D",
        "96",
        "4F",
    ]


def test_manager_keeps_separate_streams_per_mode(tmp_path):
    manager = DatastreamManager(path=tmp_path / "datastreams.json")

    manager.handle_line("1.0 R11 36 7D")
    manager.handle_line("2.0, 3.0, 4.0")

    can_status = manager.status("can")
    csv_status = manager.status("csv")

    assert can_status["count"] == 4
    assert csv_status["count"] == 3
    assert manager.status()["active_mode"] == "csv"


def test_manager_uses_timestamp_for_updates(tmp_path):
    manager = DatastreamManager(path=tmp_path / "datastreams.json")
    timestamp = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    status = manager.handle_line("1.0, 2.0", timestamp)

    assert status["streams"][0]["updated_at"] == "2026-01-01T12:00:00Z"


def test_manager_uses_one_timestamp_for_every_field(tmp_path):
    manager = DatastreamManager(path=tmp_path / "datastreams.json")

    status = manager.handle_line("1.0, 2.0, 3.0")

    updated_at = {stream["updated_at"] for stream in status["streams"]}
    assert len(updated_at) == 1


def test_manager_saves_names_and_reloads_them(tmp_path):
    path = tmp_path / "datastreams.json"
    manager = DatastreamManager(path=path)
    manager.handle_line("12.345, 512, 23.7")

    status = manager.set_names(
        "csv",
        {"time": "Timestamp", "datapoint 1": "Pressure", "datapoint 2": ""},
    )

    assert [stream["name"] for stream in status["streams"]] == [
        "Timestamp",
        "Pressure",
        "datapoint 2",
    ]
    assert path.is_file()

    reloaded = DatastreamManager(path=path)
    status = reloaded.status("csv")

    assert status["count"] == 3
    assert [stream["name"] for stream in status["streams"]] == [
        "Timestamp",
        "Pressure",
        "datapoint 2",
    ]


def test_manager_saves_names_atomically(tmp_path):
    path = tmp_path / "datastreams.json"
    manager = DatastreamManager(path=path)
    manager.handle_line("1.0, 2.0")

    manager.set_names("csv", {"datapoint 1": "Value"})

    assert path.is_file()
    assert list(tmp_path.glob(".*.tmp")) == []


def test_manager_rejects_invalid_names(tmp_path):
    manager = DatastreamManager(path=tmp_path / "datastreams.json")
    manager.handle_line("1.0, 2.0")

    with pytest.raises(ValueError):
        manager.set_names("csv", {"datapoint 1": "x" * 65})
    with pytest.raises(ValueError):
        manager.set_names("csv", {"datapoint 1": "bad\nname"})


def test_manager_restores_names_when_saving_fails(tmp_path, monkeypatch):
    manager = DatastreamManager(path=tmp_path / "datastreams.json")
    manager.handle_line("1.0, 2.0")
    manager.set_names("csv", {"datapoint 1": "Original"})

    def fail_to_save():
        raise OSError("disk full")

    monkeypatch.setattr(manager, "_save_locked", fail_to_save)

    with pytest.raises(DatastreamError):
        manager.set_names("csv", {"datapoint 1": "New"})

    assert manager.status("csv")["streams"][1]["name"] == "Original"


def test_manager_notifies_only_when_streams_or_names_change(tmp_path):
    events = []
    manager = DatastreamManager(
        path=tmp_path / "datastreams.json", on_change=events.append
    )

    manager.handle_line("1.0, 2.0")
    manager.handle_line("1.1, 2.1")
    manager.set_names("csv", {"datapoint 1": "Value"})

    assert len(events) == 2
    assert events[0]["count"] == 2
    assert events[1]["streams"][1]["name"] == "Value"


def test_manager_notifies_when_active_mode_changes(tmp_path):
    events = []
    manager = DatastreamManager(
        path=tmp_path / "datastreams.json", on_change=events.append
    )

    manager.handle_line("1.0, 2.0")
    manager.handle_line("1.0 R11 01 02")

    assert len(events) == 2
    assert events[-1]["active_mode"] == "can"
    assert events[-1]["mode"] == "can"
