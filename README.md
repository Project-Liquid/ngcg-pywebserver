# GCGUI Web

A web rebuild of [Project-Liquid/gcgui](https://github.com/Project-Liquid/gcgui).

One Python server owns the physical serial port, records and replays data, and
broadcasts every incoming line to React browsers over a WebSocket. Phones,
laptops, and tablets on the same network can watch the same live session; only
the server computer touches the hardware.

> **Status:** The core workflow and the full dashboard work end to end:
> connect to a serial port, read lines, record them, load a recording, replay
> it, and display the data in a browser. The original widget grid, palette,
> layout editor, and configuration save/load are available at `/dashboard`.
> Simple Python-rendered pages can live beside the React app; see
> [`docs/PYTHON_PAGES.md`](docs/PYTHON_PAGES.md). See
> [What works](#what-works).

## What works

- Serial port discovery, connect, disconnect, send, and a background reader.
- One shared data path: serial → recording → WebSocket broadcast.
- Live browser updates over `/ws`, including serial, recording, and replay
  status.
- GCGUI-compatible `.crtd` and `.csv` recordings under `data/recordings/`.
- Recording names can be chosen when stopping; blank names keep the timestamp
  name used by the original application.
- Recording download and deletion from the browser.
- A read-only file browser at `/files` for downloading recordings,
  configurations, and other files under `data/`.
- Server-side replay with load, play, pause, stop, seek, step, and speed
  control.
- Dashboard configuration storage under `data/configurations/`.
- The full React dashboard at `/dashboard`: all original widgets, palette,
  drag/resize, pan/zoom, layout lock, properties editing, keyboard shortcuts,
  and configuration save/load.
- A Python-rendered example page at `/example` that reads recording status and
  recent raw serial data directly from backend services.
- A small recent-line buffer plus `GET /api/serial/recent`, so HTML pages and
  scripts can read raw data without opening the WebSocket.
- A homepage QR code and network URL for opening the same page on a phone,
  tablet, or another computer on the LAN.
- Browser-side CAN/CRTD and CSV parsers fed by live and replayed WebSocket
  data.
- Server-side `Datastream` objects that auto-detect CSV columns or CRTD fields
  and can be renamed from the homepage at `/`.
- Optional single-server deployment: FastAPI serves both the built React app
  and the Python pages.

## Still to do

- Authentication or read-only viewer accounts.
- Real-hardware testing across adapters and a multi-browser soak test.
- The Browser widget uses an iframe, so sites that block embedding with
  `X-Frame-Options` or CSP cannot be displayed (Electron's `<webview>` could).

## Architecture

```text
Arduino / CAN adapter / serial device
                 |
                 v
        Python server (FastAPI)
        - SerialManager (one physical port)
        - DataManager (one distribution point)
        - DatastreamManager -> auto-detected CSV/CRTD fields
        - RecordingManager -> data/recordings/
        - ReplayManager -> same live data path
        - ConnectionManager -> WebSocket clients
        - Jinja2 pages -> server-rendered HTML
                 |
              Network
                 |
   +-------------+-------------+-------------+
   |             |             |             |
 Phone         Laptop        Tablet       Python page
        React dashboard in a browser      in a browser
```

The serial port is exclusive. Close the Arduino IDE Serial Monitor or any
other program holding the port before connecting GCGUI.

## Quick start (one server)

### Requirements

- Python 3.12 or newer.
- [uv](https://docs.astral.sh/uv/).
- Node.js 20 or newer and [pnpm](https://pnpm.io/) (frontend only).
- [just](https://github.com/casey/just) (optional; provides the shortcuts in the
  `justfile`).
- Git (recommended).

### Build and run

From the project root, the `justfile` wraps the common commands. The default
recipe builds the frontend and starts the server:

```bash
just
```

| Command | What it does |
|---|---|
| `just` | Run `just build`, then `just run`. |
| `just build` | `uv sync`, `pnpm -C frontend install`, then `pnpm -C frontend build`. |
| `just run` | Serve on `127.0.0.1:8000` without auto-reload. |
| `just host` | Serve on `0.0.0.0:8000` for LAN or Tailscale access. |
| `just test` | Run all four checks: pytest, ruff, frontend lint, frontend build. |
| `just firewall-linux` | Trust `tailscale0` in firewalld and reload (firewalld only). |

Run `just --list` to see the recipes. The equivalent commands without `just`:

```bash
uv sync
pnpm -C frontend install
pnpm -C frontend build
uv run uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000> for the status homepage,
<http://127.0.0.1:8000/dashboard> for the full dashboard, and
<http://127.0.0.1:8000/example> for the Python-rendered example page.
Interactive API documentation is at <http://127.0.0.1:8000/docs>.

To open the app from another device on the same network, bind the server to
the network interface and allow the port through the firewall (`just host` is
the shortcut):

```bash
uv run uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

The homepage then shows a QR code and the LAN URL to scan or type on the other
device. `--host 127.0.0.1` only accepts connections from the server itself.

The server serves `frontend/dist/` only if it exists when the server starts.
After rebuilding the frontend, restart the server.

### Development mode

Run the backend with auto-reload in one terminal:

```bash
uv run uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

`just run` serves the current build without `--reload`, so use the command
above while editing backend code.

Run the Vite dev server in another:

```bash
pnpm -C frontend dev
```

Open the URL Vite prints (normally <http://127.0.0.1:5173>). Vite proxies
`/api` and `/ws` to FastAPI, so no CORS configuration is needed.

Python-rendered pages are served by FastAPI, not by Vite. During development,
open them directly on the backend, for example
<http://127.0.0.1:8000/example>. If you open `/example` on the Vite port, Vite
may serve the React app instead.

## Data directory

Runtime files are written under `data/` in the project root:

```text
data/
├── recordings/       # .crtd and .csv captures
├── configurations/   # dashboard JSON files
└── datastreams.json  # saved CSV/CRTD field names
```

`data/` is ignored by Git. To use a different location, set
`GCGUI_DATA_DIR` before starting the server:

```bash
GCGUI_DATA_DIR=/srv/gcgui-data uv run uvicorn app.main:app --app-dir backend
```

## Datastreams

Every field of an incoming CSV or CRTD line is mirrored into a server-side
`Datastream`. The number of streams grows automatically to the widest line seen
in each mode:

- **CSV:** `time`, `datapoint 1`, `datapoint 2`, ...
- **CAN / CRTD:** `time`, `frame`, `can_id`, `byte 1`, `byte 2`, ...

Open the homepage at `/` to rename them. Blank names use the defaults, and
saved names are stored in `data/datastreams.json`. The dashboard and raw serial
widgets still receive the original `serial_data` messages and parse them in the
browser, so nothing else changes when you rename a datastream. See
[`docs/PROTOCOL.md`](docs/PROTOCOL.md) for the HTTP and WebSocket shapes.

## HTTP API

| Method | URL | Purpose |
|---|---|---|
| `GET` | `/api/health` | Server health check. |
| `GET` | `/api/network/info` | LAN URLs for other devices and the homepage QR code. |
| `GET` | `/api/serial/ports` | List serial device names. |
| `GET` | `/api/serial/status` | `true` when a port is open. |
| `GET` | `/api/serial/info` | Connected state, port, baud rate, last error. |
| `GET` | `/api/serial/recent` | Recent raw lines, newest last: `?limit=50`. |
| `POST` | `/api/serial/connect` | Connect: `{"port": "...", "baudrate": 115200}`. |
| `POST` | `/api/serial/disconnect` | Close the serial port. |
| `POST` | `/api/serial/send` | Send ASCII text: `{"data": "..."}`. |
| `POST` | `/api/serial/send_raw` | Send raw bytes (`application/octet-stream`). |
| `POST` | `/api/recording/start` | Start: `{"format": "can"}` or `"csv"`. |
| `POST` | `/api/recording/stop` | Stop and close the active recording. Optional `{"name": "..."}` renames it. |
| `GET` | `/api/recording/status` | Active state, file name, line count. |
| `GET` | `/api/recording/list` | List recordings on the server. |
| `GET` | `/api/recording/download/{filename}` | Download one recording. |
| `DELETE` | `/api/recording/{filename}` | Delete one finished recording. |
| `GET` | `/api/replay/recordings` | List recordings available for replay. |
| `POST` | `/api/replay/load` | Load: `{"filename": "live-....crtd"}`. |
| `POST` | `/api/replay/start` | Start/resume: `{"speed": 1.0}`. |
| `POST` | `/api/replay/pause` | Pause at the current position. |
| `POST` | `/api/replay/stop` | Stop and return to the beginning. |
| `GET` | `/api/replay/status` | Position, message count, speed, state. |
| `POST` | `/api/replay/seek` | Move to `{"index": 42}`. |
| `POST` | `/api/replay/step` | Pause at `{"index": 42}` and emit that line. |
| `GET` | `/api/config` | List saved dashboard configurations. |
| `GET` | `/api/config/{name}` | Load one configuration. |
| `POST` | `/api/config` | Save `{"name": "...", "config": {...}}`. |
| `DELETE` | `/api/config/{name}` | Delete one configuration. |
| `GET` | `/api/datastreams` | Auto-detected CSV/CRTD fields; optional `?mode=can` or `?mode=csv`. |
| `PUT` | `/api/datastreams` | Save names: `{"mode": "csv", "names": {...}}`. |

The WebSocket endpoint is `/ws`. Message shapes and examples are documented in
[`docs/PROTOCOL.md`](docs/PROTOCOL.md).

To add your own endpoint, see
[`docs/API_GUIDE.md`](docs/API_GUIDE.md). It walks through a complete example
that computes statistics, calls an existing route, uses a Python library, and
runs a controlled external program.

## Python pages

Not every page needs React. FastAPI can render HTML with Jinja2, and a Python
page can call the shared backend services directly instead of making HTTP
requests to itself.

- Example page: <http://127.0.0.1:8000/example>
- File browser and Python runner: <http://127.0.0.1:8000/files>
- Source: `backend/app/pages/routes.py` and `backend/app/templates/`
- Beginner guide: [`docs/PYTHON_PAGES.md`](docs/PYTHON_PAGES.md)

The guide starts with “create your first page,” then explains how to fetch
serial, recording, replay, configuration, parser, and WebSocket information,
with a code snippet for every available call.

The `/files` page is a complete example of a Python page. It browses only the
runtime data directory, streams downloads with `FileResponse`, and can run
`.py` files stored under `data/` with the server's Python interpreter (30-second
timeout, stdout/stderr shown on the page). It does not write, rename, or delete
files itself, but executed scripts run with the server's permissions.

## Recording formats

Recordings keep the original GCGUI names, headers, extensions, and line
contents so old files remain usable.

### CRTD / CAN-style

```text
CXXRTL gcgui live capture 2026-03-29T16:24:25.879Z
4611.387 R11 36 7D 96 4F 03 B1 97 38 23
4611.430 R29 00001F2C 02 06 22 00 6A 00 FF FF
```

### CSV

```text
# gcgui csv live capture 2026-09-26T13:40:00.000Z
12.345, 512, 23.7
12.545, 508, 23.8
```

Replay treats the first CSV column as a timestamp when it is numeric. Lines
without a numeric first column are spaced 100 ms apart so they still replay in
order. CRTD and CSV lines are emitted through the same data path as live serial
data, so every connected browser updates during replay.

## Testing and checks

Run all four checks with one command:

```bash
just test
```

Or run them individually:

```bash
uv run pytest -q
uv run ruff check .
pnpm -C frontend lint
pnpm -C frontend build
```

The backend suite uses mocked serial ports, so it does not require hardware.

## Network access

For local development, bind to `127.0.0.1`. To let another device connect:

```bash
uv run uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

Find the server computer's local address:

```bash
hostname -I
```

Then open `http://SERVER-IP:8000` from the other device. Allow TCP port `8000`
in the firewall for the intended local network only.

### tailscale
this app can also be served via Tailscale. There are several methods of doing so, but the way that worked for me:

1) serve like normal (`just host` does the same thing):
  ```bash
    uv run uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
  ```
2) allow the Tailscale interface through firewalld (Linux with firewalld only;
   `just firewall-linux` does the same thing):
  ```bash 
  sudo firewall-cmd --permanent --zone=trusted --add-interface=tailscale0
  sudo firewall-cmd --reload
  ```
3) connect with your phone: 
  ```url
    http://100.64.106.104:8000
  ```
  or via MagicDNS network :)


**Security:** This application can send commands to physical hardware. Do not
expose it directly to the public internet. Authentication, role restrictions,
and command validation are still required before using it on a shared or
untrusted network.

## Project layout

```text
project-root/
├── justfile                    # task shortcuts (build, run, host, test)
├── backend/app/
│   ├── main.py                 # FastAPI app, lifespan, static frontend
│   ├── paths.py                # data directory and safe file paths
│   ├── hardware/
│   │   └── serial_manager.py   # the only owner of the serial port
│   ├── parsers/
│   │   ├── crtd_parser.py
│   │   └── csv_parser.py
│   ├── services/
│   │   ├── data_manager.py
│   │   ├── datastream.py
│   │   ├── datastream_manager.py
│   │   ├── broadcast_manager.py
│   │   ├── recording_manager.py
│   │   ├── replay_manager.py
│   │   └── config_manager.py
│   ├── pages/                  # Python-rendered page routes
│   │   └── routes.py
│   ├── templates/              # Jinja2 HTML templates
│   │   ├── base.html
│   │   ├── example.html
│   │   └── files.html
│   └── api/
│       ├── routes/             # serial, recording, replay, config
│       └── websocket.py
├── frontend/src/
│   ├── pages/Dashboard.jsx     # full widget dashboard at /dashboard
│   ├── components/             # dashboard widgets and control panels
│   │   ├── Editor.jsx          # pan, zoom, drag, resize
│   │   ├── Palette.jsx         # add-widget menu
│   │   ├── DatastreamPanel.tsx # homepage CSV/CRTD field naming
│   │   └── parsers/            # browser-side CAN/CRTD and CSV parsers
│   ├── hooks/                  # shared React hooks
│   ├── services/               # HTTP and WebSocket clients
│   └── utils/                  # formatting, config, and math helpers
├── data/                       # runtime recordings and configurations
├── tests/
├── docs/
│   ├── PROTOCOL.md
│   ├── PYTHON_PAGES.md
│   └── API_GUIDE.md
└── README.md
```

The original Electron frontend source has been removed from the working tree.
It remains available in git history for comparison. The running application
lives in `frontend/src/`.

## Troubleshooting

**No serial ports found.**
On Linux, add your user to the `dialout` group (then log out and back in):

```bash
sudo usermod -aG dialout "$USER"
```

Also close Arduino IDE Serial Monitor or any other program holding the port.

**Connect returns 503.**
The port is missing or already in use. Check `GET /api/serial/info` for the last
error, close other serial programs, and retry.

**The browser shows the API but no frontend.**
Build the frontend (`just build` or `pnpm -C frontend build`) and restart the
backend. For development, use the Vite dev server instead.

**WebSocket keeps reconnecting.**
Make sure the backend is running and that a reverse proxy forwards `/ws` with
WebSocket support. The Vite dev proxy already does this.

**Replay loads but emits nothing.**
Only lines with a numeric timestamp and valid data are replayed. Check the
recording format against the examples above.

**`/example` shows the React homepage instead of the Python page.**
You are probably using the Vite dev server (`:5173`). Python pages are served
by FastAPI; open <http://127.0.0.1:8000/example> instead.

**A Python page raises a “TemplateNotFound” error.**
Check that the template is inside `backend/app/templates/`, that the file name
in `TemplateResponse(...)` matches exactly, and that the event loop is current
when using Jinja2. Restart the backend after adding a new template.

## Migration notes

- **Preserved:** recording file names, headers, extensions, line contents,
  replay timing behavior, and the existing CRTD/CSV data formats.
- **Replaced:** Electron IPC, the Electron serial stack, filesystem recording,
  and replay with FastAPI services and routes.
- **Migrated:** the full original dashboard, including all widgets, the
  palette, layout editor, configuration save/load, and the Browser widget.
  Electron `<webview>` was replaced with an iframe.
- **Added:** Python-rendered pages with Jinja2, plus a recent-line buffer and
  `/api/serial/recent` for pages that need raw data on first render.
- **Pending:** authentication, read-only viewer accounts, and real-hardware
  soak testing.

## Original project

- Repository: <https://github.com/Project-Liquid/gcgui>
- Original application: Electron + React + Vite
- This version: Python server + React web frontend
