import { useEffect, useState } from 'react'
import { api } from '../services/api'
import { websocket } from '../services/websocket'

/**
 * Track whether the server has a serial port open.
 *
 * The first value comes from HTTP because the WebSocket only broadcasts
 * serial-status changes after a browser connects. After that, the shared
 * WebSocket keeps this hook up to date.
 */
export function useSerialConnection(): boolean {
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    let active = true

    api.serial
      .getInfo()
      .then((info) => {
        if (active) setConnected(info.connected)
      })
      .catch(() => {
        // The status will correct itself on the next WebSocket update.
      })

    const unsubscribe = websocket.onSerialStatus((status) => {
      setConnected(status.connected)
    })

    return () => {
      active = false
      unsubscribe()
    }
  }, [])

  return connected
}

export default useSerialConnection
