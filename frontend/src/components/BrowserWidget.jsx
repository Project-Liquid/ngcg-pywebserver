import { useMemo, useState } from "react";
import { normalizeBrowserUrl } from "../utils/browserUrl";
import "./BrowserWidget.css";

/**
 * Web port of the original Electron <webview> browser widget.
 *
 * Browsers cannot embed arbitrary pages the way Electron can, so this uses a
 * plain iframe. Sites that set X-Frame-Options / frame-ancestors will refuse
 * to load; the widget still shows the configured URL and offers a reload.
 */
export default function BrowserWidget({ shape }) {
    const displayName = shape?.name || "Browser";
    const configuredUrl = typeof shape?.url === "string" ? shape.url.trim() : "";
    const normalizedUrl = useMemo(() => normalizeBrowserUrl(configuredUrl), [configuredUrl]);
    const [reloadKey, setReloadKey] = useState(0);
    const [isLoading, setIsLoading] = useState(Boolean(normalizedUrl));

    const reload = () => {
        if (!normalizedUrl) return;
        setIsLoading(true);
        setReloadKey(key => key + 1);
    };

    const header = (
        <div className="browser-widget-header">
            <div className="browser-widget-title">
                <div className="widget-name">{displayName}</div>
                <div className="browser-widget-url" title={normalizedUrl}>
                    {normalizedUrl || "No URL configured"}
                </div>
            </div>
            {isLoading && normalizedUrl && <div className="browser-widget-status">Loading…</div>}
            <button
                type="button"
                className="browser-widget-action"
                onMouseDown={event => event.stopPropagation()}
                onClick={reload}
                disabled={!normalizedUrl}
                title="Reload page"
                aria-label="Reload page"
            >
                ⟳
            </button>
        </div>
    );

    if (!normalizedUrl) {
        return (
            <div className="browser-widget fill">
                {header}
                <div className="browser-widget-empty">
                    <div className="browser-widget-empty-icon">🌐</div>
                    <div className="browser-widget-empty-title">
                        {configuredUrl ? "Invalid URL" : "No URL configured"}
                    </div>
                    <div className="browser-widget-empty-hint">
                        {configuredUrl
                            ? `“${configuredUrl}” is not a valid HTTP or HTTPS address.`
                            : "Right-click the widget and choose Edit, or select it and press E, to set the page URL."}
                    </div>
                </div>
            </div>
        );
    }

    return (
        <div className="browser-widget fill">
            {header}
            <div className="browser-widget-content">
                <iframe
                    key={`${normalizedUrl}-${reloadKey}`}
                    className="browser-widget-view"
                    src={normalizedUrl}
                    title={displayName}
                    onLoad={() => setIsLoading(false)}
                    referrerPolicy="no-referrer"
                    allow="fullscreen; autoplay; clipboard-read; clipboard-write"
                />
            </div>
        </div>
    );
}
