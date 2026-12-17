# GCGUI Web protocol

This document is the stable reference for browser/server communication. The
React client and the Python server both depend on these shapes; change them
together and update the tests.

To add a new HTTP route, see [`API_GUIDE.md`](API_GUIDE.md).

## WebSocket

Connect to:

```text
ws://SERVER:8000/ws
```

The server sends five messages immediately after a browser connects:

1. `hello`
2. `datastreams_status`
3. `serial_status`
4. `recording_status`
5. `replay_status`

After that, it pushes live data and status changes. Every message is a JSON
object with a `type` string. Unknown message types should be ignored by
clients.

### `hello`

```json
{
  "type": "hello",
  "message": "WebSocket connected"
}
```

### `datastreams_status`

Sent on connect and whenever the active mode, the number of detected fields,
or saved names change. Values are updated for every line, but the message is
only pushed when one of those changes.

```json
{
  "type": "datastreams_status",
  "active_mode": "csv",
  "mode": "csv",
  "count": 3,
  "streams": [
    {
      "key": "time",
      "index": 0,
      "name": "time",
      "default_name": "time",
      "custom_name": "",
      "value": "12.345",
      "updated_at": "2026-11-30T05:02:54.194Z"
    }
  ]
}
```

`mode` is the mode described by this message. `active_mode` is the mode of the
most recent CSV/CRTD line, or the last saved mode before new data arrives.
`key` is the stable field identifier, `name` is the effective name (custom or
default), and `value` is the latest raw text for that field. The raw
`serial_data` messages are unchanged; browser widgets still parse them
directly.

### `serial_status`

Sent on connect, on connect/disconnect, and when the reader reports an error.

```json
{
  "type": "serial_status",
  "connected": true,
  "port": "/dev/ttyUSB0",
  "baud_rate": 115200,
  "error": null
}
```

`port`, `baud_rate`, and `error` are optional in the message; `connected` is
always present.

### `serial_data`

One line received from the serial device, or one line emitted by replay.

```json
{
  "type": "serial_data",
  "timestamp": "2026-11-30T05:02:54.194Z",
  "data": "2172.562 R29 0000052C 00 00 FF FF FF FF FF FF"
}
```

- `timestamp` is the server's wall-clock receive time in UTC ISO 8601 format.
  It is not the timestamp embedded in the serial line.
- `data` has its trailing `\r`/`\n` removed. The rest of the line is preserved.
- Replayed lines use the same message shape. The original timestamp remains in
  the line text.

### `recording_status`

Sent on connect, when recording starts or stops, and when a write fails.

```json
{
  "type": "recording_status",
  "active": true,
  "filename": "live-2026-11-30T05-02-54-194Z.crtd",
  "format": "can",
  "started_at": "2026-11-30T05:02:54.194Z",
  "line_count": 42,
  "error": null
}
```

`format` is `"can"` or `"csv"`. When idle, `filename`, `format`, and
`started_at` are `null` and `line_count` is `0`. A stop message also includes
`saved_as`, the final file name after any rename; other status messages do not
have that field.

### `replay_status`

Sent on connect, load, start, pause, stop, seek, completion, and every 100
messages while replay is running.

```json
{
  "type": "replay_status",
  "loaded": true,
  "filename": "live-2026-11-30T05-02-54-194Z.crtd",
  "format": "can",
  "is_playing": true,
  "current_index": 42,
  "total_messages": 1000,
  "playback_speed": 1.0,
  "completed": false,
  "duration": 123.45,
  "current_time": 5.67,
  "error": null
}
```

- `current_index` is the number of messages already emitted.
- `duration` is the timestamp of the last message in the recording.
- `current_time` is the timestamp of the message at `current_index` (clamped to
  the last message).
- After completion, `is_playing` is `false`, `completed` is `true`, and
  `current_index` equals `total_messages`.

### `pong`

```json
{
  "type": "pong"
}
```

The browser may send the text `ping` to check that the socket is alive.

## HTTP actions

Use HTTP for actions that change state. This keeps the WebSocket protocol
simple and easy to debug.

### Network

```http
GET /api/network/info
```

Returns the URLs other devices on the same network can use to open the app.
The homepage uses the first URL for its QR code and lists the rest as
alternatives.

```json
{
  "hostname": "pitwall",
  "port": 8000,
  "urls": ["http://192.168.1.42:8000", "http://10.0.0.5:8000"],
  "primary_url": "http://192.168.1.42:8000",
  "served_on_loopback": false
}
```

`urls` contains non-loopback IPv4 addresses, with the default-route address
first. `served_on_loopback` is `true` when the browser opened the page through
`localhost`/`127.0.0.1`, which usually means the server is only bound to the
local machine. When no LAN address exists, `urls` is empty and `primary_url`
is `null`.

### Serial

```http
GET  /api/serial/ports
GET  /api/serial/status
GET  /api/serial/info
GET  /api/serial/recent?limit=50
POST /api/serial/connect
POST /api/serial/disconnect
POST /api/serial/send
POST /api/serial/send_raw
```

`/api/serial/status` returns a bare boolean. `/api/serial/info` returns the
full connection dictionary shown above. `/api/serial/recent` returns up to 500
recent messages from the server's in-memory buffer, oldest first. Both live and
replayed lines are included; the buffer is cleared when the server restarts.

```json
[
  {
    "type": "serial_data",
    "timestamp": "2026-11-30T05:02:54.194Z",
    "data": "2172.562 R29 0000052C 00 00 FF FF FF FF FF FF"
  }
]
```

Connect request:

```json
{
  "port": "/dev/ttyUSB0",
  "baudrate": 115200,
  "timeout": 1.0
}
```

Connect response:

```json
{
  "connected": true,
  "port": "/dev/ttyUSB0",
  "baudrate": 115200
}
```

Send request:

```json
{
  "data": "hello\n"
}
```

The response is the number of bytes written. Sending requires an open port;
otherwise the server returns HTTP `409`.

### Recording

```http
POST   /api/recording/start
POST   /api/recording/stop
GET    /api/recording/status
GET    /api/recording/list
GET    /api/recording/download/{filename}
DELETE /api/recording/{filename}
```

Start request:

```json
{
  "format": "can"
}
```

`format` is `"can"` (default, `.crtd`) or `"csv"`. Starting a recording with a
different format while one is active closes the old file and starts a new one.

Stop request (optional):

```json
{
  "name": "qualifying-run"
}
```

When `name` is present, the finished recording is renamed to that name with the
format's extension. A provided `.crtd` or `.csv` extension is replaced to match
the active format, and an existing file is never overwritten (`-2`, `-3`, and
so on are appended). When `name` is absent or blank, the original timestamp
name is kept. The stop response includes `saved_as` with the final file name.

List response:

```json
[
  {
    "filename": "live-2026-11-30T05-02-54-194Z.crtd",
    "format": "can",
    "size": 4096,
    "modified": "2026-11-30T05:03:10.000Z"
  }
]
```

`GET /api/recording/download/{filename}` returns the file as an attachment.
`DELETE /api/recording/{filename}` returns HTTP `204`. The active recording
cannot be deleted; stop it first. Both routes accept only a bare file name
inside `data/recordings/` with a `.crtd` or `.csv` extension.

### Replay

```http
GET  /api/replay/recordings
POST /api/replay/load
POST /api/replay/start
POST /api/replay/pause
POST /api/replay/stop
GET  /api/replay/status
POST /api/replay/seek
POST /api/replay/step
```

Load request:

```json
{
  "filename": "live-2026-11-30T05-02-54-194Z.crtd"
}
```

Start request:

```json
{
  "speed": 1.0
}
```

Speed must be between `0.05` and `100`. Replay never opens an arbitrary
filesystem path: the server accepts only a bare file name inside
`data/recordings/` with a `.crtd` or `.csv` extension.

Seek request:

```json
{
  "index": 42
}
```

`seek` only moves the position. `step` moves to the index, pauses replay, and
emits that line through the normal data path so every browser sees it. It uses
the same request body as `seek`.

### Configurations

```http
GET    /api/config
GET    /api/config/{name}
POST   /api/config
DELETE /api/config/{name}
```

Save request:

```json
{
  "name": "pitwall",
  "config": {
    "version": "1.0.0",
    "shapes": []
  }
}
```

Names are limited to letters, numbers, dots, dashes, and underscores. Path
separators and traversal are rejected. Configuration files are stored as JSON
under `data/configurations/`.

### Datastreams

```http
GET /api/datastreams
GET /api/datastreams?mode=can
GET /api/datastreams?mode=csv
PUT /api/datastreams
```

The server mirrors each field of an incoming CSV or CRTD line into a
`Datastream`. The number of streams is detected automatically from the widest
line seen for each mode:

- **CSV:** the fields are the comma-separated columns. Column 0 is `time`;
  later columns default to `datapoint 1`, `datapoint 2`, and so on.
- **CAN / CRTD:** the fields are `time`, `frame` (`R11`, `R29`, `T29`, ...),
  `can_id`, then `byte 1` through the widest data frame seen. When a line omits
  the frame marker, the `frame` field is `null` for that line.

`GET` without a mode returns the active mode: the mode of the most recent
line, or the last saved mode before new data arrives. The response is
the same shape as the WebSocket `datastreams_status` message, without the
`type` field. A field without a custom name reports its `default_name` as its
`name` and an empty `custom_name`.

Save request:

```json
{
  "mode": "csv",
  "names": {
    "time": "Timestamp",
    "datapoint 1": "Pressure",
    "datapoint 2": ""
  }
}
```

A blank name restores the default. Names are stored in
`data/datastreams.json` together with the field counts at the time of the
save, so the homepage can show that layout again before new data arrives.
The counts are re-detected from incoming lines at runtime. Unknown keys are
ignored, and names longer than 64 characters or containing control characters
are rejected with HTTP `422`.

## HTML pages

The server can return server-rendered HTML as well as JSON:

| URL | Rendered by | Purpose |
|---|---|---|
| `/` | React | Status homepage. |
| `/dashboard` | React | Full configurable widget dashboard. |
| `/example` | FastAPI + Jinja2 | Python page example with live backend values. |
| `/files` | FastAPI + Jinja2 | Browser/downloader for files under `data/`; can execute `.py` files via `POST /files/execute?path=...`. |
| `/docs` | FastAPI | Interactive API documentation. |

Explicit FastAPI routes are matched before the SPA static-file mount, so a
Python page and a React route can coexist. Unknown paths fall back to the
React `index.html`; unknown `/api/*` paths still return `404`.

See [`PYTHON_PAGES.md`](PYTHON_PAGES.md) for a beginner guide and the complete
list of backend calls available to a Python page.

## Error responses

Errors use FastAPI's standard shape:

```json
{
  "detail": "Failed to connect to /dev/ttyUSB0"
}
```

Validation errors return HTTP `422` with a `detail` array. Common statuses:

| Status | Meaning |
|---|---|
| `400` | The file is not a usable recording or configuration. |
| `404` | The recording or configuration does not exist. |
| `409` | The action conflicts with current state (no port, no loaded replay). |
| `422` | The request body or file name is invalid. |
| `503` | The serial port could not be opened. |

## Recording file formats

### CRTD

```text
CXXRTL gcgui live capture 2026-03-29T16:24:25.879Z
4611.387 R11 36 7D 96 4F 03 B1 97 38 23
4611.430 R29 00001F2C 02 06 22 00 6A 00 FF FF
```

Replay accepts lines with a numeric timestamp, a CAN id (optionally prefixed
with `R` or `T`), and at least one hexadecimal data byte. Lines without a valid
message are skipped.

### CSV

```text
# gcgui csv live capture 2026-09-26T13:40:00.000Z
12.345, 512, 23.7
12.545, 508, 23.8
```

Replay uses the first column as a timestamp when it is numeric. If it is not
numeric, the line is spaced `100 ms` after the previous line.

## Timing

Replay follows the original Electron behavior:

```text
delay = min(max(0, (next_timestamp - current_timestamp) / speed), 0.1 seconds)
```

The `100 ms` cap prevents long pauses in sparse recordings. It also means a
recording with gaps larger than 100 ms will replay faster than its original
wall-clock timing.
