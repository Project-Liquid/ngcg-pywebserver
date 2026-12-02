"""Tests for backend/app/services/replay_manager.py."""

import asyncio

import pytest
from app.services.replay_manager import ReplayError, ReplayManager

CRTD = """CXXRTL gcgui live capture 2026-03-29T16:24:25.879Z
0.000 R11 01 02
0.100 R11 03 04
0.200 R11 05 06
"""


def make_manager(tmp_path, statuses=None):
    lines = []

    def sink(line, record=True):
        lines.append((line, record))

    manager = ReplayManager(
        directory=tmp_path,
        line_sink=sink,
        on_status=statuses.append if statuses is not None else None,
    )
    return manager, lines


def write_recording(tmp_path, name="sample.crtd", content=CRTD):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


async def wait_for_completion(manager, timeout=3.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        status = manager.status()
        if status["completed"] and not status["is_playing"]:
            return status
        await asyncio.sleep(0.01)
    raise AssertionError("Replay did not finish in time")


@pytest.mark.asyncio
async def test_load_parses_recording_and_reports_status(tmp_path):
    write_recording(tmp_path)
    statuses = []
    manager, _ = make_manager(tmp_path, statuses)

    status = await manager.load("sample.crtd")

    assert status["loaded"] is True
    assert status["filename"] == "sample.crtd"
    assert status["format"] == "can"
    assert status["total_messages"] == 3
    assert status["current_index"] == 0
    assert status["is_playing"] is False
    assert statuses[-1]["loaded"] is True


@pytest.mark.asyncio
async def test_start_emits_every_line_and_completes(tmp_path):
    write_recording(tmp_path)
    manager, lines = make_manager(tmp_path)
    await manager.load("sample.crtd")

    await manager.start(speed=100)
    status = await wait_for_completion(manager)

    assert [line for line, _ in lines] == [
        "0.000 R11 01 02",
        "0.100 R11 03 04",
        "0.200 R11 05 06",
    ]
    assert all(record is False for _, record in lines)
    assert status["current_index"] == 3
    assert status["completed"] is True


@pytest.mark.asyncio
async def test_pause_stops_at_current_position_and_start_resumes(tmp_path):
    write_recording(tmp_path)
    manager, lines = make_manager(tmp_path)
    await manager.load("sample.crtd")

    await manager.start(speed=0.5)
    await asyncio.sleep(0.01)
    paused = await manager.pause()
    emitted = len(lines)

    assert paused["is_playing"] is False
    assert paused["current_index"] == emitted
    await asyncio.sleep(0.05)
    assert len(lines) == emitted

    await manager.start(speed=100)
    await wait_for_completion(manager)
    assert len(lines) == 3


@pytest.mark.asyncio
async def test_stop_resets_to_beginning(tmp_path):
    write_recording(tmp_path)
    manager, _ = make_manager(tmp_path)
    await manager.load("sample.crtd")
    await manager.start(speed=100)
    await asyncio.sleep(0.01)

    status = await manager.stop()

    assert status["is_playing"] is False
    assert status["current_index"] == 0
    assert status["completed"] is False


@pytest.mark.asyncio
async def test_seek_changes_position(tmp_path):
    write_recording(tmp_path)
    manager, _ = make_manager(tmp_path)
    await manager.load("sample.crtd")

    status = await manager.seek(2)

    assert status["current_index"] == 2
    assert status["current_time"] == 0.2


@pytest.mark.asyncio
async def test_seek_rejects_invalid_position(tmp_path):
    write_recording(tmp_path)
    manager, _ = make_manager(tmp_path)
    await manager.load("sample.crtd")

    with pytest.raises(ValueError, match="outside the recording"):
        await manager.seek(99)
    with pytest.raises(ValueError, match="outside the recording"):
        await manager.seek(-1)


@pytest.mark.asyncio
async def test_step_emits_message_and_pauses(tmp_path):
    write_recording(tmp_path)
    manager, lines = make_manager(tmp_path)
    await manager.load("sample.crtd")
    await manager.start(speed=100)

    status = await manager.step(1)

    assert status["is_playing"] is False
    assert status["current_index"] == 1
    assert lines[-1] == ("0.100 R11 03 04", False)


@pytest.mark.asyncio
async def test_step_rejects_invalid_position(tmp_path):
    write_recording(tmp_path)
    manager, _ = make_manager(tmp_path)
    await manager.load("sample.crtd")

    with pytest.raises(ValueError, match="outside the recording"):
        await manager.step(99)


@pytest.mark.asyncio
async def test_step_without_loaded_recording_raises(tmp_path):
    manager, _ = make_manager(tmp_path)

    with pytest.raises(ReplayError, match="No recording is loaded"):
        await manager.step(0)


@pytest.mark.asyncio
async def test_start_without_loaded_recording_raises(tmp_path):
    manager, _ = make_manager(tmp_path)

    with pytest.raises(ReplayError, match="No recording is loaded"):
        await manager.start()


@pytest.mark.asyncio
async def test_start_rejects_invalid_speed(tmp_path):
    write_recording(tmp_path)
    manager, _ = make_manager(tmp_path)
    await manager.load("sample.crtd")

    with pytest.raises(ValueError, match="Speed must be between"):
        await manager.start(speed=0)


@pytest.mark.asyncio
async def test_load_rejects_unsafe_or_missing_names(tmp_path):
    manager, _ = make_manager(tmp_path)

    with pytest.raises(ValueError):
        await manager.load("../secret.crtd")
    with pytest.raises(ValueError):
        await manager.load("notes.txt")
    with pytest.raises(FileNotFoundError):
        await manager.load("missing.crtd")


@pytest.mark.asyncio
async def test_load_rejects_recording_without_messages(tmp_path):
    write_recording(tmp_path, "empty.crtd", "CXXRTL header only\n")
    manager, _ = make_manager(tmp_path)

    with pytest.raises(ReplayError, match="no replayable lines"):
        await manager.load("empty.crtd")


@pytest.mark.asyncio
async def test_csv_recording_replays_raw_lines(tmp_path):
    write_recording(
        tmp_path,
        "sample.csv",
        "# gcgui csv live capture 2026-09-26T13:40:00.000Z\n"
        "0.0, 512, 23.7\n"
        "0.1, 508, 23.8\n",
    )
    manager, lines = make_manager(tmp_path)

    status = await manager.load("sample.csv")
    await manager.start(speed=100)
    await wait_for_completion(manager)

    assert status["format"] == "csv"
    assert [line for line, _ in lines] == ["0.0, 512, 23.7", "0.1, 508, 23.8"]
