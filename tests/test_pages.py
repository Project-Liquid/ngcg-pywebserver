"""Tests for the Python-rendered example page."""

from app.main import app
from app.pages import routes as pages
from fastapi.testclient import TestClient

client = TestClient(app)


def test_example_page_renders_backend_values(monkeypatch):
    monkeypatch.setattr(
        pages.recording_manager,
        "status",
        lambda: {
            "active": True,
            "filename": "live-test.crtd",
            "format": "can",
            "started_at": "2026-01-01T12:00:00Z",
            "line_count": 7,
            "error": None,
        },
    )
    monkeypatch.setattr(
        pages.serial_manager,
        "status",
        lambda: {
            "connected": True,
            "port": "/dev/ttyUSB0",
            "baud_rate": 115200,
            "error": None,
        },
    )
    monkeypatch.setattr(
        pages.data_manager,
        "recent_lines",
        lambda limit: [
            {
                "type": "serial_data",
                "timestamp": "2026-01-01T12:00:01Z",
                "data": "hello from serial",
            }
        ],
    )

    response = client.get("/example")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Lorem ipsum" in response.text
    assert "live-test.crtd" in response.text
    assert "/dev/ttyUSB0" in response.text
    assert "hello from serial" in response.text


def test_example_page_handles_empty_state(monkeypatch):
    monkeypatch.setattr(
        pages.recording_manager,
        "status",
        lambda: {
            "active": False,
            "filename": None,
            "format": None,
            "started_at": None,
            "line_count": 0,
            "error": None,
        },
    )
    monkeypatch.setattr(
        pages.serial_manager,
        "status",
        lambda: {
            "connected": False,
            "port": None,
            "baud_rate": 115200,
            "error": None,
        },
    )
    monkeypatch.setattr(pages.data_manager, "recent_lines", lambda limit: [])

    response = client.get("/example")

    assert response.status_code == 200
    assert "No serial lines yet" in response.text


def test_files_page_lists_folders_and_downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(pages, "FILES_ROOT", tmp_path)
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    sample = recordings / "sample.crtd"
    sample.write_text("CXXRTL\n0.0 R11 01 02\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("notes", encoding="utf-8")

    root = client.get("/files")

    assert root.status_code == 200
    assert "recordings" in root.text
    assert "notes.txt" in root.text
    assert "/files?path=recordings" in root.text

    listing = client.get("/files", params={"path": "recordings"})

    assert listing.status_code == 200
    assert "sample.crtd" in listing.text
    assert "/files/download?path=recordings/sample.crtd" in listing.text

    download = client.get(
        "/files/download",
        params={"path": "recordings/sample.crtd"},
    )

    assert download.status_code == 200
    assert download.text == "CXXRTL\n0.0 R11 01 02\n"
    assert "attachment" in download.headers["content-disposition"]


def test_files_page_rejects_paths_outside_the_data_root(tmp_path, monkeypatch):
    root = tmp_path / "data"
    root.mkdir()
    monkeypatch.setattr(pages, "FILES_ROOT", root)
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")

    for path in ("../secret.txt", "/etc/passwd", "..\\secret.txt"):
        assert client.get("/files", params={"path": path}).status_code == 404
        assert (
            client.get("/files/download", params={"path": path}).status_code == 404
        )


def test_files_download_rejects_a_folder(tmp_path, monkeypatch):
    root = tmp_path / "data"
    (root / "recordings").mkdir(parents=True)
    monkeypatch.setattr(pages, "FILES_ROOT", root)

    response = client.get("/files/download", params={"path": "recordings"})

    assert response.status_code == 404


def test_files_page_shows_python_runner(tmp_path, monkeypatch):
    monkeypatch.setattr(pages, "FILES_ROOT", tmp_path)
    user = tmp_path / "user"
    user.mkdir()
    (user / "hello.py").write_text('print("hello")', encoding="utf-8")
    (user / "notes.txt").write_text("notes", encoding="utf-8")

    response = client.get("/files", params={"path": "user"})

    assert response.status_code == 200
    assert "/files/execute?path=user/hello.py" in response.text
    assert "execute python file" in response.text
    assert "/files/execute?path=user/notes.txt" not in response.text


def test_execute_python_file_returns_output(tmp_path, monkeypatch):
    monkeypatch.setattr(pages, "FILES_ROOT", tmp_path)
    script = tmp_path / "hello.py"
    script.write_text('print("hello runner")\nprint("oops", file=__import__("sys").stderr)\n', encoding="utf-8")

    response = client.post("/files/execute", params={"path": "hello.py"})

    assert response.status_code == 200
    assert "hello runner" in response.text
    assert "oops" in response.text
    assert "exit 0" in response.text
    assert "hello.py" in response.text


def test_execute_python_file_reports_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(pages, "FILES_ROOT", tmp_path)
    (tmp_path / "broken.py").write_text(
        'raise SystemExit("failed hard")', encoding="utf-8"
    )

    response = client.post("/files/execute", params={"path": "broken.py"})

    assert response.status_code == 200
    assert "failed hard" in response.text
    assert "exit 1" in response.text


def test_execute_python_file_times_out(tmp_path, monkeypatch):
    monkeypatch.setattr(pages, "FILES_ROOT", tmp_path)
    monkeypatch.setattr(pages, "PYTHON_EXECUTE_TIMEOUT", 0.2)
    (tmp_path / "slow.py").write_text("import time\ntime.sleep(5)\n", encoding="utf-8")

    response = client.post("/files/execute", params={"path": "slow.py"})

    assert response.status_code == 200
    assert "timed out" in response.text


def test_execute_python_file_rejects_non_python_and_unsafe_paths(
    tmp_path, monkeypatch
):
    root = tmp_path / "data"
    root.mkdir()
    monkeypatch.setattr(pages, "FILES_ROOT", root)
    (root / "notes.txt").write_text("notes", encoding="utf-8")
    (tmp_path / "secret.py").write_text('print("secret")', encoding="utf-8")

    wrong_suffix = client.post("/files/execute", params={"path": "notes.txt"})
    assert wrong_suffix.status_code == 400

    for path in ("../secret.py", "/etc/passwd", "missing.py"):
        response = client.post("/files/execute", params={"path": path})
        assert response.status_code == 404
