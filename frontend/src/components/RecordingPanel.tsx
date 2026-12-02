import { useCallback, useEffect, useState } from 'react'
import {
  api,
  type RecordingFormat,
  type RecordingInfo,
  type RecordingStatus,
} from '../services/api'
import { errorMessage } from '../services/errors'
import {
  websocket,
  type RecordingStatusMessage,
} from '../services/websocket'
import { formatBytes, formatDateTime } from '../utils/format'

function fromMessage(message: RecordingStatusMessage): RecordingStatus {
  const format =
    message.format === 'csv' || message.format === 'can' ? message.format : null
  return {
    active: message.active,
    filename: message.filename ?? null,
    format,
    started_at: message.started_at ?? null,
    line_count: message.line_count ?? 0,
    error: message.error ?? null,
  }
}

export default function RecordingPanel() {
  const [format, setFormat] = useState<RecordingFormat>('can')
  const [status, setStatus] = useState<RecordingStatus | null>(null)
  const [recordings, setRecordings] = useState<RecordingInfo[]>([])
  const [busy, setBusy] = useState(false)
  const [deleting, setDeleting] = useState('')
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const active = status?.active ?? false

  const refresh = useCallback(async () => {
    try {
      const [nextStatus, list] = await Promise.all([
        api.recording.getStatus(),
        api.recording.list(),
      ])
      setStatus(nextStatus)
      setRecordings(list)
      if (nextStatus.format) setFormat(nextStatus.format)
    } catch (refreshError) {
      setError(errorMessage(refreshError))
    }
  }, [])

  useEffect(() => {
    // Load the initial state, then follow live recording status messages.
    // oxlint-disable-next-line react/set-state-in-effect
    void refresh()

    return websocket.onRecordingStatus((message) => {
      setStatus(fromMessage(message))
      void api.recording
        .list()
        .then(setRecordings)
        .catch((listError: unknown) => setError(errorMessage(listError)))
    })
  }, [refresh])

  useEffect(() => {
    // The server broadcasts status when a recording starts and stops, not on
    // every line, so poll while active to keep the line count current.
    if (!active) return

    const timer = window.setInterval(() => {
      api.recording
        .getStatus()
        .then(setStatus)
        .catch(() => {
          // A single failed poll is not fatal; the next one can recover.
        })
    }, 1000)

    return () => window.clearInterval(timer)
  }, [active])

  const start = async () => {
    setBusy(true)
    setError('')
    try {
      setStatus(await api.recording.start(format))
      setName('')
      setRecordings(await api.recording.list())
    } catch (startError) {
      setError(errorMessage(startError))
    } finally {
      setBusy(false)
    }
  }

  const stop = async () => {
    setBusy(true)
    setError('')
    try {
      const stopped = await api.recording.stop(name)
      setStatus(stopped)
      setName('')
      if (stopped.error) setError(stopped.error)
      setRecordings(await api.recording.list())
    } catch (stopError) {
      setError(errorMessage(stopError))
    } finally {
      setBusy(false)
    }
  }

  const remove = async (filename: string) => {
    if (!window.confirm(`Delete ${filename}? This cannot be undone.`)) return

    setDeleting(filename)
    setError('')
    try {
      await api.recording.delete(filename)
      setRecordings(await api.recording.list())
    } catch (deleteError) {
      setError(errorMessage(deleteError))
    } finally {
      setDeleting('')
    }
  }

  return (
    <section className="panel">
      <header className="panel-header">
        <div>
          <h2 className="panel-title">Recording</h2>
          <p className="panel-subtitle">Save incoming lines on the server.</p>
        </div>
        <span className={`panel-badge ${active ? 'recording' : 'idle'}`}>
          {active ? 'Recording' : 'Idle'}
        </span>
      </header>

      <div className="button-row space-between">
        <div className="segmented" role="group" aria-label="Recording format">
          <button
            type="button"
            className={`segment ${format === 'can' ? 'active' : ''}`}
            onClick={() => setFormat('can')}
            disabled={active || busy}
          >
            CAN / CRTD
          </button>
          <button
            type="button"
            className={`segment ${format === 'csv' ? 'active' : ''}`}
            onClick={() => setFormat('csv')}
            disabled={active || busy}
          >
            CSV
          </button>
        </div>

        {active ? (
          <button
            type="button"
            className="button danger"
            onClick={() => void stop()}
            disabled={busy}
          >
            {busy ? 'Stopping…' : 'Stop recording'}
          </button>
        ) : (
          <button
            type="button"
            className="button primary"
            onClick={() => void start()}
            disabled={busy}
          >
            {busy ? 'Starting…' : 'Start recording'}
          </button>
        )}
      </div>

      {active ? (
        <div className="recording-name-row">
          <label className="recording-name-label" htmlFor="recording-name">
            File name when stopped (optional)
          </label>
          <input
            id="recording-name"
            className="recording-name-input"
            type="text"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Leave blank for the timestamp name"
            maxLength={120}
          />
        </div>
      ) : null}

      <div className="status-line">
        {active && status?.filename ? (
          <>
            <span className="mono">{status.filename}</span>
            <span className="muted">
              {status.line_count ?? 0} line
              {(status.line_count ?? 0) === 1 ? '' : 's'}
            </span>
          </>
        ) : (
          <span className="muted">
            New lines are appended to the file as they arrive.
          </span>
        )}
      </div>

      {error || status?.error ? (
        <p className="error">{error || status?.error}</p>
      ) : null}

      <div className="panel-divider" />

      <div className="panel-subheader">
        <span>Saved recordings</span>
        <button
          type="button"
          className="button small"
          onClick={() => void refresh()}
          disabled={busy}
        >
          Refresh
        </button>
      </div>

      {recordings.length === 0 ? (
        <p className="panel-note">No recordings on the server yet.</p>
      ) : (
        <ul className="recording-list">
          {recordings.map((item) => {
            const isActive = active && item.filename === status?.filename
            return (
              <li key={item.filename} className="recording-item">
                <div className="recording-info">
                  <span className="recording-name mono">{item.filename}</span>
                  <span className="recording-meta">
                    {item.format.toUpperCase()} · {formatBytes(item.size)} ·{' '}
                    {formatDateTime(item.modified)}
                  </span>
                </div>
                <div className="recording-actions">
                  <a
                    className="button small"
                    href={api.recording.downloadUrl(item.filename)}
                    download={item.filename}
                  >
                    Download
                  </a>
                  <button
                    type="button"
                    className="button small danger"
                    onClick={() => void remove(item.filename)}
                    disabled={busy || deleting === item.filename || isActive}
                    title={
                      isActive
                        ? 'Stop the recording before deleting it'
                        : `Delete ${item.filename}`
                    }
                  >
                    {deleting === item.filename ? 'Deleting…' : 'Delete'}
                  </button>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
