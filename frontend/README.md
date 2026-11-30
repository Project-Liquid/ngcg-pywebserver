# GCGUI Web frontend

React + TypeScript + Vite dashboard for the GCGUI FastAPI server.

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

## Production build

```bash
pnpm build
```

The output is written to `dist/`. The FastAPI server serves that directory at
`/` when it exists at startup, so after building, restart the backend and open
`http://127.0.0.1:8000`.

## Checks

```bash
pnpm lint
pnpm build
```

## Structure

- `src/components/SerialPanel.tsx` — port selection, connect/disconnect, send.
- `src/components/RecordingPanel.tsx` — CAN/CRTD or CSV recording, download,
  and delete.
- `src/components/ReplayPanel.tsx` — load, play, pause, seek, and speed.
- `src/components/RawSerialWidget.tsx` — live raw line feed.
- `src/components/SendWidget.jsx` — send typed messages through the server.
- `src/components/KeySendWidget.jsx` — stream keystrokes to the serial port.
- `src/components/KeyButtonWidget.jsx` — send one configured message per press.
- `src/components/ParsedDataPreview.jsx` — shows the latest parsed CAN/CSV data.
- `src/components/parsers/` — browser-side CAN/CRTD and CSV parsers.
- `src/hooks/useSerialConnection.ts` — live serial connected/disconnected state.
- `src/services/api.ts` — typed HTTP client.
- `src/services/websocket.ts` — `/ws` client and typed message listeners.
- `src/utils/serialSend.js` — payload formatting for the send widgets.
- `src/utils/format.ts` — byte, date, and duration formatting.

The protocol is documented in [`../docs/PROTOCOL.md`](../docs/PROTOCOL.md).
