import { useCallback, useEffect, useState } from 'react'
import {
  api,
  type DatastreamMode,
  type DatastreamsStatus,
} from '../services/api'
import { errorMessage } from '../services/errors'
import { websocket } from '../services/websocket'

const MODE_LABELS: Record<DatastreamMode, string> = {
  can: 'CAN / CRTD',
  csv: 'CSV',
}

const MODE_HINTS: Record<DatastreamMode, string> = {
  can: 'time, frame, CAN ID, then one stream per data byte',
  csv: 'time, then datapoint 1, datapoint 2, …',
}

function namesFromStatus(status: DatastreamsStatus): Record<string, string> {
  return Object.fromEntries(
    status.streams.map((stream) => [stream.key, stream.custom_name]),
  )
}

/**
 * Configure the names of auto-detected CSV/CRTD fields.
 *
 * The dashboard and raw serial widgets still consume the original raw
 * `serial_data` messages. This panel only names the server-side datastreams so
 * the same field can be addressed consistently later.
 */
export default function DatastreamPanel() {
  const [mode, setMode] = useState<DatastreamMode>('can')
  const [status, setStatus] = useState<DatastreamsStatus | null>(null)
  const [names, setNames] = useState<Record<string, string>>({})
  const [dirty, setDirty] = useState(false)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const applyStatus = useCallback(
    (next: DatastreamsStatus, keepNames = false) => {
      setStatus(next)
      if (!keepNames) {
        setNames(namesFromStatus(next))
        setDirty(false)
      }
    },
    [],
  )

  const load = useCallback(
    async (nextMode?: DatastreamMode) => {
      setLoading(true)
      setError('')
      try {
        const next = await api.datastreams.get(nextMode)
        setMode(next.mode)
        applyStatus(next)
      } catch (loadError) {
        setError(errorMessage(loadError))
      } finally {
        setLoading(false)
      }
    },
    [applyStatus],
  )

  useEffect(() => {
    // Load the active mode first; live updates arrive over the WebSocket.
    // oxlint-disable-next-line react/set-state-in-effect
    void load()
  }, [load])

  useEffect(() => {
    return websocket.onDatastreamsStatus((message) => {
      if (message.mode !== mode) {
        setStatus((current) =>
          current ? { ...current, active_mode: message.active_mode } : current,
        )
        return
      }
      applyStatus(message, dirty)
    })
  }, [mode, dirty, applyStatus])

  const changeMode = async (nextMode: DatastreamMode) => {
    if (nextMode === mode) return
    if (dirty && !window.confirm('Discard unsaved datastream names?')) return
    await load(nextMode)
  }

  const changeName = (key: string, value: string) => {
    setNames((current) => ({ ...current, [key]: value.slice(0, 64) }))
    setDirty(true)
  }

  const useDefaults = () => {
    setNames(
      Object.fromEntries(
        (status?.streams ?? []).map((stream) => [stream.key, '']),
      ),
    )
    setDirty(true)
  }

  const save = async () => {
    setSaving(true)
    setError('')
    try {
      const next = await api.datastreams.save(mode, names)
      applyStatus(next)
    } catch (saveError) {
      setError(errorMessage(saveError))
    } finally {
      setSaving(false)
    }
  }

  const streams = status?.streams ?? []
  const active = status?.active_mode === mode

  return (
    <section className="panel datastream-panel" aria-label="Datastream names">
      <header className="panel-header">
        <div>
          <h2 className="panel-title">Datastreams</h2>
          <p className="panel-subtitle">
            Name each field detected from raw CSV or CRTD data. Blank names use
            the default. The dashboard still reads raw serial data unchanged.
          </p>
        </div>
        <span className={`panel-badge ${active ? 'ok' : 'idle'}`}>
          {status ? `${streams.length} detected` : 'Detecting…'}
        </span>
      </header>

      <div className="button-row space-between">
        <div className="segmented" role="group" aria-label="Datastream mode">
          {(Object.keys(MODE_LABELS) as DatastreamMode[]).map((value) => (
            <button
              key={value}
              type="button"
              className={`segment ${mode === value ? 'active' : ''}`}
              onClick={() => void changeMode(value)}
              disabled={loading || saving}
            >
              {MODE_LABELS[value]}
            </button>
          ))}
        </div>

        <div className="button-row">
          <button
            type="button"
            className="button"
            onClick={useDefaults}
            disabled={loading || saving || streams.length === 0}
          >
            Clear names
          </button>
          <button
            type="button"
            className="button primary"
            onClick={() => void save()}
            disabled={loading || saving || streams.length === 0 || !dirty}
          >
            {saving ? 'Saving…' : 'Save names'}
          </button>
        </div>
      </div>

      {status && !active ? (
        <p className="panel-note">
          Active data is in {MODE_LABELS[status.active_mode]}. Showing saved{' '}
          {MODE_LABELS[mode]} fields.
        </p>
      ) : null}

      {error ? <p className="error">{error}</p> : null}

      {streams.length === 0 ? (
        <p className="panel-note">
          No {MODE_LABELS[mode]} fields detected yet. Send live data or play a
          recording; fields appear automatically as{' '}
          {MODE_HINTS[mode]}.
        </p>
      ) : (
        <div className="datastream-list">
          {streams.map((stream) => (
            <div key={stream.key} className="datastream-item">
              <div className="datastream-meta">
                <span className="datastream-key mono">
                  #{stream.index + 1} · {stream.key}
                </span>
                <span className="datastream-detail">
                  Default: {stream.default_name}
                </span>
              </div>
              <input
                className="datastream-input"
                type="text"
                value={names[stream.key] ?? ''}
                placeholder={stream.default_name}
                maxLength={64}
                disabled={loading || saving}
                aria-label={`Name for ${stream.key}`}
                onChange={(event) =>
                  changeName(stream.key, event.target.value)
                }
              />
            </div>
          ))}
        </div>
      )}

      <p className="panel-note">
        Names are stored on the server in{' '}
        <span className="mono">data/datastreams.json</span>. New fields use
        their default names until you rename them.
      </p>
    </section>
  )
}
