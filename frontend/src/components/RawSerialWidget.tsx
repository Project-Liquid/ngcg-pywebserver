import { useEffect, useRef, useState } from 'react'
import {
  websocket,
  type SerialDataMessage,
  type WebSocketState,
} from '../services/websocket'
import { CLEAR_ALL_EVENT } from '../utils/clearAll'
import './RawSerialWidget.css'

const MAX_LINES = 100

interface SerialLine {
  id: number
  time: string
  data: string
}

interface RawSerialWidgetProps {
  isRunning?: boolean
  dataSource?: 'live' | 'log'
}

function formatTimestamp(timestamp: string): string {
  const date = new Date(timestamp)
  return Number.isNaN(date.getTime()) ? timestamp : date.toLocaleTimeString()
}

function statusLabel(state: WebSocketState): string {
  if (state === 'connected') return '● Live'
  if (state === 'connecting') return '◌ Connecting'
  return '○ Offline'
}

/**
 * Live serial feed, ported from the original RawSerialWidget.
 *
 * This replaces the old `window.electronAPI.onSerialData(...)` usage with a
 * subscription to the FastAPI WebSocket. Recording and replay both feed the
 * same `serial_data` messages, so this widget shows either source.
 */
export default function RawSerialWidget({
  isRunning = true,
  dataSource = 'live',
}: RawSerialWidgetProps) {
  const [lines, setLines] = useState<SerialLine[]>([])
  const [autoScroll, setAutoScroll] = useState(true)
  const [connection, setConnection] = useState<WebSocketState>(websocket.state)
  const [replayProgress, setReplayProgress] = useState({
    current: 0,
    total: 0,
  })
  const contentRef = useRef<HTMLDivElement>(null)
  const nextId = useRef(0)

  useEffect(() => {
    // Replaces window.electronAPI.onSerialData(...) from the original widget.
    const unsubscribeData = websocket.onSerialData(
      (message: SerialDataMessage) => {
        setLines((previous) => {
          const next = [
            ...previous,
            {
              id: nextId.current++,
              time: formatTimestamp(message.timestamp),
              data: message.data,
            },
          ]
          return next.slice(-MAX_LINES)
        })
      },
    )
    const unsubscribeState = websocket.onStateChange(setConnection)
    const unsubscribeReplay = websocket.onReplayStatus((status) => {
      setReplayProgress({
        current: status.current_index,
        total: status.total_messages,
      })
    })
    websocket.connect()

    return () => {
      unsubscribeData()
      unsubscribeState()
      unsubscribeReplay()
    }
  }, [])

  useEffect(() => {
    const handleClearAll = () => setLines([])
    window.addEventListener(CLEAR_ALL_EVENT, handleClearAll)
    return () => window.removeEventListener(CLEAR_ALL_EVENT, handleClearAll)
  }, [])

  useEffect(() => {
    if (autoScroll && contentRef.current) {
      contentRef.current.scrollTop = contentRef.current.scrollHeight
    }
  }, [lines, autoScroll])

  const badgeClass =
    dataSource === 'log'
      ? 'replaying'
      : connection === 'connected'
        ? 'connected'
        : connection === 'connecting'
          ? 'connecting'
          : 'disconnected'

  return (
    <div className="raw-serial-widget fill">
      <div className="widget-header">
        <div className="widget-name">Raw Serial Data</div>
        <div className={`connection-status ${badgeClass}`}>
          {dataSource === 'log'
            ? isRunning
              ? '▶ Replaying'
              : '⏸ Paused'
            : statusLabel(connection)}
        </div>
      </div>

      {dataSource === 'log' && replayProgress.total > 0 && (
        <div className="replay-timeline">
          <div className="timeline-bar">
            <div
              className="timeline-progress"
              style={{
                width: `${(replayProgress.current / replayProgress.total) * 100}%`,
              }}
            />
          </div>
          <div className="timeline-info">
            <span>
              {replayProgress.current} / {replayProgress.total} messages
            </span>
            <span>
              {((replayProgress.current / replayProgress.total) * 100).toFixed(1)}
              %
            </span>
          </div>
        </div>
      )}

      <div className="raw-data-container">
        <div className="raw-data-header">
          <span>Time</span>
          <span>Data</span>
          <button
            type="button"
            className={`lock-button ${autoScroll ? 'active' : ''}`}
            onClick={() => setAutoScroll((value) => !value)}
            title={
              autoScroll
                ? 'Autoscroll locked to bottom (click to unlock)'
                : 'Autoscroll unlocked (click to lock to bottom)'
            }
          >
            {autoScroll ? '🔒 Lock' : '🔓'}
          </button>
          <button
            type="button"
            className="clear-button"
            onClick={() => setLines([])}
            title="Clear data"
          >
            Clear
          </button>
        </div>

        <div className="raw-data-content" ref={contentRef}>
          {lines.length === 0 ? (
            <div className="no-data">
              {dataSource === 'log'
                ? isRunning
                  ? 'Waiting for replay data...'
                  : 'Paused - Click Start to replay'
                : connection === 'connected'
                  ? 'Listening… Waiting for serial data...'
                  : 'Waiting for the server connection...'}
            </div>
          ) : (
            lines.map((line) => (
              <div key={line.id} className="raw-data-line">
                <span className="timestamp">{line.time}</span>
                <span className="data-value">{line.data}</span>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  )
}
