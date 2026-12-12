# API routes: a beginner's guide

This guide explains how to add a new HTTP endpoint to the FastAPI server. It
uses a complete example under `/api/stats` that:

- computes statistics from the server's recent serial lines;
- calls an existing API route (`/api/serial/recent`) without opening a network
  connection;
- uses a normal Python library (`shutil`);
- runs a curated external program and exposes its output;
- returns typed JSON that a browser, a Python page, or `curl` can consume.

The example is deliberately small, but every pattern in it scales to real
routes. Copy it into a new file, rename the URLs, and replace the data source.

## Contents

1. [The short version](#the-short-version)
2. [Part 1 — Add a minimal route](#part-1--add-a-minimal-route)
3. [Part 2 — The complete example](#part-2--the-complete-example)
4. [Part 3 — Register the router](#part-3--register-the-router)
5. [Part 4 — Math, other APIs, libraries, and programs](#part-4--math-other-apis-libraries-and-programs)
6. [Part 5 — Request and response shapes](#part-5--request-and-response-shapes)
7. [Part 6 — Call the route from the frontend](#part-6--call-the-route-from-the-frontend)
8. [Part 7 — Test the route](#part-7--test-the-route)
9. [Part 8 — Update the docs](#part-8--update-the-docs)
10. [Common mistakes](#common-mistakes)
11. [Security checklist](#security-checklist)

## The short version

A new API endpoint has four pieces:

1. **A route module** in `backend/app/api/routes/`.
2. **An `APIRouter`** with a URL prefix such as `/api/stats`.
3. **A registration call** in `backend/app/main.py`, before the static
   frontend mount.
4. **A test** in `tests/`.

```text
backend/app/api/routes/stats.py   # new route module
backend/app/main.py               # import and include the router
tests/test_stats_routes.py        # TestClient checks
```

After the server restarts:

- The endpoint is available under `/api/...`.
- It appears in the interactive OpenAPI docs at <http://127.0.0.1:8000/docs>.
- The React frontend can call it through `frontend/src/services/api.ts`.

---

## Part 1 — Add a minimal route

Create `backend/app/api/routes/stats.py`:

```python
"""Example statistics API routes."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/ping")
def ping() -> dict[str, str]:
    """Return a small JSON object."""
    return {"status": "ok"}
```

That function answers `GET /api/stats/ping` because the router prefix is
combined with the route path.

`def` versus `async def`:

- Use `def` for short, blocking work such as `statistics.fmean` or reading a
  small in-memory buffer. FastAPI runs sync routes in a worker thread, so they
  do not block other requests.
- Use `async def` when you need to `await` something, such as an HTTP client,
  a subprocess, or an async database driver.
- Never call `time.sleep()`, `requests.get()`, or a long CPU loop inside an
  `async def` route. That blocks the event loop for every user. Use
  `await asyncio.sleep(...)`, an async client, or `await asyncio.to_thread(...)`.

---

## Part 2 — The complete example

Replace the minimal file with this version. It demonstrates all four
techniques: math, calling another API, using a library, and running a program.

```python
"""Example API routes: statistics, HTTP reuse, libraries, and commands."""

import asyncio
import shutil
import statistics
import sys

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel

from app.paths import PROJECT_ROOT
from app.services.data_manager import data_manager

router = APIRouter(prefix="/api/stats", tags=["stats"])


class LineStats(BaseModel):
    lines: int
    values: int
    mean: float | None = None
    stdev: float | None = None
    minimum: float | None = None
    maximum: float | None = None


class DiskUsage(BaseModel):
    total: int
    used: int
    free: int
    percent_used: float


class ToolResult(BaseModel):
    name: str
    returncode: int
    stdout: str
    stderr: str


def _first_number(line: str) -> float | None:
    """Return the first number in a CAN/CRTD or CSV line, if there is one."""
    parts = line.replace(",", " ").split()
    if not parts:
        return None
    try:
        return float(parts[0])
    except ValueError:
        return None


def _line_stats(messages: list[dict[str, str]]) -> LineStats:
    """Compute simple statistics from recent serial messages."""
    values = [
        value
        for message in messages
        if (value := _first_number(message.get("data", ""))) is not None
    ]
    if not values:
        return LineStats(lines=len(messages), values=0)

    return LineStats(
        lines=len(messages),
        values=len(values),
        mean=statistics.fmean(values),
        stdev=statistics.pstdev(values) if len(values) > 1 else 0.0,
        minimum=min(values),
        maximum=max(values),
    )


@router.get("/recent", response_model=LineStats)
def recent_stats(limit: int = Query(default=50, ge=1, le=500)) -> LineStats:
    """Compute statistics over the shared recent-line buffer."""
    return _line_stats(data_manager.recent_lines(limit))


@router.get("/recent-http", response_model=LineStats)
async def recent_stats_over_http(
    request: Request,
    limit: int = Query(default=50, ge=1, le=500),
) -> LineStats:
    """Call the existing /api/serial/recent endpoint in-process."""
    transport = httpx.ASGITransport(app=request.app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://internal",
        timeout=5.0,
    ) as client:
        response = await client.get(
            "/api/serial/recent",
            params={"limit": limit},
        )

    if response.status_code != status.HTTP_200_OK:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"/api/serial/recent returned {response.status_code}",
        )

    messages: list[dict[str, str]] = response.json()
    return _line_stats(messages)


@router.get("/disk", response_model=DiskUsage)
async def disk_usage() -> DiskUsage:
    """Expose data from a normal Python library."""
    usage = await asyncio.to_thread(shutil.disk_usage, PROJECT_ROOT)
    return DiskUsage(
        total=usage.total,
        used=usage.used,
        free=usage.free,
        percent_used=usage.used / usage.total * 100,
    )


ALLOWED_TOOLS: dict[str, list[str]] = {
    "python-version": [sys.executable, "--version"],
    "git-revision": ["git", "rev-parse", "--short", "HEAD"],
}


@router.get("/tools/{name}", response_model=ToolResult)
async def run_tool(name: str) -> ToolResult:
    """Run one curated command and expose its output over HTTP."""
    args = ALLOWED_TOOLS.get(name)
    if args is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown tool: {name}",
        )

    process = await asyncio.create_subprocess_exec(
        *args,
        cwd=PROJECT_ROOT,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=5.0,
        )
    except TimeoutError as error:
        process.kill()
        await process.wait()
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=f"{name} timed out",
        ) from error

    result = ToolResult(
        name=name,
        returncode=process.returncode or 0,
        stdout=stdout.decode("utf-8", errors="replace").strip(),
        stderr=stderr.decode("utf-8", errors="replace").strip(),
    )
    if result.returncode != 0:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=result.stderr or f"{name} failed",
        )
    return result
```

The routes it exposes:

| Method | URL | What it demonstrates |
|---|---|---|
| `GET` | `/api/stats/recent` | Math over the shared serial buffer. |
| `GET` | `/api/stats/recent-http` | Calls another API route in-process. |
| `GET` | `/api/stats/disk` | Calls a normal Python library. |
| `GET` | `/api/stats/tools/{name}` | Runs a curated external program. |

Try them with `curl` while the server is running:

```bash
curl http://127.0.0.1:8000/api/stats/recent?limit=20
curl http://127.0.0.1:8000/api/stats/recent-http?limit=20
curl http://127.0.0.1:8000/api/stats/disk
curl http://127.0.0.1:8000/api/stats/tools/python-version
```

---

## Part 3 — Register the router

Open `backend/app/main.py` and add the import with the other route imports:

```python
from app.api.routes.stats import router as stats_router
```

Then include it with the other routers:

```python
app.include_router(serial_router)
app.include_router(network_router)
app.include_router(recording_router)
app.include_router(replay_router)
app.include_router(config_router)
app.include_router(stats_router)          # new router
app.include_router(pages_router)
app.include_router(websocket_router)
```

**Order matters.** Register API routers before `pages_router`, `websocket_router`,
and especially before the static React mount at the bottom of `main.py`:

```python
if FRONTEND_DIST.is_dir():
    app.mount("/", SPAStaticFiles(...))
```

The mount is a catch-all. A router registered after it will be hidden behind
the frontend fallback, and every request will return `404` or `index.html`.

---

## Part 4 — Math, other APIs, libraries, and programs

### 4.1 Do math over existing data

The easiest data source is the shared manager:

```python
from app.services.data_manager import data_manager

messages = data_manager.recent_lines(limit=50)
```

Each item has the same shape as a WebSocket `serial_data` message:

```python
{"type": "serial_data", "timestamp": "...", "data": "2172.562 R29 0000052C ..."}
```

`recent_lines()` includes live and replayed lines, keeps the newest 500, and
clears on restart. It is the same buffer that `GET /api/serial/recent` exposes.

The example extracts the first number from each line:

```python
def _first_number(line: str) -> float | None:
    parts = line.replace(",", " ").split()
    if not parts:
        return None
    try:
        return float(parts[0])
    except ValueError:
        return None
```

That works for the timestamp at the start of a CAN/CRTD line and a CSV line.
For real dashboard data, use the browser or server parsers instead of this
demo parser. The point is that you can calculate anything you want before
returning JSON.

The example uses the standard library's `statistics` module:

```python
mean=statistics.fmean(values)
stdev=statistics.pstdev(values)
```

You can also use `math`, `decimal`, `statistics`, `numpy`, `pandas`, or any
other installed library. For a slow library call, keep the route async and
offload the work:

```python
@router.get("/heatmap")
async def heatmap() -> dict:
    result = await asyncio.to_thread(expensive_calculation)
    return result
```

Install a new dependency from the repository root:

```bash
uv add numpy
```

Then `uv run ...` and `uv sync` use the updated lockfile.

> **Why not make a new `SerialManager`?** There must be exactly one owner of
> the physical port. Import `serial_manager` and `data_manager` from the
> existing modules; never instantiate another hardware manager in a route.

### 4.2 Call another API

There are three ways to reuse another endpoint, in order of preference:

| Situation | Use |
|---|---|
| Same server, same data | Call the shared service or manager directly. |
| Same server, must run the HTTP route | `httpx.ASGITransport` in-process. |
| A different service | `httpx.AsyncClient` over the network. |

#### Preferred: call the shared service

This is what `GET /api/stats/recent` does:

```python
return _line_stats(data_manager.recent_lines(limit))
```

No HTTP request, no JSON round trip, no port number, and no chance of
deadlocking the server against itself.

#### Same server: call the route in-process

Sometimes you want the exact behavior of an existing endpoint, including its
validation and response model. `GET /api/stats/recent-http` does that:

```python
transport = httpx.ASGITransport(app=request.app)
async with httpx.AsyncClient(
    transport=transport,
    base_url="http://internal",
    timeout=5.0,
) as client:
    response = await client.get("/api/serial/recent", params={"limit": limit})
```

`ASGITransport` sends the request straight into the FastAPI app. It does not
open a TCP connection, does not require the server's hostname or port, and
works in tests. The request still goes through the route function, pydantic
validation, and the response model.

Do **not** call `http://127.0.0.1:8000/api/...` from a route just to reach
yourself. That adds a real network hop, fails when the server is bound to a
different host or port, and can exhaust the worker pool under load.

#### External service: use `httpx`

For a different server, use a normal HTTP client with a timeout:

```python
@router.get("/github-stars")
async def github_stars() -> dict[str, int]:
    """Call an external API and expose one field."""
    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.get(
            "https://api.github.com/repos/Project-Liquid/gcgui",
            headers={"Accept": "application/vnd.github+json"},
        )

    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Upstream API returned {error.response.status_code}",
        ) from error

    payload = response.json()
    return {"stars": int(payload.get("stargazers_count", 0))}
```

`httpx` is already installed through `fastapi[standard]` and the dev
dependencies. If you remove it, add it explicitly with `uv add httpx`.

Never put secrets in a URL. Read tokens from environment variables or a
settings object, and do not return the upstream payload blindly if it may
contain sensitive fields.

### 4.3 Use a Python library

`GET /api/stats/disk` uses `shutil.disk_usage`:

```python
usage = await asyncio.to_thread(shutil.disk_usage, PROJECT_ROOT)
return DiskUsage(
    total=usage.total,
    used=usage.used,
    free=usage.free,
    percent_used=usage.used / usage.total * 100,
)
```

Even a quick blocking function is wrapped in `asyncio.to_thread` here to show
the pattern. For a truly fast call such as `math.sqrt` or
`statistics.fmean`, a plain `def` route is enough.

### 4.4 Run an external program

`GET /api/stats/tools/{name}` runs one command from a fixed allowlist:

```python
ALLOWED_TOOLS: dict[str, list[str]] = {
    "python-version": [sys.executable, "--version"],
    "git-revision": ["git", "rev-parse", "--short", "HEAD"],
}
```

The important safety rules are visible in the example:

- `asyncio.create_subprocess_exec` does **not** use a shell, so arguments are
  passed literally.
- The URL only selects a key from `ALLOWED_TOOLS`. The caller cannot choose an
  arbitrary program or inject extra arguments.
- `timeout=5.0` stops a hung process.
- On timeout, the process is killed and reaped.
- Non-zero exit codes become an HTTP error instead of a fake success.
- Output is decoded with `errors="replace"` so invalid bytes cannot crash the
  response.

If you need to add a tool, add it to `ALLOWED_TOOLS` in code:

```python
ALLOWED_TOOLS["ffmpeg-version"] = ["ffmpeg", "-version"]
```

Do not add a route that accepts an arbitrary command string. This server can
already send bytes to hardware, and a command runner would be a much larger
security hole.

For very large output, stream the process output or cap the number of bytes
you read. Do not buffer unbounded output in memory.

---

## Part 5 — Request and response shapes

### Request bodies

Use pydantic models for JSON bodies. FastAPI validates them and returns `422`
automatically for bad input:

```python
from pydantic import BaseModel, Field


class StatsRequest(BaseModel):
    values: list[float] = Field(min_length=1, max_length=10_000)
    precision: int = Field(default=2, ge=0, le=8)


@router.post("/mean")
def mean_of_values(request: StatsRequest) -> dict[str, float]:
    """Compute a mean from values supplied by the caller."""
    return {"mean": round(statistics.fmean(request.values), request.precision)}
```

### Query parameters

Use `Query` to validate and document query parameters:

```python
limit: int = Query(default=50, ge=1, le=500)
```

Without a bound, a caller could ask for one million lines and make the server
allocate a huge response.

### Response models

Declare `response_model=...` so the output is validated, documented in
`/docs`, and stripped of fields you did not intend to expose:

```python
@router.get("/recent", response_model=LineStats)
def recent_stats(...) -> LineStats:
    ...
```

### Errors

Use `HTTPException` with the right status code:

```python
raise HTTPException(
    status_code=status.HTTP_404_NOT_FOUND,
    detail="Unknown tool: nope",
)
```

| Status | Use it for |
|---|---|
| `400` | The request is understood but the operation is invalid. |
| `404` | A named file, recording, tool, or configuration does not exist. |
| `409` | The request conflicts with current state (for example, a port is busy). |
| `422` | Pydantic or query validation failed. FastAPI does this for you. |
| `502` | An upstream API returned a bad response. |
| `504` | An external command timed out. |

### JSON serialization

Return plain Python values. This project does not configure a custom JSON
encoder, so convert special values yourself:

```python
from pathlib import Path

return {"path": str(path)}                    # not Path
return {"when": timestamp.isoformat()}        # not datetime
return {"value": float(numpy_value)}          # not numpy.float64
```

If a value is missing, return `None`/`null` rather than `NaN`. Standard JSON
does not allow `NaN` or `Infinity`.

---

## Part 6 — Call the route from the frontend

Add the response type and the request helper in
`frontend/src/services/api.ts`:

```ts
export interface LineStats {
  lines: number
  values: number
  mean: number | null
  stdev: number | null
  minimum: number | null
  maximum: number | null
}

export const api = {
  // ... existing entries ...

  stats: {
    recent: (limit = 50) =>
      request<LineStats>(`/api/stats/recent?limit=${limit}`),
  },
}
```

Then use it in a component:

```tsx
const stats = await api.stats.recent(100)
```

Use `encodeURIComponent(...)` for values that go into a path segment, and do
not scatter raw `fetch()` calls through components. Keep them in `api.ts` so
types and error handling stay in one place.

If the route is only for a Python page or an external client, skip this step.
The endpoint is still available at `/api/...`.

---

## Part 7 — Test the route

Add `tests/test_stats_routes.py`:

```python
from app.main import app
from app.services.data_manager import data_manager
from fastapi.testclient import TestClient

client = TestClient(app)

MESSAGES = [
    {"type": "serial_data", "timestamp": "2026-01-01T00:00:00Z", "data": "1.0 R11 01"},
    {"type": "serial_data", "timestamp": "2026-01-01T00:00:01Z", "data": "3.0 R11 02"},
    {"type": "serial_data", "timestamp": "2026-01-01T00:00:02Z", "data": "garbage"},
]


def test_recent_stats(monkeypatch):
    monkeypatch.setattr(data_manager, "recent_lines", lambda limit: MESSAGES)

    response = client.get("/api/stats/recent?limit=10")

    assert response.status_code == 200
    assert response.json() == {
        "lines": 3,
        "values": 2,
        "mean": 2.0,
        "stdev": 1.0,
        "minimum": 1.0,
        "maximum": 3.0,
    }


def test_recent_stats_over_http(monkeypatch):
    monkeypatch.setattr(data_manager, "recent_lines", lambda limit: MESSAGES)

    response = client.get("/api/stats/recent-http?limit=10")

    assert response.status_code == 200
    assert response.json()["mean"] == 2.0


def test_unknown_tool_returns_404():
    response = client.get("/api/stats/tools/not-a-tool")

    assert response.status_code == 404
```

The `recent-http` test proves the self-call goes through the real
`/api/serial/recent` route and still reads the shared buffer.

Run it:

```bash
uv run pytest -q tests/test_stats_routes.py
```

Rules for tests in this project:

- Use `TestClient(app)`; do not require a live server or a real serial port.
- Use `monkeypatch` for managers and external commands.
- Use `tmp_path` for files.
- Stop active recordings in a fixture or at the start of the test.
- Test validation failures, missing files, and timeouts, not only the happy
  path.

---

## Part 8 — Update the docs

If the endpoint is part of the public protocol, update:

- `docs/PROTOCOL.md` — request and response shapes.
- `README.md` — the API table and feature list.
- `docs/API_GUIDE.md` — this guide, if you introduce a new pattern.
- `AGENTS.md` — only through `agents-md/` fragments; regenerate with
  `npx agents-md compose`.

Checklist for a new endpoint:

- [ ] Route module added under `backend/app/api/routes/`.
- [ ] Router imported and included in `backend/app/main.py` **before** the
      static mount.
- [ ] Pydantic request/response models where useful.
- [ ] Errors use the right `HTTPException` status.
- [ ] Test added in `tests/`.
- [ ] `uv run pytest -q` passes.
- [ ] `uv run ruff check .` passes.
- [ ] Frontend client updated if a browser calls it.
- [ ] Protocol/README docs updated if the shape is public.

---

## Common mistakes

**The route returns 404 even though the function exists.**
The router was registered after the static frontend mount. Move
`app.include_router(...)` up with the other API routers.

**The route works with `curl` but the browser gets HTML.**
The SPA fallback is catching the path. Use an `/api/...` prefix and register
the router before the mount.

**The whole server freezes during a request.**
Blocking work is running inside an `async def` route. Use `def`, or
`await asyncio.to_thread(...)`.

**The server calls itself over TCP and hangs.**
Use the shared manager or `httpx.ASGITransport` instead of a loopback URL.

**The response fails with “not JSON serializable.”**
Return `str(...)`, `float(...)`, or a plain `dict`/`list` instead of `Path`,
`datetime`, `numpy` scalars, or custom objects.

**The test passes but production fails.**
The test patched a manager with a fake that does not match the real return
shape. Keep fakes close to the real contract and add one end-to-end test
against the in-memory server.

---

## Security checklist

This server has no authentication yet. Anyone who can reach the port can call
every route, including routes that send data to hardware.

- Keep the server on `127.0.0.1` or a trusted LAN with a firewall.
- Never let a request choose an arbitrary filesystem path. Use `safe_child()`,
  `recording_manager.resolve()`, or `config_store.resolve()`.
- Never let a request choose an arbitrary program or shell command. Use a
  fixed allowlist as in `ALLOWED_TOOLS`.
- Never use `shell=True` with user input.
- Always set a timeout on subprocesses and external HTTP requests.
- Limit query parameters, request body sizes, and output sizes.
- Do not return secrets, environment variables, or the full content of files
  the caller is not allowed to read.
- Treat a request for an external URL as a possible SSRF risk; do not proxy
  arbitrary URLs.

For more background:

- API and WebSocket message shapes: [`PROTOCOL.md`](PROTOCOL.md)
- Python-rendered pages: [`PYTHON_PAGES.md`](PYTHON_PAGES.md)
- FastAPI tutorial: <https://fastapi.tiangolo.com/tutorial/>
- `httpx` documentation: <https://www.python-httpx.org/>
