# Python pages: a beginner's guide

This guide is for someone who knows a little Python but has not built a web
page before. It explains how to add a page that FastAPI renders with Python,
how to read data from the running server, and how to show that data in HTML.

You do **not** need to know React to follow this guide. The interactive
dashboard at `/dashboard` is still React; Python pages are a second, simpler
option for reports, tables, forms, and diagnostics.

## Contents

1. [The short version](#the-short-version)
2. [Create your first page](#part-1--create-your-first-page)
3. [How templates work](#how-templates-work)
4. [Fetch information from the backend](#part-2--fetch-information-from-the-backend)
5. [Serial, recording, datastream, replay, config, parser, and path calls](#serial-information)
6. [Browser JavaScript, HTTP, and WebSocket calls](#part-3--fetch-information-from-browser-javascript)
7. [Common mistakes](#common-mistakes)
8. [Testing and security](#test-your-page)

## The short version

A Python page has three pieces:

1. **A route** — a Python function that runs when someone opens a URL.
2. **A template** — an HTML file with placeholders such as `{{ name }}`.
3. **A context** — the Python values passed into the template.

The example page already in the project is:

- URL: <http://127.0.0.1:8000/example>
- Route: `backend/app/pages/routes.py`
- Template: `backend/app/templates/example.html`

Open the page, then read the files beside this guide. That is often faster
than reading the whole guide first.

---

## Part 1 — Create your first page

We will add a page at `/reports` that lists recordings. Follow the steps in
order.

### Step 1: Pick the URL and the function name

Choose a URL that does not already exist. For this example:

```text
URL:      /reports
Function: reports_page
Template: reports.html
```

Avoid URLs that start with `/api`, `/ws`, or `/docs`. Those are used by the
server and its API.

### Step 2: Create the HTML template

Create a new file:

```text
backend/app/templates/reports.html
```

Put this inside it:

```html
{% extends "base.html" %}

{% block title %}Reports · GCGUI Web{% endblock %}

{% block content %}
  <h1>Reports</h1>
  <p>There are {{ recordings|length }} recordings on the server.</p>

  {% if recordings %}
    <ul>
      {% for item in recordings %}
        <li>
          <strong>{{ item.filename }}</strong>
          — {{ item.format }}, {{ item.size }} bytes
        </li>
      {% endfor %}
    </ul>
  {% else %}
    <p>No recordings yet.</p>
  {% endif %}
{% endblock %}
```

`{% extends "base.html" %}` means “use the shared page layout.” The
`{% block content %}` part is inserted into that layout. The base template
already contains the navigation bar, dark theme, and footer.

### Step 3: Add the route

Open:

```text
backend/app/pages/routes.py
```

Add this function near the existing `example_page` function:

```python
@router.get("/reports", response_class=HTMLResponse)
def reports_page(request: Request) -> HTMLResponse:
    """Render a list of recordings."""
    return templates.TemplateResponse(
        request=request,
        name="reports.html",
        context={
            "recordings": recording_manager.list_recordings(),
        },
    )
```

The important parts are:

- `@router.get("/reports")` — answer a browser `GET` request for `/reports`.
- `request: Request` — FastAPI supplies information about the request.
- `request=request` — required by current Starlette/FastAPI templates.
- `name="reports.html"` — the file under `backend/app/templates/`.
- `context={...}` — the values the template can print.

### Step 4: Make sure the page router is registered

This is already done in this project. In `backend/app/main.py` you should see:

```python
from app.pages.routes import router as pages_router

# ... other routers ...

app.include_router(pages_router)
```

If you create a completely new router file later, import it and call
`app.include_router(...)` the same way.

The page router must be registered **before** the React static-file mount. In
this project it is, so `/reports` is matched before the “serve `index.html`”
fallback.

### Step 5: Restart and open the page

If the server is running with `--reload`, it usually restarts by itself. If
not, stop it with `Ctrl+C` and start it again:

```bash
uv run uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

Open:

```text
http://127.0.0.1:8000/reports
```

You should see the list of recordings, or “No recordings yet.”

If you use the Vite dev server on port `5173`, remember that Python pages live
on the backend port. Open `http://127.0.0.1:8000/reports`, not
`http://127.0.0.1:5173/reports`.

### Step 6: Add a link (optional)

Open `backend/app/templates/base.html` and add a link inside the navigation:

```html
<nav aria-label="Main navigation">
  <a href="/dashboard">Dashboard</a>
  <a href="/reports">Reports</a>
  <a href="/example">Python example</a>
  <a href="/docs">API docs</a>
</nav>
```

Now every Python page shows the link.

### Step 7: Check your work

Run the project checks:

```bash
uv run pytest -q
uv run ruff check .
```

If the page is not found, check these first:

1. The route is inside `backend/app/pages/routes.py`.
2. `app.include_router(pages_router)` is present in `main.py`.
3. The URL starts with `/`.
4. The server was restarted after adding the route.

---

## How templates work

A template is normal HTML plus a small language called Jinja.

### Print a value

```html
<p>Hello, {{ name }}.</p>
```

### Print a fallback when a value is empty

```html
<p>Port: {{ serial.port or "not connected" }}</p>
```

### Use an `if`

```html
{% if recording.active %}
  <span class="pill warn">recording</span>
{% else %}
  <span class="pill">idle</span>
{% endif %}
```

### Loop over a list

```html
<ul>
  {% for item in recordings %}
    <li>{{ item.filename }}</li>
  {% endfor %}
</ul>
```

Useful loop helpers:

```html
{{ loop.index }}      <!-- 1, 2, 3, ... -->
{{ loop.index0 }}     <!-- 0, 1, 2, ... -->
{{ loop.first }}      <!-- True on the first item -->
{{ loop.last }}       <!-- True on the last item -->
```

### Count items

```html
<p>{{ recordings|length }} recordings</p>
```

### Access dictionary keys

Python dictionaries can be read with a dot:

```python
recording = {"active": True, "filename": "live.crtd"}
```

```html
{{ recording.active }}
{{ recording.filename }}
```

### Build links

```html
<a href="/reports">Reports</a>
<a href="/recording/{{ item.filename }}">Open</a>
```

### Escape values

Jinja escapes HTML by default. Do **not** add `|safe` to serial data or file
names; that would allow text from a device to inject HTML or JavaScript.

### Why `request=request` is required

Current FastAPI/Starlette templates need the request object to build URLs and
apply middleware correctly. Always pass it:

```python
return templates.TemplateResponse(
    request=request,
    name="reports.html",
    context={"recordings": recordings},
)
```

### Sync or async routes?

Most pages that only read data can be sync:

```python
@router.get("/reports", response_class=HTMLResponse)
def reports_page(request: Request) -> HTMLResponse:
    ...
```

Replay functions are async, so a page that calls them must be async:

```python
@router.get("/replay-summary", response_class=HTMLResponse)
async def replay_summary(request: Request) -> HTMLResponse:
    status = replay_manager.status()   # status() is sync
    # await replay_manager.pause()     # most replay actions are async
    ...
```

Do not call `time.sleep()` in a route. It blocks every browser. Use `await
asyncio.sleep(...)` only when you really need a delay.

---

## Part 2 — Fetch information from the backend

A Python page runs **inside the same process** as the serial reader, recorder,
and replay manager. It can call those objects directly. It does not need to
make an HTTP request to `/api/...`.

### The three rules

1. **Import the shared manager object.** Do not create a new `SerialManager`,
   `RecordingManager`, `ReplayManager`, or `DatastreamManager`; a new serial
   manager would compete for the physical port, and a new datastream manager
   would use a different in-memory field list.
2. **Call the function in the route.** Read the values once per page load.
3. **Pass the result to the template.** Use `context={...}` and print it with
   `{{ ... }}`.

The imports used in this guide are:

```python
from app.api.routes.serial import serial_manager
from app.services.broadcast_manager import manager as broadcast_manager
from app.services.config_manager import config_store
from app.services.data_manager import data_manager
from app.services.datastream_manager import datastream_manager
from app.services.recording_manager import recording_manager
from app.services.replay_manager import replay_manager
from app.parsers import parse_crtd, parse_csv_log, parse_recording
from app.paths import (
    CONFIGURATIONS_DIR,
    DATA_DIR,
    PROJECT_ROOT,
    RECORDINGS_DIR,
    ensure_data_dirs,
    safe_child,
)
```

### General page pattern

```python
@router.get("/status-page", response_class=HTMLResponse)
def status_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="status.html",
        context={
            "serial": serial_manager.status(),
            "recording": recording_manager.status(),
            "replay": replay_manager.status(),
        },
    )
```

Template:

```html
<p>Serial connected: {{ serial.connected }}</p>
<p>Recording active: {{ recording.active }}</p>
<p>Replay loaded: {{ replay.loaded }}</p>
```

### Quick reference

| I want to know… | Call |
|---|---|
| Is the serial port open? | `serial_manager.is_open()` |
| Which port and baud rate? | `serial_manager.status()` |
| Which ports exist? | `serial_manager.port_list()` |
| Is recording active? | `recording_manager.status()` |
| Which recordings exist? | `recording_manager.list_recordings()` |
| What did the device send recently? | `data_manager.recent_lines(25)` |
| Which CSV/CRTD fields were detected? | `datastream_manager.status()` |
| What is replay doing? | `replay_manager.status()` |
| Which layouts are saved? | `config_store.list_configs()` |
| Parse a recording in Python? | `parse_recording(content, filename)` |

### Step-by-step: fetch one value and show it

This is the smallest complete example. It shows whether recording is active.

**1. Open the page router.**

```text
backend/app/pages/routes.py
```

**2. Import the manager.**

```python
from app.services.recording_manager import recording_manager
```

**3. Add a route that calls the manager.**

```python
@router.get("/recording-state", response_class=HTMLResponse)
def recording_state(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="recording-state.html",
        context={
            "recording": recording_manager.status(),
        },
    )
```

**4. Create the template.**

```text
backend/app/templates/recording-state.html
```

```html
{% extends "base.html" %}

{% block title %}Recording state · GCGUI Web{% endblock %}

{% block content %}
  <h1>Recording state</h1>
  {% if recording.active %}
    <p>Recording to <strong>{{ recording.filename }}</strong>.</p>
    <p>{{ recording.line_count }} lines so far.</p>
  {% else %}
    <p>Recording is idle.</p>
  {% endif %}
{% endblock %}
```

**5. Restart the backend and open the URL.**

```text
http://127.0.0.1:8000/recording-state
```

The same five steps work for every call in this guide: import the shared
object, call a function, put the result in `context`, print it in a template,
and open the route.

---

## Serial information

### `serial_manager.status()`

Returns a dictionary with the current connection state.

```python
info = serial_manager.status()
# {
#   "connected": True,
#   "port": "/dev/ttyUSB0",
#   "baud_rate": 115200,
#   "error": None,
# }
```

```html
<p>Connected: {{ serial.connected }}</p>
<p>Port: {{ serial.port or "—" }}</p>
<p>Baud rate: {{ serial.baud_rate }}</p>
<p>Error: {{ serial.error or "—" }}</p>
```

### `serial_status_message()`

Builds the WebSocket-style `serial_status` dictionary for the current state.
It is a convenience wrapper used by the `/ws` route.

```python
from app.api.routes.serial import serial_status_message

message = serial_status_message()
# {"type": "serial_status", "connected": True, "port": "...", ...}
```

### `serial_manager.is_open()`

Returns `True` or `False`.

```python
if serial_manager.is_open():
    message = "The device is connected."
else:
    message = "No device is connected."
```

### `serial_manager.port_list()`

Returns a simple list of port names (strings).

```python
ports = serial_manager.port_list()
# ["/dev/ttyUSB0", "/dev/ttyACM0"]
```

```html
<ul>
  {% for port in ports %}
    <li>{{ port }}</li>
  {% endfor %}
</ul>
```

### `serial_manager.list_ports()`

Returns richer `ListPortInfo` objects with a device name, description, and
hardware ID. This is a `@staticmethod`, so it can be called on the class or the
shared object.

```python
for port in serial_manager.list_ports():
    print(port.device)       # /dev/ttyUSB0
    print(port.description)  # USB Serial
    print(port.hwid)         # USB VID:PID=...
```

### `serial_manager.port`

The currently selected port name, or `None`.

```python
current_port = serial_manager.port
```

### `serial_manager.baudrate`

The current baud rate as an integer.

```python
current_baud = serial_manager.baudrate
```

### `serial_manager.last_error`

The last serial error as a string, or `None`.

```python
last_error = serial_manager.last_error
```

### `serial_manager.connect_serial(...)`

Opens the port. Returns the serial object on success, or `None` on failure.
The method default is `9600`, but the GCGUI API route uses `115200`, so pass
the value explicitly in your own page.

```python
connection = serial_manager.connect_serial(
    port="/dev/ttyUSB0",
    baudrate=115200,
    timeout=1.0,
)

if connection is None:
    print(serial_manager.last_error)
```

> **Beginner warning:** Only one program can normally own a serial port. The
> server already owns the reader thread. Do not call `connect_serial()` from a
> page unless the user explicitly clicked a “Connect” button.

### `serial_manager.disconnect()`

Closes the port. Returns `None`.

```python
serial_manager.disconnect()
```

### `serial_manager.send(data)`

Sends an ASCII string and returns the number of bytes written, or `None` when
no port is open.

```python
written = serial_manager.send("hello\n")
if written is None:
    print("No serial port is connected")
```

### `serial_manager.send_raw(data)`

Sends `bytes` and returns the number of bytes written, or `None`.

```python
written = serial_manager.send_raw(b"\x00\x01\x02")
```

### `serial_manager.read()`

Reads whatever bytes are currently available. Returns `bytes` or `None`.

```python
data = serial_manager.read()
if data:
    print(data.decode("ascii", errors="replace"))
```

> **Beginner warning:** The background reader thread already consumes incoming
> bytes. Calling `read()` from a page can steal data from the live feed. For a
> page, use `data_manager.recent_lines()` instead.

### `serial_manager.fread()`

The formatted version of `read()`. Returns an ASCII string or `None`.

```python
text = serial_manager.fread()
if text:
    print(text)
```

> **Beginner warning:** Same warning as `read()` — prefer
> `recent_lines()` for pages.

---

## Recording information

### `recording_manager.status()`

Returns the current recording state.

```python
status = recording_manager.status()
# {
#   "active": True,
#   "filename": "live-2026-12-02T10-00-00-000Z.crtd",
#   "format": "can",
#   "started_at": "2026-12-02T10:00:00.000Z",
#   "line_count": 42,
#   "error": None,
# }
```

```html
<p>Active: {{ recording.active }}</p>
<p>File: {{ recording.filename or "—" }}</p>
<p>Lines: {{ recording.line_count }}</p>
```

### `recording_manager.is_recording()`

Returns a boolean.

```python
if recording_manager.is_recording():
    print("Recording is running")
```

### `recording_manager.start(format="can")`

Starts a recording. `format` must be `"can"` (`.crtd`) or `"csv"` (`.csv`).
Returns the new status dictionary. Raises `RecordingError` if the file cannot
be created.

```python
from app.services.recording_manager import RecordingError

try:
    status = recording_manager.start("can")
    print(status["filename"])
except RecordingError as error:
    print(f"Could not start: {error}")
```

### `recording_manager.stop(name=None)`

Stops the active recording and returns the final status. Pass a `name` to
rename the finished file; leave it out to keep the timestamp name.

```python
status = recording_manager.stop()
print(status["saved_as"])  # live-2026-12-02T10-00-00-000Z.crtd
```

```python
status = recording_manager.stop("qualifying-run")
print(status["saved_as"])  # qualifying-run.crtd
```

The name is a file name, not a path. A supplied `.crtd` or `.csv` extension is
replaced to match the recording format. Existing files are never overwritten;
the manager adds `-2`, `-3`, and so on. If the name is unsafe, the original
timestamp file is kept and `status["error"]` explains why.

### `recording_manager.record_line(line)`

Writes one line to the active recording. Returns `True` when it wrote the line.

```python
was_written = recording_manager.record_line("2172.562 R29 0000052C 00 00 FF")
```

> **Beginner warning:** Live serial lines are already recorded automatically by
> `data_manager.handle_line()`. Calling `record_line()` yourself would write a
> duplicate. Use this only for a controlled import or test tool.

### `recording_manager.list_recordings()`

Returns recording metadata, newest first.

```python
recordings = recording_manager.list_recordings()
# [
#   {
#     "filename": "live-2026-12-02T10-00-00-000Z.crtd",
#     "format": "can",
#     "size": 4096,
#     "modified": "2026-12-02T10:00:10.000Z",
#   },
# ]
```

### `recording_manager.resolve(filename)`

Returns a safe `Path` for one recording. Raises `ValueError` for a bad name and
`FileNotFoundError` when the file is missing.

```python
try:
    path = recording_manager.resolve("live-2026-12-02T10-00-00-000Z.crtd")
    print(path)
except (ValueError, FileNotFoundError) as error:
    print(f"Not available: {error}")
```

### `recording_manager.delete(filename)`

Deletes a finished recording. Returns `True` if it deleted the file and
`False` if the file was already gone. Raises `RecordingError` for the active
recording.

```python
try:
    deleted = recording_manager.delete("old-recording.crtd")
except RecordingError as error:
    print(f"Could not delete: {error}")
```

---

## Recent raw serial data

### `data_manager.recent_lines(limit=100)`

Returns the most recent serial messages, **oldest first**. Both live serial
lines and replayed lines are included. The buffer holds 500 messages by
default and is cleared when the server restarts.

```python
lines = data_manager.recent_lines(25)
# [
#   {
#     "type": "serial_data",
#     "timestamp": "2026-12-02T10:00:01.000Z",
#     "data": "2172.562 R29 0000052C 00 00 FF",
#   },
# ]
```

```html
<table>
  <thead>
    <tr><th>Received</th><th>Line</th></tr>
  </thead>
  <tbody>
    {% for line in lines %}
      <tr>
        <td>{{ line.timestamp }}</td>
        <td><code>{{ line.data }}</code></td>
      </tr>
    {% endfor %}
  </tbody>
</table>
```

This is the recommended way to show raw serial data on a Python page. It does
not interfere with the live reader.

### `data_manager.handle_line(line, timestamp=None, record=True)`

Processes one line as if it came from the device: it adds the line to the
recent buffer, records it when recording is active, updates the server-side
datastreams, broadcasts it to browsers, and returns the message dictionary.

```python
message = data_manager.handle_line("test line")
print(message["data"])
```

```python
from datetime import UTC, datetime

message = data_manager.handle_line(
    "test line",
    timestamp=datetime(2026, 12, 2, 10, 0, tzinfo=UTC),
    record=False,
)
```

Use `record=False` for synthetic or replayed data so it is not appended to an
active recording. Do not call this in a loop to fake hardware in production;
it is mainly useful for tests and import tools.

---

## Datastream information

A datastream is one field of a raw CSV or CRTD line. `DataManager` feeds every
live and replayed line to `datastream_manager`, which grows the field list to
the widest line it has seen and remembers the latest value for each field. The
browser still receives the original raw `serial_data` messages; datastreams are
an additional server-side view.

```python
from app.services.datastream_manager import datastream_manager
```

### `datastream_manager.status(mode=None)`

Returns the current fields. Omit `mode` for the active mode, or pass `"can"` or
`"csv"` to inspect one mode.

```python
status = datastream_manager.status()
# {
#   "active_mode": "csv",
#   "mode": "csv",
#   "count": 3,
#   "streams": [
#     {
#       "key": "time",
#       "index": 0,
#       "name": "time",
#       "default_name": "time",
#       "custom_name": "",
#       "value": "12.345",
#       "updated_at": "2026-12-02T10:00:00.000Z",
#     },
#     ...
#   ],
# }
```

- `key` is the stable field identifier (`time`, `datapoint 1`, `frame`,
  `can_id`, `byte 1`, ...).
- `name` is the effective name: the custom name, or the default when none is
  configured.
- `value` is the latest raw text for that field. It is `None` when the most
  recent line for this mode was shorter.

```html
<p>Detected fields: {{ datastreams.count }}</p>
<ul>
  {% for stream in datastreams.streams %}
    <li>{{ stream.name }}: {{ stream.value if stream.value is not none else "—" }}</li>
  {% endfor %}
</ul>
```

### `datastream_manager.set_names(mode, names)`

Saves custom names for one mode and returns the updated status. An empty name
restores the default. Names are at most 64 characters and cannot contain
control characters.

```python
from app.services.datastream_manager import DatastreamError

try:
    status = datastream_manager.set_names(
        "csv",
        {
            "time": "Timestamp",
            "datapoint 1": "Pressure",
            "datapoint 2": "",
        },
    )
except (ValueError, DatastreamError) as error:
    print(f"Could not save names: {error}")
```

The names are stored in `data/datastreams.json` and a `datastreams_status`
message is broadcast to connected browsers.

### `datastream_manager.handle_line(line, timestamp=None, mode=None)`

Updates the fields from one raw line and returns the status, or `None` when the
line is not valid CSV/CRTD. `DataManager` calls this for you, so pages normally
do not need it. `mode` can force `"can"` or `"csv"` for imports and tests.

```python
status = datastream_manager.handle_line("12.345, 512, 23.7")
```

### `extract_fields(line, mode=None)`

The parser used by the manager. It returns `(mode, fields)` or `None`.

```python
from app.services.datastream import extract_fields

extract_fields("12.345, 512, 23.7")
# ("csv", ["12.345", "512", "23.7"])

extract_fields("4611.387 R11 36 7D 96")
# ("can", ["4611.387", "R11", "36", "7D", "96"])
```

Default field names follow the browser parsers:

- **CSV:** `time`, `datapoint 1`, `datapoint 2`, ...
- **CAN / CRTD:** `time`, `frame`, `can_id`, `byte 1`, `byte 2`, ... The
  `frame` field is `None` on a line that omits the `R11`/`T29`-style marker.

### `Datastream`

If you need to build one field yourself, import the class. Most pages should
read the manager's status dictionaries instead.

```python
from app.services.datastream import Datastream, make_default_stream

stream = Datastream("csv", 1, "datapoint 1", "datapoint 1")
print(stream.name)       # datapoint 1
stream.set_name("Pressure")
print(stream.name)       # Pressure
stream.update("23.7")
print(stream.snapshot()) # JSON-ready dictionary

frame = make_default_stream("can", 1)
print(frame.name)        # frame
```

---

## Replay information

Replay functions are `async`. Import `replay_manager` and use `await` inside
an `async def` route.

```python
from app.services.replay_manager import ReplayError, replay_manager
```

### `replay_manager.status()`

Returns the current replay state. This one is sync.

```python
status = replay_manager.status()
# {
#   "loaded": True,
#   "filename": "live-2026-12-02T10-00-00-000Z.crtd",
#   "format": "can",
#   "is_playing": False,
#   "current_index": 10,
#   "total_messages": 1000,
#   "playback_speed": 1.0,
#   "completed": False,
#   "duration": 123.45,
#   "current_time": 5.67,
#   "error": None,
# }
```

```html
<p>Loaded: {{ replay.loaded }}</p>
<p>File: {{ replay.filename or "—" }}</p>
<p>Position: {{ replay.current_index }} / {{ replay.total_messages }}</p>
```

### `replay_manager.list_recordings()`

Returns the same list as `recording_manager.list_recordings()`.

```python
recordings = replay_manager.list_recordings()
```

### `replay_manager.resolve(filename)`

Returns a safe `Path` for a replay file. Raises `ValueError` or
`FileNotFoundError`.

```python
path = replay_manager.resolve("live-2026-12-02T10-00-00-000Z.crtd")
```

### `await replay_manager.load(filename)`

Loads a recording and resets the position to zero. Returns the status dict.

```python
status = await replay_manager.load("live-2026-12-02T10-00-00-000Z.crtd")
```

### `await replay_manager.start(speed=1.0)`

Starts or resumes replay. Speed must be between `0.05` and `100`.

```python
status = await replay_manager.start(1.0)
```

### `await replay_manager.pause()`

Pauses at the current position.

```python
status = await replay_manager.pause()
```

### `await replay_manager.stop()`

Stops replay and resets to the beginning.

```python
status = await replay_manager.stop()
```

### `await replay_manager.seek(index)`

Moves the position without emitting a line.

```python
status = await replay_manager.seek(42)
```

### `await replay_manager.step(index)`

Pauses at the index and emits that line through the normal data path. This is
what makes widgets update when you step through a recording.

```python
status = await replay_manager.step(42)
```

### `replay_manager.reset()`

Forgets the loaded recording. Do not call it while replay is running.

```python
if not replay_manager.status()["is_playing"]:
    replay_manager.reset()
```

### `await replay_manager.shutdown()`

Stops replay and clears state without broadcasting. The server calls this on
shutdown; pages normally should not.

```python
await replay_manager.shutdown()
```

### Full async page example

```python
@router.get("/replay-page", response_class=HTMLResponse)
async def replay_page(request: Request) -> HTMLResponse:
    status = replay_manager.status()
    return templates.TemplateResponse(
        request=request,
        name="replay.html",
        context={"replay": status},
    )
```

```python
@router.post("/replay-page/load")
async def load_from_page(filename: str):
    await replay_manager.load(filename)
    return RedirectResponse(url="/replay-page", status_code=303)
```

Add `RedirectResponse` to the FastAPI imports if you use the second example.

---

## Configuration information

### `config_store.list_configs()`

Returns saved dashboard configuration metadata, newest first.

```python
configs = config_store.list_configs()
# [
#   {
#     "name": "pitwall",
#     "filename": "pitwall.json",
#     "size": 2048,
#     "modified": "2026-12-02T10:00:00.000Z",
#   },
# ]
```

### `config_store.load(name)`

Loads one configuration dictionary.

```python
config = config_store.load("pitwall")
print(config["version"])
```

### `config_store.save(name, config)`

Saves a configuration dictionary. The name may contain letters, numbers, dots,
dashes, and underscores. The config must be a JSON object, and `shapes` must be
a list if present.

```python
config_store.save(
    "pitwall",
    {
        "version": "1.0.0",
        "shapes": [],
        "view": {"panX": 0, "panY": 0, "zoom": 1},
    },
)
```

### `config_store.delete(name)`

Deletes a configuration. Returns `True` when it deleted the file and `False`
when it did not exist.

```python
deleted = config_store.delete("old-layout")
```

### `config_store.resolve(name)`

Returns the safe `Path` for a configuration name (the file may not exist yet).

```python
path = config_store.resolve("pitwall")
```

### `normalize_name(name)`

Checks a configuration name and removes a trailing `.json`. Raises
`ValueError` for an unsafe name.

```python
from app.services.config_manager import normalize_name

safe_name = normalize_name("pitwall.json")
# "pitwall"
```

---

## Parsers

The parsers read recording text into Python objects. They are useful for
reports, imports, and validation.

### `parse_recording(content, filename)`

Chooses the parser from the file extension. Supports `.crtd` and `.csv`.

```python
from app.parsers import parse_recording

content = path.read_text(encoding="utf-8")
parsed = parse_recording(content, path.name)

print(parsed.header)
print(len(parsed.messages))
print(parsed.duration)
```

### `parse_crtd(content)`

Parses CRTD/CAN text directly.

```python
from app.parsers import parse_crtd

parsed = parse_crtd(content)
```

### `parse_csv_log(content)`

Parses CSV text directly.

```python
from app.parsers import parse_csv_log

parsed = parse_csv_log(content)
```

### `ParsedRecording` and `ReplayLine`

```python
for message in parsed.messages:
    print(message.timestamp)  # float seconds
    print(message.line)       # original line text
```

A `ParsedRecording` has:

- `header` — the first header line, or `None`.
- `messages` — a list of `ReplayLine` objects.
- `duration` — the timestamp of the last message (`0.0` when empty).

A `ReplayLine` has:

- `timestamp` — float seconds.
- `line` — the original text, preserved exactly.

---

## Broadcast and WebSocket helpers

Most Python pages do not need these. They are useful if you are adding a new
live endpoint or a custom widget.

### `broadcast_manager.broadcast(message)`

Sends a message to every connected browser. It is safe to call from the serial
reader thread.

```python
from app.services.broadcast_manager import manager as broadcast_manager
from app.services.data_manager import make_serial_data_message

broadcast_manager.broadcast(make_serial_data_message("hello from Python"))
```

### `await broadcast_manager.send_personal(message, websocket)`

Sends one message to one WebSocket. This is async and needs a `WebSocket`
object from a WebSocket route.

```python
await broadcast_manager.send_personal(
    {"type": "hello", "message": "just for you"},
    websocket,
)
```

### `broadcast_manager.active_connections`

A set of connected WebSocket objects. Read it; do not modify it directly.

```python
count = len(broadcast_manager.active_connections)
```

### `await broadcast_manager.wait_for_pending()`

Waits for queued broadcasts to finish. Useful in tests and shutdown code.

```python
await broadcast_manager.wait_for_pending()
```

### `broadcast_manager.register(websocket)`

Adds a WebSocket to the broadcast set. The `/ws` route already does this.

```python
broadcast_manager.register(websocket)
```

### `broadcast_manager.unregister(websocket)`

Removes a WebSocket. The `/ws` route already does this.

```python
broadcast_manager.unregister(websocket)
```

### `broadcast_manager.set_loop(loop)`

Tells the manager which event loop to use when broadcasting from a thread. The
server lifespan calls this for you.

```python
import asyncio

broadcast_manager.set_loop(asyncio.get_running_loop())
```

---

## Message builders

These functions create dictionaries in the same shape the React app expects.

```python
from app.services.data_manager import (
    make_serial_data_message,
    make_serial_status_message,
)
from app.services.datastream_manager import make_datastreams_status_message
from app.services.recording_manager import make_recording_status_message
from app.services.replay_manager import make_replay_status_message

data_message = make_serial_data_message("hello")
status_message = make_serial_status_message(
    connected=True,
    port="/dev/ttyUSB0",
    baud_rate=115200,
)
recording_message = make_recording_status_message(recording_manager.status())
replay_message = make_replay_status_message(replay_manager.status())
datastreams_message = make_datastreams_status_message(
    datastream_manager.status()
)
```

The exact message shapes are in [`PROTOCOL.md`](PROTOCOL.md).

---

## Paths and safe file names

### Data directory constants

```python
from app.paths import (
    CONFIGURATIONS_DIR,
    DATA_DIR,
    PROJECT_ROOT,
    RECORDINGS_DIR,
)

print(PROJECT_ROOT)       # project root
print(DATA_DIR)           # data/
print(RECORDINGS_DIR)     # data/recordings/
print(CONFIGURATIONS_DIR) # data/configurations/
```

### `ensure_data_dirs()`

Creates `data/recordings/` and `data/configurations/` if they are missing. The
server lifespan calls this at startup.

```python
from app.paths import ensure_data_dirs

ensure_data_dirs()
```

### `safe_child(directory, name, suffixes)`

Turns a bare file name into a path inside a directory, rejecting `..`,
absolute paths, separators, and unexpected extensions.

```python
from app.paths import RECORDINGS_DIR, safe_child

try:
    path = safe_child(RECORDINGS_DIR, "live.crtd", {".crtd", ".csv"})
except ValueError as error:
    print(f"Unsafe file name: {error}")
```

Use this whenever a page accepts a file name from a form. Do not join paths
yourself.

---

## Part 3 — Fetch information from browser JavaScript

A Python page can be completely server-rendered. If you want part of the page
to refresh without a reload, add a small JavaScript `fetch()` call to the
existing HTTP API.

### The HTTP API from `curl`

Run these from a terminal. They are also a good way to test the server before
writing a page.

```bash
# Health
curl http://127.0.0.1:8000/api/health

# Serial ports and state
curl http://127.0.0.1:8000/api/serial/ports
curl http://127.0.0.1:8000/api/serial/status
curl http://127.0.0.1:8000/api/serial/info
curl 'http://127.0.0.1:8000/api/serial/recent?limit=25'

# Connect and disconnect
curl -X POST http://127.0.0.1:8000/api/serial/connect \
  -H 'Content-Type: application/json' \
  -d '{"port": "/dev/ttyUSB0", "baudrate": 115200, "timeout": 1.0}'
curl -X POST http://127.0.0.1:8000/api/serial/disconnect

# Send text and raw bytes
curl -X POST http://127.0.0.1:8000/api/serial/send \
  -H 'Content-Type: application/json' \
  -d '{"data": "hello\n"}'
curl -X POST http://127.0.0.1:8000/api/serial/send_raw \
  -H 'Content-Type: application/octet-stream' \
  --data-binary $'\x00\x01\x02'

# Recording
curl -X POST http://127.0.0.1:8000/api/recording/start \
  -H 'Content-Type: application/json' \
  -d '{"format": "can"}'
curl -X POST http://127.0.0.1:8000/api/recording/stop
# Or name the finished file:
curl -X POST http://127.0.0.1:8000/api/recording/stop \
  -H 'Content-Type: application/json' \
  -d '{"name": "qualifying-run"}'
curl http://127.0.0.1:8000/api/recording/status
curl http://127.0.0.1:8000/api/recording/list
curl -OJ http://127.0.0.1:8000/api/recording/download/live-example.crtd
curl -X DELETE http://127.0.0.1:8000/api/recording/live-example.crtd

# Replay
curl http://127.0.0.1:8000/api/replay/recordings
curl -X POST http://127.0.0.1:8000/api/replay/load \
  -H 'Content-Type: application/json' \
  -d '{"filename": "live-example.crtd"}'
curl -X POST http://127.0.0.1:8000/api/replay/start \
  -H 'Content-Type: application/json' \
  -d '{"speed": 1.0}'
curl -X POST http://127.0.0.1:8000/api/replay/pause
curl -X POST http://127.0.0.1:8000/api/replay/stop
curl http://127.0.0.1:8000/api/replay/status
curl -X POST http://127.0.0.1:8000/api/replay/seek \
  -H 'Content-Type: application/json' \
  -d '{"index": 42}'
curl -X POST http://127.0.0.1:8000/api/replay/step \
  -H 'Content-Type: application/json' \
  -d '{"index": 42}'

# Configurations
curl http://127.0.0.1:8000/api/config
curl http://127.0.0.1:8000/api/config/pitwall
curl -X POST http://127.0.0.1:8000/api/config \
  -H 'Content-Type: application/json' \
  -d '{"name": "pitwall", "config": {"version": "1.0.0", "shapes": []}}'
curl -X DELETE http://127.0.0.1:8000/api/config/pitwall
```

### `fetch()` from a page

```html
<p>Recent lines: <span id="line-count">…</span></p>

<script>
  async function refreshCount() {
    const response = await fetch("/api/serial/recent?limit=25");
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const lines = await response.json();
    document.getElementById("line-count").textContent = lines.length;
  }

  refreshCount();
  setInterval(refreshCount, 2000);
</script>
```

### Live data with a WebSocket

```html
<pre id="live"></pre>

<script>
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${scheme}://${location.host}/ws`);

  socket.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);
    if (message.type === "serial_data") {
      document.getElementById("live").textContent += message.data + "\n";
    }
  });
</script>
```

The server sends `hello`, `datastreams_status`, `serial_status`,
`recording_status`, and `replay_status` immediately after connecting, then
live updates. See [`PROTOCOL.md`](PROTOCOL.md) for every message type.

---

## Which approach should I use?

| I need… | Use |
|---|---|
| A simple table or report | Python page + direct manager calls |
| A status page that updates every few seconds | Python page + `fetch()` |
| Live lines without a reload | Python page + WebSocket |
| The full interactive widget dashboard | React at `/dashboard` |
| A form that changes hardware state | Python page with a `POST` route, or React |
| A page that many people will use interactively | React |

Python pages are excellent for read-only views. They can also handle forms,
but remember that every visitor can call the same actions unless you add
authentication. See the security section below.

---

## Common mistakes

### “TemplateNotFound”

- The file must be in `backend/app/templates/`.
- The `name=` value must match the file name exactly, including `.html`.
- Restart the backend if you are unsure whether the template directory was
  picked up.

### “NameError: name 'recording_manager' is not defined”

Import the shared object at the top of the file:

```python
from app.services.recording_manager import recording_manager
```

### “RuntimeWarning: coroutine was never awaited”

You called an async replay function without `await`, or your route is not
`async def`. Only `load`, `start`, `pause`, `stop`, `seek`, `step`, and
`shutdown` need `await`; `status()` is sync.

```python
@router.get("/replay-page", response_class=HTMLResponse)
async def replay_page(request: Request) -> HTMLResponse:
    status = replay_manager.status()          # sync
    # await replay_manager.load("file.crtd")  # async
    return templates.TemplateResponse(
        request=request,
        name="replay.html",
        context={"replay": status},
    )
```

### The page hangs or the whole server freezes

Do not use `time.sleep()` in a route. Do not open a second serial port. Do not
run an infinite loop in a page function.

### No serial data appears

- Is the device connected? Check `serial_manager.status()`.
- Is another program holding the port?
- Are you reading `data_manager.recent_lines()` instead of calling `read()`?
- During replay, lines are also added to the recent buffer.

### The page works on `:8000` but not `:5173`

Python pages are served by FastAPI. Open them on the backend port.

---

## Test your page

The project uses `pytest`. A small page test can call the route with a fake
backend value:

```python
from app.main import app
from app.pages import routes as pages
from fastapi.testclient import TestClient

client = TestClient(app)


def test_reports_page(monkeypatch):
    monkeypatch.setattr(
        pages.recording_manager,
        "list_recordings",
        lambda: [
            {
                "filename": "example.crtd",
                "format": "can",
                "size": 10,
                "modified": "2026-12-02T10:00:00Z",
            }
        ],
    )

    response = client.get("/reports")

    assert response.status_code == 200
    assert "example.crtd" in response.text
```

Run it:

```bash
uv run pytest -q
```

See `tests/test_pages.py` for the tests that cover the example page.

---

## Security checklist

This server can send commands to physical hardware. Before exposing a Python
page on a shared network:

- Add authentication before adding write actions.
- Do not accept arbitrary filesystem paths from a form. Use
  `recording_manager.resolve()`, `config_store.resolve()`, or `safe_child()`.
- Escape every value in a template. Do not use `|safe` on device data.
- Keep `127.0.0.1` for local testing. Use `0.0.0.0` only on a trusted local
  network, with a firewall.
- Remember that a Python page runs with the same permissions as the server,
  including access to `data/`. The `/files` page can execute `.py` files under
  `data/` (`POST /files/execute?path=...`) with the server's Python interpreter;
  scripts run with the server's permissions and have a 30-second timeout. Do
  not expose this runner on an untrusted network.

---

## Where to look next

- Example page: `backend/app/pages/routes.py`
- File browser page: `backend/app/pages/routes.py` (`/files`)
- Datastream model and manager: `backend/app/services/datastream.py` and
  `backend/app/services/datastream_manager.py`
- Base layout: `backend/app/templates/base.html`
- Example template: `backend/app/templates/example.html`
- File browser template: `backend/app/templates/files.html`
- API and WebSocket shapes: [`PROTOCOL.md`](PROTOCOL.md)
- Adding a new API route: [`API_GUIDE.md`](API_GUIDE.md)
- FastAPI templates: <https://fastapi.tiangolo.com/advanced/templates/>
- Jinja template syntax: <https://jinja.palletsprojects.com/en/stable/templates/>
