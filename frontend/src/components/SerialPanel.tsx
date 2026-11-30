import { useCallback, useEffect, useState, type KeyboardEvent } from 'react'
import { api } from '../services/api'
import { errorMessage } from '../services/errors'
import { websocket, type SerialStatusMessage } from '../services/websocket'

const BAUD_RATES = [9600, 19200, 38400, 57600, 115200, 230400]
const EMPTY_STATUS: SerialStatusMessage = {
  type: 'serial_status',
  connected: false,
}

export default function SerialPanel() {
  const [ports, setPorts] = useState<string[]>([])
  const [port, setPort] = useState('')
  const [baudRate, setBaudRate] = useState(115200)
  const [status, setStatus] = useState<SerialStatusMessage>(EMPTY_STATUS)
  const [scanning, setScanning] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [appendNewline, setAppendNewline] = useState(true)
  const [lastSent, setLastSent] = useState('')

  const refreshPorts = useCallback(async () => {
    setScanning(true)
    try {
      const list = await api.serial.getPorts()
      setPorts(list)
      setPort((current) =>
        current && list.includes(current) ? current : (list[0] ?? ''),
      )
    } catch (scanError) {
      setError(errorMessage(scanError))
    } finally {
      setScanning(false)
    }
  }, [])

  useEffect(() => {
    // Load the initial state, then follow live serial status messages.
    // oxlint-disable-next-line react/set-state-in-effect
    void refreshPorts()

    api.serial
      .getInfo()
      .then((info) => {
        setStatus({
          type: 'serial_status',
          connected: info.connected,
          port: info.port,
          baud_rate: info.baud_rate,
          error: info.error,
        })
        if (info.port) setPort(info.port)
        if (info.baud_rate) setBaudRate(info.baud_rate)
      })
      .catch((infoError: unknown) => setError(errorMessage(infoError)))

    return websocket.onSerialStatus((nextStatus) => {
      setStatus(nextStatus)
      if (nextStatus.port) setPort(nextStatus.port)
      if (nextStatus.baud_rate) setBaudRate(nextStatus.baud_rate)
    })
  }, [refreshPorts])

  const connect = async () => {
    if (!port) {
      setError('Select a serial port first')
      return
    }

    setBusy(true)
    setError('')
    try {
      const result = await api.serial.connect({ port, baudrate: baudRate })
      setStatus({
        type: 'serial_status',
        connected: result.connected,
        port: result.port,
        baud_rate: result.baudrate,
      })
      setLastSent('')
    } catch (connectError) {
      setError(errorMessage(connectError))
      void refreshPorts()
    } finally {
      setBusy(false)
    }
  }

  const disconnect = async () => {
    setBusy(true)
    setError('')
    try {
      const connected = await api.serial.disconnect()
      setStatus({ type: 'serial_status', connected })
    } catch (disconnectError) {
      setError(errorMessage(disconnectError))
    } finally {
      setBusy(false)
    }
  }

  const send = async () => {
    if (!message) return
    const payload = appendNewline && !message.endsWith('\n') ? `${message}\n` : message

    setBusy(true)
    setError('')
    try {
      const written = await api.serial.send(payload)
      setLastSent(`Sent ${written} byte${written === 1 ? '' : 's'}`)
      setMessage('')
    } catch (sendError) {
      setError(errorMessage(sendError))
    } finally {
      setBusy(false)
    }
  }

  const handleSendKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      void send()
    }
  }

  const connected = status.connected

  return (
    <section className="panel">
      <header className="panel-header">
        <div>
          <h2 className="panel-title">Serial port</h2>
          <p className="panel-subtitle">The one physical connection to the hardware.</p>
        </div>
        <span className={`panel-badge ${connected ? 'ok' : 'idle'}`}>
          {connected ? 'Connected' : 'Disconnected'}
        </span>
      </header>

      <div className="field-row">
        <div className="field">
          <label htmlFor="serial-port">Port</label>
          <select
            id="serial-port"
            value={port}
            onChange={(event) => setPort(event.target.value)}
            disabled={connected || busy || scanning}
          >
            {ports.length === 0 ? (
              <option value="">{scanning ? 'Scanning…' : 'No ports found'}</option>
            ) : (
              ports.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))
            )}
          </select>
        </div>

        <div className="field field-narrow">
          <label htmlFor="baud-rate">Baud rate</label>
          <select
            id="baud-rate"
            value={baudRate}
            onChange={(event) => setBaudRate(Number(event.target.value))}
            disabled={connected || busy}
          >
            {BAUD_RATES.map((rate) => (
              <option key={rate} value={rate}>
                {rate}
              </option>
            ))}
          </select>
        </div>

        <button
          type="button"
          className="button"
          onClick={() => void refreshPorts()}
          disabled={scanning || busy || connected}
        >
          {scanning ? 'Scanning…' : 'Refresh'}
        </button>
      </div>

      <div className="button-row">
        {connected ? (
          <button
            type="button"
            className="button danger"
            onClick={() => void disconnect()}
            disabled={busy}
          >
            {busy ? 'Disconnecting…' : 'Disconnect'}
          </button>
        ) : (
          <button
            type="button"
            className="button primary"
            onClick={() => void connect()}
            disabled={busy || !port}
          >
            {busy ? 'Connecting…' : 'Connect'}
          </button>
        )}
        {status.error ? <span className="error">{status.error}</span> : null}
      </div>

      {error ? <p className="error">{error}</p> : null}

      <div className="panel-divider" />

      <div className="field">
        <label htmlFor="send-data">Send data</label>
        <textarea
          id="send-data"
          rows={2}
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          onKeyDown={handleSendKey}
          placeholder={
            connected
              ? 'Type a message… (Enter sends, Shift+Enter adds a line)'
              : 'Connect a serial port to send'
          }
          spellCheck={false}
          disabled={!connected}
        />
      </div>

      <div className="button-row space-between">
        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={appendNewline}
            onChange={(event) => setAppendNewline(event.target.checked)}
          />
          <span>Append newline</span>
        </label>
        <button
          type="button"
          className="button"
          onClick={() => void send()}
          disabled={!connected || busy || message.length === 0}
        >
          Send
        </button>
      </div>

      {lastSent ? <p className="panel-note">{lastSent}</p> : null}
    </section>
  )
}
