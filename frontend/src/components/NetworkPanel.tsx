import { useEffect, useState } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import { api, type NetworkInfo } from '../services/api'
import { errorMessage } from '../services/errors'

export default function NetworkPanel() {
  const [info, setInfo] = useState<NetworkInfo | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false

    api.network
      .getInfo()
      .then((next) => {
        if (cancelled) return
        setInfo(next)
        setError('')
      })
      .catch((nextError: unknown) => {
        if (cancelled) return
        setError(errorMessage(nextError))
      })

    return () => {
      cancelled = true
    }
  }, [])

  const primaryUrl = info?.primary_url ?? null
  const otherUrls = info?.urls.slice(1) ?? []

  return (
    <section
      className="panel network-panel"
      aria-label="Connect from another device"
    >
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Open from another device</h2>
          <p className="panel-subtitle">
            Scan the code with a phone or tablet on the same network.
          </p>
        </div>
        <span className="panel-badge">LAN</span>
      </div>

      {primaryUrl ? (
        <div className="network-content">
          <div className="network-qr">
            <QRCodeSVG
              value={primaryUrl}
              size={168}
              level="M"
              marginSize={2}
              bgColor="#ffffff"
              fgColor="#10141c"
              title={`QR code for ${primaryUrl}`}
            />
          </div>
          <div className="network-details">
            <span className="network-label">Network URL</span>
            <a className="network-url mono" href={primaryUrl}>
              {primaryUrl}
            </a>
            {otherUrls.length > 0 && (
              <div className="network-extra">
                <span className="network-label">Other addresses</span>
                <ul className="network-url-list">
                  {otherUrls.map((url) => (
                    <li key={url}>
                      <a className="mono" href={url}>
                        {url}
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <p className="panel-note">
              {info?.served_on_loopback
                ? 'You are viewing this page on the server itself. If a scanned device cannot connect, restart the server with --host 0.0.0.0.'
                : 'Other devices must be on the same network. The server must listen on the network interface, for example with --host 0.0.0.0.'}
            </p>
          </div>
        </div>
      ) : (
        <p className={error ? 'error' : 'panel-note'}>
          {error ||
            (info
              ? 'No network address was detected. Check that this computer is connected to a network.'
              : 'Detecting the network address…')}
        </p>
      )}
    </section>
  )
}
