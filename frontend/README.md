# GCGUI Web frontend

React + TypeScript + Vite dashboard for the GCGUI FastAPI server.

The React app owns the interactive dashboard at `/dashboard` and the status
homepage at `/`. FastAPI can also serve plain Python/Jinja2 pages such as
`/example` and `/files`; those are not part of this Vite build. See
[`../docs/PYTHON_PAGES.md`](../docs/PYTHON_PAGES.md).

## Development

```bash
pnpm install
pnpm dev
```

Vite proxies `/api` and `/ws` to `http://127.0.0.1:8000`, so start the backend
first:

```bash
uv run uvicorn app.main:app --app-dir backend --reload
```

From the repository root, `just run` starts the backend on port 8000 (without
auto-reload).

During development, open `/dashboard` on the Vite port. Open Python-rendered
pages such as `/example` and `/files` on the backend port
(`http://127.0.0.1:8000/example`), because Vite only serves this React
application.

## Production build

```bash
pnpm build
```

From the repository root, `just build` also syncs the Python environment and
installs frontend dependencies before building.

The output is written to `dist/`. The FastAPI server serves that directory at
`/` when it exists at startup, so after building, restart the backend and open
`http://127.0.0.1:8000`.

## Checks

```bash
pnpm lint
pnpm build
```

From the repository root, `just test` runs these checks plus the backend tests
and lint.

## Structure

- `src/main.tsx` — picks the dashboard when the path starts with `/dashboard`;
  otherwise renders the status homepage.
- `src/App.tsx` — status homepage with serial, datastream naming, recording,
  replay, and network access panels.
- `src/pages/Dashboard.jsx` — full dashboard: layout, data source, recording,
  replay, config save/load, shortcuts, and context menu.
- `src/components/ControlBar.jsx` — dashboard toolbar (ports, recording,
  optional recording name, files link, replay, data source, layout lock).
- `src/components/Editor.jsx` — canvas pan, zoom, drag, resize, and grid.
- `src/components/Palette.jsx` — add-widget menu.
- Dashboard widgets:
  - `NumberWidget.jsx`, `BitfieldWidget.jsx`, `DischargeCalcWidget.jsx`
  - `LinePlotWidget.jsx`, `FullHistoryGraph.jsx`
  - `RawSerialWidget.tsx`, `BrowserWidget.jsx`, `RadioWidget.jsx`
  - `SendWidget.jsx`, `KeySendWidget.jsx`, `KeyButtonWidget.jsx`
- `src/components/parsers/` — browser-side CAN/CRTD and CSV parsers.
- `src/components/SerialPanel.tsx` — port selection, connect/disconnect, send.
- `src/components/DatastreamPanel.tsx` — name the auto-detected CSV/CRTD fields.
- `src/components/NetworkPanel.tsx` — LAN URL and QR code for other devices.
- `src/components/RecordingPanel.tsx` — CAN/CRTD or CSV recording, download,
  and delete.
- `src/components/ReplayPanel.tsx` — load, play, pause, seek, and speed.
- `src/hooks/useSerialConnection.ts` — live serial connected/disconnected state.
- `src/services/api.ts` — typed HTTP client.
- `src/services/websocket.ts` — `/ws` client and typed message listeners.
- `src/utils/` — serial formatting, config, parser helpers, and widget math.

The protocol is documented in [`../docs/PROTOCOL.md`](../docs/PROTOCOL.md).
Python pages are documented in [`../docs/PYTHON_PAGES.md`](../docs/PYTHON_PAGES.md).
