# GCGUI Web Server — Beginner-Friendly TODO

This is the working plan for rebuilding **GCGUI as a web application**.

The goal is to keep the useful parts of the existing GCGUI project, replace
its Electron desktop-only backend with a Python server, and let other devices
connect through Wi-Fi, a LAN, or a phone hotspot.

You do **not** need to understand every item before starting. Work from top to
bottom. Each task explains what it means, why it exists, and what “done” looks
like.

## Start here (no experience needed)

This section is for someone who knows a little Python but has not run a web
project before. Follow it slowly; nothing here is a race.

### What the words mean

| Word | Plain meaning |
|---|---|
| **Terminal** | The black or white text window where you type commands. |
| **Command** | A line of text you paste into the terminal and run with Enter. |
| **Repository** | This project folder on your computer. |
| **Backend** | The Python program that talks to the serial device. |
| **Frontend** | The web page you open in a browser. |
| **Server** | The backend running and waiting for browser requests. |
| **Serial port** | The cable connection to the Arduino/CAN device. |
| **Endpoint** | A URL the server answers, such as `/api/health`. |
| **Route** | A Python function that answers one URL. |
| **Template** | An HTML file with placeholders that Python fills in. |
| **Jinja2** | The small template language used inside those HTML files. |
| **WebSocket** | A live connection that lets the server push new lines to the page. |
| **Recording** | A saved file of incoming serial lines. |
| **Replay** | Playing a recording back through the same live data path. |
| **Test** | An automatic check that the code still behaves correctly. |

### One-time setup

Open a terminal in this project folder. Run these commands one at a time and
wait for each one to finish:

```bash
uv sync
pnpm -C frontend install
```

If `uv` or `pnpm` is missing, install them first (links are at the bottom of
this file). You do not need to install anything else.

### Start the app

Run this command:

```bash
pnpm -C frontend build
uv run uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

Leave that terminal open. It is running the server. Now open a browser and go
to:

```text
http://127.0.0.1:8000
```

You should see the “GCGUI Web” page with server-status cards. If you do, the
setup works. To stop the server, click the terminal and press `Ctrl+C`.

### Check your work after code changes

Run these four commands from the project folder:

```bash
uv run pytest -q
uv run ruff check .
pnpm -C frontend lint
pnpm -C frontend build
```

All four should finish without errors. Warnings are okay while we migrate old
widget code, but errors are not.

### How to read this file

- `[x]` means the task is finished.
- `[ ]` means the task is still waiting.
- “Done when” tells you exactly what to check before marking a box.
- If a section feels confusing, read the table above again. You do not need to
  understand the whole project before doing one small task.

## Current status (2026-12-02)

The live → record → replay workflow and the full dashboard work in code,
automated tests, and local smoke tests. Real hardware and multi-browser
testing are still required.

The original Electron widgets are now ported: Number, Bitfield, Discharge
Calc, Line Plot, Raw Serial, Browser, CAN Interpreter, Radio, Send, Key Send,
and Key Button. The dashboard at `/dashboard` includes the palette, drag and
resize, pan and zoom, layout lock, properties editing, configuration save/load,
and the full-history replay graph.

Python-rendered pages are also supported. The example at `/example` shows how
to read recording status and recent raw serial data directly from backend
services. The read-only `/files` page browses and downloads files under
`data/`.

**Working now**

- FastAPI server, health check, serial manager/routes, and background reader.
- Shared `DataManager`, `ConnectionManager`, `/ws`, and status messages.
- Recording via `RecordingManager`, with compatible `.crtd`/`.csv` files,
  listing, download, deletion, and optional naming when a recording stops.
- CRTD/CSV parsers, `ReplayManager`, and replay routes including `step`.
- `ConfigStore` and `/api/config` routes.
- Full React dashboard at `/dashboard`, plus the status homepage at `/`.
- Browser-side CAN/CRTD and CSV parsers fed by the WebSocket.
- Recent-line buffer and `GET /api/serial/recent` for pages and scripts.
- Python/Jinja2 example page at `/example`, read-only file browser at
  `/files`, and a complete beginner guide in
  [`docs/PYTHON_PAGES.md`](docs/PYTHON_PAGES.md).
- 141 backend tests, ruff, frontend lint/build, and Chromium smoke tests for
  the dashboard and replay.

**Next up**

1. Plug in a real serial device and run the checklist in section 10.1.
2. Open two browsers and verify section 10.2.
3. Add authentication and access control before using it on a shared network
   (11.4).
4. Decide whether any new pages should be Python-rendered or React-rendered;
   see section 14.

## 2. Get a tiny server running before doing complicated things

### [x] 2.1 Make the first FastAPI app

Create `backend/app/main.py` with a tiny app that has a health-check URL.

A **health check** is a simple URL that says “the server is alive.” It lets us test the server before serial hardware is involved.

Example:

```python
from fastapi import FastAPI

app = FastAPI(title="GCGUI Web Server")


@app.get("/api/health")
async def health():
    return {"status": "ok"}
```

### [x] 2.2 Start the server

From the project root:

```bash
uv run uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

Open these addresses on the same computer:

- `http://127.0.0.1:8000/api/health` — should show `{"status":"ok"}`.
- `http://127.0.0.1:8000/docs` — interactive API documentation generated by FastAPI.

Stop the server with `Ctrl+C` in the terminal.

**Done when:** Both URLs load without an error.

> Keep `127.0.0.1` for initial development. Later, when you intentionally want other devices to connect, bind to `0.0.0.0` and configure the firewall. Do not expose serial-control endpoints to an untrusted network.

---

## 3. Rebuild the serial connection in Python

This is the first major hardware task. The original `electron/main.js` is the behavioral reference.

### [x] 3.1 Understand what serial communication does

The server needs to:
1. List serial devices connected to the server computer.
2. Open exactly one selected device at the chosen baud rate.
3. Read incoming data continuously.
4. Send data when the user requests it.
5. Close the connection cleanly.
6. Report connection errors and status changes.

A **baud rate** is the communication speed setting. The original GCGUI defaults to `115200`, but the new version should let the user select a value.

### [x] 3.2 Implement `hardware/serial_manager.py`

Create a `SerialManager` class. It should be the only part of the backend that directly opens the physical serial port.

Suggested responsibilities:

- `list_ports()` — return available port details.
- `connect(port, baud_rate)` — open the selected port.
- `disconnect()` — close it.
- `send(data)` — transmit data.
- A background reader — collect incoming lines and pass them to the data manager.
- Connection state — report whether the port is connected and any error.

**Important beginner warning:** Serial ports are usually exclusive. If the Arduino IDE's Serial Monitor or another program already has the port open, GCGUI may not be able to open it. Close other serial-monitor programs before testing.

### [x] 3.3 Handle disconnects and reconnects safely

The old Electron code contains careful logic to avoid opening a port twice or trying to reconnect before the previous connection has fully closed.

Recreate the behavior, not the Electron-specific implementation.

Test these cases:

- [ ] Connect to a real device.
- [ ] Disconnect normally.
- [ ] Unplug the USB cable while connected.
- [ ] Try connecting to a port that is already in use.
- [ ] Select a different port.
- [ ] Change the baud rate and reconnect.
- [ ] Click connect twice quickly.
- [ ] Shut down the server while connected.

**Done when:** The server does not leave a port stuck open and reports errors clearly.

### [x] 3.4 Add serial API routes

Implement the serial routes in `api/routes/serial.py`.

Initial API design:

| Method | URL | Purpose |
|---|---|---|
| `GET` | `/api/serial/ports` | List available serial ports. |
| `GET` | `/api/serial/status` | Get current connection status. |
| `GET` | `/api/serial/info` | Get port, baud rate, and last error. |
| `GET` | `/api/serial/recent` | Get recent raw lines (newest last). |
| `POST` | `/api/serial/connect` | Connect to a selected port. |
| `POST` | `/api/serial/disconnect` | Disconnect. |
| `POST` | `/api/serial/send` | Send data to the device. |

The request body for connect should contain a port name and baud rate. Validate it rather than accepting arbitrary input.

**Done when:** You can test these operations using `http://127.0.0.1:8000/docs`, without the React interface.

---

## 4. Establish one consistent data path

### [x] 4.1 Create `services/data_manager.py`

This module receives incoming serial lines and decides what should happen to them.

For the first version, keep it simple:

1. Receive a line from the serial manager.
2. Preserve the raw line.
3. Send it to the recording manager if recording is active.
4. Send it to connected browser clients.
5. Later, add parsing and structured data events.

Do not make every widget read from the serial port directly. The serial manager should have one reader, and the data manager should distribute the result.

### [x] 4.2 Define message formats

Choose a consistent JSON message shape for WebSocket communication. For example:

```json
{
  "type": "serial_data",
  "timestamp": "2026-01-01T12:00:00Z",
  "data": "2172.562 R29 0000052C 00 00 FF FF FF FF FF FF"
}
```

This is an example of the new network message envelope, not a replacement for the original CRTD line format.

Also define status messages, such as:

```json
{
  "type": "serial_status",
  "connected": true,
  "port": "/dev/ttyUSB0",
  "baud_rate": 115200
}
```

Write down the message shapes in one place and keep them stable. The React frontend and Python backend both depend on them.

### [x] 4.3 Implement `services/broadcast_manager.py`

This module keeps track of connected WebSocket clients and sends them updates.

It should:

- Add a client when it connects.
- Remove a client when it disconnects.
- Broadcast serial data and status updates.
- Handle a client that disconnects unexpectedly.
- Avoid letting one slow browser block serial reading or recording.

For the first version, an in-memory list of connected clients is acceptable because the app will run as one server process. More advanced multi-server broadcasting is not needed yet.

### [x] 4.4 Implement `api/websocket.py`

Create `/ws` as the WebSocket endpoint.

The browser should receive:
- Serial data.
- Serial connection status.
- Recording status.
- Replay status.
- Later, parsed CAN/CSV data.

The browser may also send commands over the socket, but use HTTP POST routes for important actions at first. Keep the protocol easy to debug.

**Done when:** A simple browser or test script can connect to `/ws` and receive a test message.

---

## 5. Preserve the existing React frontend

### [x] 5.1 Bring over the existing frontend

The existing GCGUI uses React and Vite. The new application still uses React
and Vite; Electron is not required for those.

The old source lives in the root `src/` folder. It is a **reference copy**, not
part of the running app. The running app lives in `frontend/src/`.

All widgets and helpers that are needed at runtime now live in
`frontend/src/`:

- The full dashboard page (`pages/Dashboard.jsx`).
- Every old visual widget, including the Browser and Radio widgets.
- The palette, layout editor, properties editor, and full-history graph.
- The CAN/CRTD and CSV parser providers.
- The dashboard stylesheet (`Dashboard.css`) and widget-specific CSS.
- Math, configuration, parser, and formatting helpers in `utils/`.

The old `src/` copy is kept only as a migration reference and can be deleted
once nobody needs to compare against it.

**Done when:** Every widget you want to keep lives in `frontend/src/`, has no
`window.electronAPI` calls, and appears on the page. ✅ This is now true.

### [x] 5.2 Keep the widgets whenever possible

The existing widgets are mostly frontend code. They do not need to know how
the serial cable works; they receive data from the shared parser providers.

Migration checklist:

- [x] `SendWidget.jsx`
- [x] `KeySendWidget.jsx`
- [x] `KeyButtonWidget.jsx`
- [x] `RawSerialWidget` (the new TypeScript version in `frontend/src/`)
- [x] `NumberWidget.jsx`
- [x] `BitfieldWidget.jsx`
- [x] `DischargeCalcWidget.jsx`
- [x] `LinePlotWidget.jsx`
- [x] `FullHistoryGraph.jsx`
- [x] `BrowserWidget.jsx`
- [x] `RadioWidget.jsx`
- [x] `Palette.jsx`
- [x] `Editor.jsx`
- [x] `ControlBar.jsx` (adapted for web recording, replay, and data source)

All of these are available on the dashboard at `/dashboard`. The status
homepage keeps the simpler Serial, Recording, and Replay panels.

**Done when:** The useful widgets from the old app are visible and update from
live or replayed data. ✅ This is now true.

### [x] 5.3 Replace `window.electronAPI`

The original `electron/preload.js` created `window.electronAPI` with functions
such as `getSerialPorts`, `connectSerialPort`, `onSerialData`,
`sendSerialData`, and `onReplayStatus`. That bridge does not exist in a normal
browser, so the web version uses two new service files:

```text
frontend/src/services/
    api.ts        # HTTP requests to FastAPI
    websocket.ts  # live /ws connection
```

The migrated pieces now use:

| Old Electron call | New browser replacement |
|---|---|
| `getSerialPorts` | `api.serial.getPorts()` |
| `connectSerialPort` | `api.serial.connect(...)` |
| `disconnectSerialPort` | `api.serial.disconnect()` |
| `sendSerialData` | `api.serial.send(...)` |
| `onSerialData` | `websocket.onSerialData(...)` |
| `onSerialConnectionStatus` | `websocket.onSerialStatus(...)` or `useSerialConnection()` |
| `onReplayStatus` | `websocket.onReplayStatus(...)` |
| `startLiveRecording` / `stopLiveRecording` | `api.recording.start(...)` / `api.recording.stop()` |

The old copies still in root `src/` are only there as a reference. The running
frontend no longer loads `window.electronAPI`.

**Done when:** The frontend loads without Electron and shows server connection
status. ✅ This is now true.

---

## 6. Decide where parsing happens

The old project already has useful JavaScript parsing code. Do not rewrite it just because the backend is changing languages.

### [x] 6.1 Start by preserving the JavaScript parsers

Done. Python reads the serial lines and broadcasts them; the browser-side
JavaScript parsers interpret them for the widgets.

The migrated files are:

- `frontend/src/components/parsers/canproc.jsx`
- `frontend/src/components/parsers/csvproc.jsx`

Their data listeners now use `websocket.onSerialData(...)` and
`websocket.onSerialStatus(...)` instead of `window.electronAPI`. Both live
serial lines and server-side replay lines arrive through the same WebSocket
message, so the parsers do not need two code paths.

The small “Parsed data” card on the main page uses both parsers. If it shows
values while you replay a recording, the parser migration is working.

### [x] 6.2 Add Python parsers only if there is a reason

If you later need parsing to happen once on the server and be shared identically by every browser, port the parser logic to:

- `backend/app/parsers/can_parser.py`
- `backend/app/parsers/csv_parser.py`
- `backend/app/parsers/crtd_parser.py`

Do not maintain two competing parser implementations indefinitely. If you port one, add tests comparing its output against known examples from the old project.

### [x] 6.3 Test both supported data formats

The original README documents two serial data modes:

**CRTD / CAN-like text lines:**

```text
2172.562 R29 0000052C 00 00 FF FF FF FF FF FF
```

**CSV lines:**

```csv
timestamp,datapt1,datapt2
0.00,-11.73,-10.20
0.11,-11.73,-11.73
```

Test real example files and known-good samples. Do not assume every serial device sends exactly the same format.

---

## 7. Recording: save data on the server

### [x] 7.1 Implement `services/recording_manager.py`

The original GCGUI records incoming serial lines to files in the user's Documents folder under `gcgui-recordings`.

The original recording code:
- Uses `.csv` for CSV recordings.
- Uses `.crtd` for CAN/CRTD recordings.
- Adds a comment/header line identifying the live capture and its time.
- Writes incoming lines to the active recording.
- Stops and closes the file when recording ends or the protocol changes.

The new server should save recordings under:

```text
data/recordings/
```

The browser should ask the server to start or stop recording. The server should perform the actual file writing.

### [x] 7.2 Preserve compatibility with old recordings

Do not casually change:
- File extensions.
- Header lines.
- Timestamp representation.
- Line contents.
- Line ordering.

The old replay code may depend on these details.

### [x] 7.3 Add recording routes

Suggested routes:

| Method | URL | Purpose |
|---|---|---|
| `POST` | `/api/recording/start` | Start recording in `can` or `csv` mode. |
| `POST` | `/api/recording/stop` | Stop the active recording; optional `name` renames it. |
| `GET` | `/api/recording/status` | Report whether recording is active and the file name. |
| `GET` | `/api/recording/list` | List recordings available to the user. |

**Done when:** You can record a short session, stop it, and open the output file to verify its contents.

---

## 8. Replay: play saved recordings

### [x] 8.1 Understand replay

Replay means the server reads a saved recording line by line and emits the lines at approximately the same timing as the original data.

The original Electron bridge supports:
- Load a CRTD file.
- Start replay at a selected speed.
- Pause replay.
- Stop replay.
- Get replay status.
- Seek to a selected index.

The new app should preserve these capabilities.

### [x] 8.2 Implement `parsers/crtd_parser.py` and `services/replay_manager.py`

First inspect the original `src/utils/crtdParser.js` and the replay logic in `electron/main.js`.

Preserve the original file interpretation. The new replay manager should:
- Load a selected recording.
- Track the current position.
- Play at a chosen speed.
- Pause and resume.
- Stop and reset.
- Seek to a position.
- Broadcast replay status and replayed data to browsers.

### [x] 8.3 Add replay API routes

Suggested routes:

| Method | URL | Purpose |
|---|---|---|
| `POST` | `/api/replay/load` | Load a recording already stored on the server. |
| `POST` | `/api/replay/start` | Start or resume replay. |
| `POST` | `/api/replay/pause` | Pause. |
| `POST` | `/api/replay/stop` | Stop. |
| `GET` | `/api/replay/status` | Get current replay state. |
| `POST` | `/api/replay/seek` | Move to a selected position. |
| `POST` | `/api/replay/step` | Pause at a position and emit that line. |

**Security note:** Do not let a browser submit an arbitrary filesystem path and make the server open it. The server should accept a recording ID or a file selected from its own recordings directory.

**Done when:** A saved recording can be replayed and the existing widgets update as if the data were arriving live.

---

## 9. Configurations and dashboard layouts

### [x] 9.1 Preserve the existing configuration format

A **dashboard configuration** is a JSON file that remembers which widgets are
on the page, where they sit, and how big they are. It does not contain serial
data; it only describes the layout.

The old examples are in `src/assets/examples/` (`simple_pitwall.json`,
`test-config.json`, and others). New files are saved under
`data/configurations/`.

The dashboard now supports load, save, and delete. It keeps the old JSON shape:
`version`, `shapes`, and `view` (`panX`, `panY`, `zoom`). Old example layouts
can be loaded, edited, and saved again. The browser sends only a configuration
name to `/api/config`, never a filesystem path.

**Done when:** An existing example layout can be loaded, edited, saved, and
loaded again from the browser. ✅ This is now true.

### [x] 9.2 Decide where configurations live

For the first version, save server-managed configurations under:

```text
data/configurations/
```

Possible routes:

| Method | URL | Purpose |
|---|---|---|
| `GET` | `/api/config` | List or load configurations. |
| `POST` | `/api/config` | Save a configuration. |
| `DELETE` | `/api/config/{id}` | Delete a configuration. |

Validate configuration JSON before saving it. Do not allow a submitted file name to write outside the configuration directory.

**Done when:** An existing example layout can be loaded, edited, saved, and loaded again.

---

## 10. Connect everything and test multiple browsers

### [ ] 10.1 Make a complete local test

Before trying Wi-Fi, make sure the app works on the same computer. This test
does not need a second device, but it does need either a serial device or a
saved recording.

**If you have a serial device**

1. Plug the device into the server computer.
2. Start the server using the commands in “Start here”.
3. Open <http://127.0.0.1:8000>.
4. In the **Serial port** panel, pick the port and baud rate, then click
   **Connect**.
5. Watch the **Raw Serial Data** box. New lines should appear.
6. Type a short message in the **Send** box and press Enter. The device should
   receive it. Other browsers should show any reply in the raw feed.
7. In the **Recording** panel, choose CAN or CSV and click **Start**.
8. Wait a few seconds, then click **Stop**.
9. Find the new file in the list and click **Download** if you want to inspect
   it.
10. In the **Replay** panel, choose that file, click **Load**, then **Play**.
11. The **Raw Serial Data** box and the **Parsed data** box should update even
    though the replay is not using the physical cable.

**If you do not have a serial device**

1. Put a sample `.crtd` or `.csv` file in `data/recordings/` (or record one
   earlier from a device).
2. Start the server and open the page.
3. Use the **Replay** panel to load and play that file.
4. Confirm the raw feed and parsed-data preview update.

**Done when:** Every step above either works or has a clear error message that
tells you what to fix.

### [ ] 10.2 Test more than one browser

Open the same web application in two browser windows (they can be on the same
computer). Start one recording, then check each box:

- [ ] Both windows show the same raw serial lines.
- [ ] Closing one window does not stop the server or recording.
- [ ] A slow or closed window does not block the other window.
- [ ] The server still has only one physical serial connection.
- [ ] Starting replay in one window updates the other window too.

Then decide who is allowed to control hardware. This matters before letting
other people connect.

**Done when:** Two browsers can watch the same session without interfering
with each other.

---

## 11. Make it accessible over Wi-Fi / hotspot

### [ ] 11.1 Bind the server to the network

For local-only development, use `127.0.0.1`.

When you are ready for another device to connect, run:

```bash
uv run uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

`0.0.0.0` means the server listens on available network interfaces. It does **not** mean that the website is automatically public on the internet.

### [ ] 11.2 Find the server computer's local IP address

On Linux:

```bash
hostname -I
```

Use the relevant Wi-Fi or hotspot address, then open this from the other device:

```text
http://SERVER-IP:8000
```

For example, if the server computer's address is `192.168.1.25`, open `http://192.168.1.25:8000`.

### [ ] 11.3 Configure the firewall

Allow incoming connections to TCP port `8000` only on the network you intend to use. The exact command depends on your Linux firewall (for example, firewalld or ufw).

Do not turn off the firewall entirely just to make the app work.

### [ ] 11.4 Add access control before sharing

**Access control** means deciding who can look and who can change things. This
application can send commands to physical hardware, so do not skip this step
before letting other people connect.

A safe first version:

1. Give the server one shared password or access code (an environment variable
   such as `GCGUI_ACCESS_CODE` is enough for a first pass).
2. Add a simple login box in the browser. Store the code in memory, not in the
   URL.
3. Protect every route that changes something:
   - connect/disconnect serial,
   - send data,
   - start/stop recording,
   - replay controls,
   - save/delete configurations.
4. Leave read-only routes open only if you are comfortable with everyone on
   the network seeing the data.
5. Test from a second browser: a viewer should be able to watch but not send.
6. Avoid exposing the server directly to the public internet. Use the local
   Wi-Fi or hotspot only.

**Done when:** A phone connected to the same Wi-Fi or hotspot can open the app,
view data, and only perform actions it is allowed to perform.

---

## 12. Quality checks and finish work

### [x] 12.1 Add tests

Start with tests for the parts that can be tested without hardware:

- Parser tests using sample CRTD and CSV lines.
- Recording format tests.
- Replay timing/state tests.
- API tests for invalid requests.
- WebSocket connection/disconnection tests.
- Configuration validation tests.

Use a fake serial device or mocked serial manager for most automated tests. You should not need to plug in hardware every time you run the test suite.

### [x] 12.2 Add logging and useful errors

The server should explain problems in plain language:
- Serial port not found.
- Port already in use.
- Device disconnected.
- Invalid baud rate.
- Unsupported recording format.
- Recording could not be written.
- Replay file not found.
- Browser disconnected.

Avoid silently swallowing errors.

### [x] 12.3 Make startup simple

Eventually, provide one documented command to start the backend and one documented command to start the frontend in development.

Do not worry about a one-click installer until the app itself works.

---

## 13. Suggested milestones

Do **not** try to complete all sections at once. Finish one milestone, test it,
then start the next one.

### Milestone 1 — the first connection

- [x] FastAPI server starts.
- [x] `/api/health` works.
- [x] Server lists serial ports.
- [x] Server connects to one serial device.
- [x] Server reads incoming lines.
- [x] One browser connects to `/ws`.
- [x] Browser displays incoming raw serial lines.

Once that works, you have proven the most important new idea: **Python can
read the hardware and send its data to a web browser over the network.**

### Milestone 2 — record and replay

- [x] Save incoming lines on the server.
- [x] List and download recordings from the browser.
- [x] Load a recording and replay it.
- [x] Update browsers while replaying.

### Milestone 3 — bring the old widgets back

- [x] Send, Key Send, and Key Button widgets.
- [x] CAN/CRTD and CSV parsers running in the browser.
- [x] Number, bitfield, plot, browser, and radio widgets.
- [x] The layout editor, palette, and saved dashboard configurations.

### Milestone 4 — share it safely

- [ ] Test with real hardware and two browsers.
- [ ] Use it over Wi-Fi or a phone hotspot.
- [ ] Add a login/access code and read-only viewers.

---

## 14. Python-rendered pages (optional)

React is still the right choice for the interactive dashboard. Python pages
are a good fit for simple reports, tables, settings forms, recording browsers,
and diagnostics where server-side data is enough.

### [x] 14.1 Add Python page support

FastAPI already serves the React app. We added a normal FastAPI router and
Jinja2 templates before the static mount, so Python pages and React pages can
coexist:

- Routes: `backend/app/pages/routes.py`
- Templates: `backend/app/templates/`
- Example URL: <http://127.0.0.1:8000/example>

### [x] 14.2 Add an example page

The example page contains lorem ipsum, a live recording-status card, a serial
connection card, a recent raw-serial-data table, and a small live WebSocket
feed.

It demonstrates two kinds of reads:

1. `recording_manager.status()` — a direct backend function call.
2. `get_raw_serial_data(25)` — a helper that returns recent raw lines from
   `data_manager.recent_lines()`.

### [x] 14.3 Document every call

[`docs/PYTHON_PAGES.md`](docs/PYTHON_PAGES.md) now contains:

- a step-by-step “create your first page” procedure,
- a step-by-step “fetch information” procedure,
- a code snippet for every serial, recording, replay, configuration, parser,
  broadcast, path, HTTP, and WebSocket call,
- common mistakes and testing advice.

**Done when:** A beginner can add `/reports`, read backend data, and open the
page without touching React. ✅ This is now true for the example page.

### [x] 14.4 Add a read-only file browser

The `/files` page lists folders and files under `data/`, supports breadcrumb
navigation, and downloads files with `FileResponse`. It refuses absolute paths,
`..`, backslashes, and symlinks that escape the data root. The dashboard links
to it in a new tab.

---

## Helpful resources

These are links to documentation, not things you need to read all at once. Start with the first two.

1. **FastAPI tutorial** — how to build the Python web server and API: https://fastapi.tiangolo.com/tutorial/
2. **FastAPI WebSockets** — how the server sends live data to browser clients: https://fastapi.tiangolo.com/advanced/websockets/
3. **pySerial documentation** — how Python lists, opens, reads, and writes serial ports: https://pyserial.readthedocs.io/
4. **uv documentation** — how to create the Python project and manage dependencies: https://docs.astral.sh/uv/
5. **React documentation** — how the frontend components and state work: https://react.dev/learn
6. **Vite guide** — how to run and build the React frontend: https://vite.dev/guide/
7. **pytest getting started** — how to run automated tests: https://docs.pytest.org/en/stable/getting-started.html

---

## Notes / decisions to make later

Use this section to record decisions rather than trying to solve everything now.

- Where will the server usually run? (Laptop, dedicated computer, Raspberry Pi, etc.)
- Which operating systems must the server support?
- Which serial adapters and baud rates need to be supported?
- Should every browser be allowed to send serial commands?
- Should dashboard layouts be shared by everyone or saved separately per browser/user?
- Should recordings be downloadable from the browser?
- Should the app support more than one physical serial device in the future?
