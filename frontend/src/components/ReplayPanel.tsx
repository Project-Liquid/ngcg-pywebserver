import { useCallback, useEffect, useState } from 'react'
import { api, type RecordingInfo, type ReplayStatus } from '../services/api'
import { errorMessage } from '../services/errors'
import {
  websocket,
  type ReplayStatusMessage,
} from '../services/websocket'
import { formatDateTime, formatDuration } from '../utils/format'

const SPEEDS = [0.25, 0.5, 1, 2, 4, 10]

function fromMessage(message: ReplayStatusMessage): ReplayStatus {
  const format =
    message.format === 'csv' || message.format === 'can' ? message.format : null
  return {
    loaded: message.loaded,
    filename: message.filename ?? null,
    format,
    is_playing: message.is_playing,
    current_index: message.current_index,
    total_messages: message.total_messages,
    playback_speed: message.playback_speed,
    completed: message.completed,
    duration: message.duration ?? 0,
    current_time: message.current_time ?? 0,
    error: message.error ?? null,
  }
}

export default function ReplayPanel() {
  const [recordings, setRecordings] = useState<RecordingInfo[]>([])
  const [filename, setFilename] = useState('')
  const [status, setStatus] = useState<ReplayStatus | null>(null)
  const [speed, setSpeed] = useState(1)
  const [seekIndex, setSeekIndex] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const applyStatus = useCallback((next: ReplayStatus) => {
    setStatus(next)
    setSeekIndex(next.current_index)
    if (next.playback_speed) setSpeed(next.playback_speed)
  }, [])

  const refresh = useCallback(async () => {
    try {
      const [nextStatus, list] = await Promise.all([
        api.replay.getStatus(),
        api.replay.list(),
      ])
      applyStatus(nextStatus)
      setRecordings(list)
      setFilename((current) =>
        current && list.some((item) => item.filename === current)
          ? current
          : (list[0]?.filename ?? ''),
      )
    } catch (refreshError) {
      setError(errorMessage(refreshError))
    }
  }, [applyStatus])

  useEffect(() => {
    // Load the initial state, then follow live replay status messages.
    // oxlint-disable-next-line react/set-state-in-effect
    void refresh()

    return websocket.onReplayStatus((message) => {
      applyStatus(fromMessage(message))
    })
  }, [refresh, applyStatus])

  useEffect(() => {
    if (!status?.is_playing) return

    const timer = window.setInterval(() => {
      api.replay
        .getStatus()
        .then(applyStatus)
        .catch(() => {
          // A status poll failure is not fatal; the next poll can recover.
        })
    }, 500)

    return () => window.clearInterval(timer)
  }, [status?.is_playing, applyStatus])

  const load = async () => {
    if (!filename) return
    setBusy(true)
    setError('')
    try {
      applyStatus(await api.replay.load(filename))
    } catch (loadError) {
      setError(errorMessage(loadError))
    } finally {
      setBusy(false)
    }
  }

  const start = async () => {
    if (!status?.loaded) {
      setError('Load a recording first')
      return
    }
    setBusy(true)
    setError('')
    try {
      applyStatus(await api.replay.start(speed))
    } catch (startError) {
      setError(errorMessage(startError))
    } finally {
      setBusy(false)
    }
  }

  const pause = async () => {
    setBusy(true)
    setError('')
    try {
      applyStatus(await api.replay.pause())
    } catch (pauseError) {
      setError(errorMessage(pauseError))
    } finally {
      setBusy(false)
    }
  }

  const stop = async () => {
    setBusy(true)
    setError('')
    try {
      applyStatus(await api.replay.stop())
    } catch (stopError) {
      setError(errorMessage(stopError))
    } finally {
      setBusy(false)
    }
  }

  const seek = async (index: number) => {
    if (!status?.loaded) return
    try {
      applyStatus(await api.replay.seek(index))
    } catch (seekError) {
      setError(errorMessage(seekError))
    }
  }

  const loaded = status?.loaded ?? false
  const playing = status?.is_playing ?? false
  const total = status?.total_messages ?? 0
  const current = status?.current_index ?? 0
  const progress = total > 0 ? Math.min(100, (current / total) * 100) : 0
  const badge = playing
    ? 'Playing'
    : status?.completed
      ? 'Finished'
      : loaded
        ? 'Loaded'
        : 'Idle'

  return (
    <section className="panel">
      <header className="panel-header">
        <div>
          <h2 className="panel-title">Replay</h2>
          <p className="panel-subtitle">
            Send a saved recording back through the live data channel.
          </p>
        </div>
        <span
          className={`panel-badge ${playing ? 'playing' : loaded ? 'ok' : 'idle'}`}
        >
          {badge}
        </span>
      </header>

      <div className="field-row">
        <div className="field">
          <label htmlFor="replay-file">Recording</label>
          <select
            id="replay-file"
            value={filename}
            onChange={(event) => setFilename(event.target.value)}
            disabled={busy || recordings.length === 0}
          >
            {recordings.length === 0 ? (
              <option value="">No recordings available</option>
            ) : (
              recordings.map((item) => (
                <option key={item.filename} value={item.filename}>
                  {item.filename}
                </option>
              ))
            )}
          </select>
        </div>

        <button
          type="button"
          className="button"
          onClick={() => void load()}
          disabled={busy || !filename}
        >
          Load
        </button>
        <button
          type="button"
          className="button"
          onClick={() => void refresh()}
          disabled={busy}
        >
          Refresh
        </button>
      </div>

      {filename ? (
        <p className="panel-note">
          {(() => {
            const selected = recordings.find((item) => item.filename === filename)
            return selected
              ? `${selected.format.toUpperCase()} · ${formatDateTime(selected.modified)}`
              : ''
          })()}
        </p>
      ) : null}

      <div className="button-row space-between">
        <div className="field field-narrow">
          <label htmlFor="replay-speed">Speed</label>
          <select
            id="replay-speed"
            value={speed}
            onChange={(event) => setSpeed(Number(event.target.value))}
            disabled={busy || playing}
          >
            {SPEEDS.map((value) => (
              <option key={value} value={value}>
                {value}×
              </option>
            ))}
          </select>
        </div>

        <div className="button-row">
          {playing ? (
            <button
              type="button"
              className="button"
              onClick={() => void pause()}
              disabled={busy}
            >
              {busy ? 'Pausing…' : 'Pause'}
            </button>
          ) : (
            <button
              type="button"
              className="button primary"
              onClick={() => void start()}
              disabled={busy || !loaded}
            >
              {busy
                ? 'Starting…'
                : status?.completed
                  ? 'Replay again'
                  : 'Play'}
            </button>
          )}
          <button
            type="button"
            className="button"
            onClick={() => void stop()}
            disabled={busy || !loaded}
          >
            Stop
          </button>
        </div>
      </div>

      <div className="progress-block">
        <div className="progress-track" aria-hidden="true">
          <div className="progress-fill" style={{ width: `${progress}%` }} />
        </div>
        <div className="progress-meta">
          <span className="mono">
            {formatDuration(status?.current_time ?? 0)} /{' '}
            {formatDuration(status?.duration ?? 0)}
          </span>
          <span className="muted">
            {current} / {total} messages
          </span>
        </div>
      </div>

      <input
        className="seek-slider"
        type="range"
        min={0}
        max={Math.max(total - 1, 0)}
        value={Math.min(seekIndex, Math.max(total - 1, 0))}
        onChange={(event) => setSeekIndex(Number(event.target.value))}
        onPointerUp={(event) =>
          void seek(Number(event.currentTarget.value))
        }
        onKeyUp={(event) => void seek(Number(event.currentTarget.value))}
        disabled={!loaded || total === 0}
        aria-label="Replay position"
      />

      {error || status?.error ? (
        <p className="error">{error || status?.error}</p>
      ) : null}

      {status?.filename ? (
        <p className="panel-note mono">Loaded: {status.filename}</p>
      ) : null}
    </section>
  )
}
