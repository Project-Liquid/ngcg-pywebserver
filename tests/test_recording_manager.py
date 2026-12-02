"""Tests for backend/app/services/recording_manager.py."""

from pathlib import Path

import pytest
from app.services.recording_manager import RecordingError, RecordingManager


@pytest.fixture
def manager(tmp_path):
    statuses = []
    recorder = RecordingManager(directory=tmp_path, on_status=statuses.append)
    recorder.statuses = statuses
    yield recorder
    recorder.stop()


def test_start_writes_compatible_crtd_header(manager):
    status = manager.start("can")

    path = Path(manager.directory) / status["filename"]
    assert path.suffix == ".crtd"
    assert path.name.startswith("live-")
    assert status["active"] is True
    assert status["format"] == "can"
    assert path.read_text(encoding="utf-8").startswith(
        "CXXRTL gcgui live capture "
    )
    assert manager.statuses[-1]["active"] is True


def test_start_writes_compatible_csv_header(manager):
    status = manager.start("csv")

    path = Path(manager.directory) / status["filename"]
    assert path.suffix == ".csv"
    assert path.read_text(encoding="utf-8").startswith(
        "# gcgui csv live capture "
    )


def test_record_line_writes_exact_lines_and_strips_line_endings(manager):
    status = manager.start("can")

    assert manager.record_line("2172.562 R29 00 01\r\n") is True
    assert manager.record_line("second line\n") is True
    assert manager.record_line("") is False

    path = Path(manager.directory) / status["filename"]
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("CXXRTL")
    assert lines[1:] == ["2172.562 R29 00 01", "second line"]
    assert manager.status()["line_count"] == 2


def test_stop_closes_file_and_reports_status(manager):
    status = manager.start("can")
    path = Path(manager.directory) / status["filename"]

    stopped = manager.stop()

    assert stopped["active"] is False
    assert stopped["filename"] is None
    assert stopped["saved_as"] == status["filename"]
    assert manager.is_recording() is False
    assert manager.record_line("ignored") is False
    assert path.exists()


def test_stop_can_rename_recording(manager):
    status = manager.start("can")
    original = Path(manager.directory) / status["filename"]

    stopped = manager.stop("qualifying run")

    renamed = Path(manager.directory) / "qualifying run.crtd"
    assert stopped["saved_as"] == "qualifying run.crtd"
    assert stopped["error"] is None
    assert renamed.exists()
    assert not original.exists()
    assert renamed.read_text(encoding="utf-8").startswith("CXXRTL")


def test_stop_keeps_the_recording_format_extension(manager):
    manager.start("csv")

    stopped = manager.stop("pitwall.csv")

    assert stopped["saved_as"] == "pitwall.csv"
    assert (Path(manager.directory) / "pitwall.csv").exists()


def test_stop_name_collision_gets_a_suffix(manager):
    manager.start("can")
    manager.stop("run")
    manager.start("can")

    stopped = manager.stop("run.crtd")

    assert stopped["saved_as"] == "run-2.crtd"
    assert (Path(manager.directory) / "run.crtd").exists()
    assert (Path(manager.directory) / "run-2.crtd").exists()


def test_stop_keeps_timestamp_name_when_name_is_unsafe(manager):
    status = manager.start("can")

    stopped = manager.stop("../escape")

    assert stopped["saved_as"] == status["filename"]
    assert stopped["error"]
    assert (Path(manager.directory) / status["filename"]).exists()
    assert not (Path(manager.directory).parent / "escape.crtd").exists()


def test_starting_same_format_keeps_existing_file(manager):
    first = manager.start("can")
    second = manager.start("can")

    assert second["filename"] == first["filename"]
    assert len(list(Path(manager.directory).iterdir())) == 1


def test_switching_format_closes_previous_file(manager):
    first = manager.start("can")
    second = manager.start("csv")

    assert second["filename"] != first["filename"]
    assert len(list(Path(manager.directory).iterdir())) == 2
    assert manager.status()["format"] == "csv"


def test_start_rejects_unknown_format(manager):
    with pytest.raises(RecordingError, match="Unsupported recording format"):
        manager.start("binary")


def test_list_recordings_returns_newest_first_and_ignores_other_files(manager):
    manager.start("can")
    manager.stop()
    manager.start("csv")
    manager.stop()
    (Path(manager.directory) / "notes.txt").write_text("ignore me")

    recordings = manager.list_recordings()

    assert {item["format"] for item in recordings} == {"can", "csv"}
    assert len(recordings) == 2
    assert recordings[0]["filename"].endswith(".csv")
    assert recordings[0]["modified"].endswith("Z")
    assert recordings[0]["size"] > 0


def test_list_recordings_returns_empty_when_directory_missing(tmp_path):
    manager = RecordingManager(directory=tmp_path / "missing")

    assert manager.list_recordings() == []


def test_resolve_rejects_path_traversal(manager):
    with pytest.raises(ValueError):
        manager.resolve("../secret.crtd")
    with pytest.raises(ValueError):
        manager.resolve("/etc/passwd")
    with pytest.raises(ValueError):
        manager.resolve("notes.txt")
    with pytest.raises(FileNotFoundError):
        manager.resolve("missing.crtd")


def test_delete_removes_finished_recording(manager):
    status = manager.start("can")
    path = Path(manager.directory) / status["filename"]
    manager.stop()

    assert manager.delete(status["filename"]) is True
    assert not path.exists()


def test_delete_refuses_active_recording(manager):
    status = manager.start("can")

    with pytest.raises(RecordingError, match="active recording"):
        manager.delete(status["filename"])

    assert (Path(manager.directory) / status["filename"]).exists()


def test_delete_missing_recording_returns_false(manager):
    assert manager.delete("missing.crtd") is False


def test_delete_rejects_path_traversal(manager):
    with pytest.raises(ValueError):
        manager.delete("../secret.crtd")
