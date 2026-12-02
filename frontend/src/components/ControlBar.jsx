export default function ControlBar({
    dataSource,
    setDataSource,
    protocol,
    setProtocol,
    usbPort,
    setUsbPort,
    baudRate,
    setBaudRate,
    logFile,
    setLogFile,
    recordings = [],
    isScanningRecordings = false,
    onRefreshRecordings,
    isRunning,
    setIsRunning,
    onOpenPalette,
    layoutLocked,
    availablePorts = [],
    isScanning = false,
    onRefreshPorts,
    onClearAll,
    isClearingAll = false,
    liveElapsedSec = 0,
    replayDeltaSec = 0,
    replayTotalSec = 0,
    recordingName = "",
    setRecordingName = () => {},
}) {
    const portPath = port => (typeof port === "string" ? port : port?.path ?? "");
    const portLabel = port =>
        typeof port === "string" ? port : `${port.path}${port.manufacturer ? ` (${port.manufacturer})` : ""}`;
    const portOptions = availablePorts.slice();
    if (usbPort && !portOptions.some(port => portPath(port) === usbPort)) {
        portOptions.unshift({ path: usbPort });
    }

    const handleToggleRun = () => {
        setIsRunning(!isRunning);
    };

    const formatDelta = seconds => {
        if (seconds == null || isNaN(seconds)) return "0:00.000";
        const m = Math.floor(seconds / 60);
        const s = Math.floor(seconds % 60);
        const ms = Math.round((seconds % 1) * 1000);
        return `${m}:${String(s).padStart(2, "0")}.${String(ms).padStart(3, "0")}`;
    };

    const isLive = dataSource === "live";
    const deltaDisplay = isLive
        ? `Δ ${formatDelta(liveElapsedSec)}`
        : `Δ ${formatDelta(replayDeltaSec)} / ${formatDelta(replayTotalSec)}`;
    const deltaTitle = isLive
        ? isRunning
            ? "Recording elapsed time"
            : "Recording elapsed time (last recording, frozen)"
        : "Replay position (log-file delta time)";

    return (
        <div className="control-bar">
            {/* Data Source Selection */}
            <div className="control-group">
                <span className="control-label">Data Source:</span>
                <div className="radio-group">
                    <label className={`radio-option ${dataSource === "live" ? "active" : ""}`} htmlFor="live-data">
                        <input
                            type="radio"
                            id="live-data"
                            value="live"
                            checked={dataSource === "live"}
                            onChange={e => setDataSource(e.target.value)}
                        />
                        <span>Live Data</span>
                    </label>
                    <label className={`radio-option ${dataSource === "log" ? "active" : ""}`} htmlFor="log-file">
                        <input
                            type="radio"
                            id="log-file"
                            value="log"
                            checked={dataSource === "log"}
                            onChange={e => setDataSource(e.target.value)}
                        />
                        <span>Replay Log</span>
                    </label>
                </div>
            </div>

            {/* Protocol Selection */}
            <div className="control-group">
                <span className="control-label">Protocol:</span>
                <div className="radio-group">
                    <label className={`radio-option ${protocol === "can" ? "active" : ""}`} htmlFor="proto-can">
                        <input
                            type="radio"
                            id="proto-can"
                            value="can"
                            checked={protocol === "can"}
                            onChange={e => setProtocol(e.target.value)}
                        />
                        <span>CAN</span>
                    </label>
                    <label className={`radio-option ${protocol === "csv" ? "active" : ""}`} htmlFor="proto-csv">
                        <input
                            type="radio"
                            id="proto-csv"
                            value="csv"
                            checked={protocol === "csv"}
                            onChange={e => setProtocol(e.target.value)}
                        />
                        <span>CSV</span>
                    </label>
                </div>
            </div>

            {/* USB Port Selection for Live Data */}
            {dataSource === "live" && (
                <div className="control-group">
                    <label htmlFor="usb-port" className="control-label">
                        USB Port:
                    </label>
                    <div className="usb-port-selector">
                        <select
                            id="usb-port"
                            className="control-select"
                            value={usbPort || ""}
                            onChange={e => setUsbPort(e.target.value)}
                            disabled={isScanning}
                        >
                            <option value="">-- Select a port --</option>
                            {isScanning ? (
                                <option value="">Scanning for ports...</option>
                            ) : portOptions.length === 0 ? (
                                <option value="">No ports found</option>
                            ) : (
                                portOptions.map(port => (
                                    <option key={portPath(port)} value={portPath(port)}>
                                        {portLabel(port)}
                                    </option>
                                ))
                            )}
                        </select>
                        <button
                            className="refresh-button"
                            onClick={onRefreshPorts}
                            disabled={isScanning}
                            title="Refresh port list"
                        >
                            🔄
                        </button>
                    </div>
                    {usbPort && <div className="port-info">Connected to: {usbPort}</div>}
                </div>
            )}

            {/* Baud Rate Selection for Live Data */}
            {dataSource === "live" && (
                <div className="control-group">
                    <label htmlFor="baud-rate" className="control-label">
                        Baud Rate (beta):
                    </label>
                    <select
                        id="baud-rate"
                        className="control-select control-select-narrow"
                        value={baudRate}
                        onChange={e => setBaudRate(parseInt(e.target.value))}
                    >
                        <option value={9600}>9600</option>
                        <option value={19200}>19200</option>
                        <option value={38400}>38400</option>
                        <option value={57600}>57600</option>
                        <option value={115200}>115200</option>
                        <option value={230400}>230400</option>
                    </select>
                </div>
            )}

            {/* Log File Selection for Replay */}
            {dataSource === "log" && (
                <div className="control-group">
                    <label htmlFor="log-file-input" className="control-label">
                        Log File:
                    </label>
                    <select
                        id="log-file-input"
                        className="control-select"
                        value={logFile || ""}
                        onChange={event => setLogFile(event.target.value)}
                        disabled={isScanningRecordings}
                    >
                        {recordings.length === 0 ? (
                            <option value="">{isScanningRecordings ? "Scanning…" : "No recordings found"}</option>
                        ) : (
                            <>
                                <option value="">-- Select a recording --</option>
                                {recordings.map(item => (
                                    <option key={item.filename} value={item.filename}>
                                        {item.filename}
                                    </option>
                                ))}
                            </>
                        )}
                    </select>
                    <button
                        className="refresh-button"
                        onClick={onRefreshRecordings}
                        disabled={isScanningRecordings}
                        title="Refresh recording list"
                    >
                        🔄
                    </button>
                </div>
            )}

            {/* Record / Replay transport — in live mode this only toggles file
            recording; the app is always listening in the background. */}
            <div className="control-group">
                <button
                    className={`control-button ${isRunning ? "primary" : ""}`}
                    onClick={handleToggleRun}
                    disabled={
                        dataSource === "live" && !usbPort.trim()
                            ? true
                            : dataSource === "log" && !logFile
                              ? true
                              : false
                    }
                    title={
                        dataSource === "live"
                            ? isRunning
                                ? "Stop recording (listening continues)"
                                : "Start recording (already listening)"
                            : isRunning
                              ? "Pause replay"
                              : "Start replay"
                    }
                    style={
                        dataSource === "live" && isRunning
                            ? { background: "#c0392b", borderColor: "#c0392b", color: "#fff" }
                            : undefined
                    }
                >
                    {dataSource === "live" ? (isRunning ? "■ Stop" : "● Record") : isRunning ? "⏸ Pause" : "▶ Start"}
                </button>
                {isLive && isRunning && (
                    <input
                        type="text"
                        className="control-input recording-name"
                        value={recordingName}
                        onChange={event => setRecordingName(event.target.value)}
                        placeholder="File name (optional)"
                        title="Name to use when recording stops. Leave blank to keep the timestamp name."
                        aria-label="Recording file name"
                        maxLength={120}
                    />
                )}
                <span
                    title={deltaTitle}
                    style={{
                        fontFamily: "monospace",
                        fontSize: 13,
                        fontVariantNumeric: "tabular-nums",
                        color: isLive ? (isRunning ? "#ff6b6b" : "#8f94b5") : "#8f94b5",
                        background: "rgba(255,255,255,0.04)",
                        border: "1px solid rgba(255,255,255,0.08)",
                        borderRadius: 8,
                        padding: "8px 10px",
                        minWidth: isLive ? 110 : 190,
                        textAlign: "center",
                        whiteSpace: "nowrap",
                    }}
                >
                    {isLive && isRunning ? "● " : ""}
                    {deltaDisplay}
                </span>
                <button
                    className="control-button"
                    onClick={onClearAll}
                    disabled={isClearingAll}
                    title="Clear graphs + serial and start a new recording"
                >
                    {isClearingAll ? "⏳ Clearing…" : "🧹 Clear All"}
                </button>
            </div>

            <div className="control-group control-group-right">
                <a
                    className="control-button files-link"
                    href="/files"
                    target="_blank"
                    rel="noopener noreferrer"
                    title="Browse and download server files (opens in a new tab)"
                >
                    📁 Files
                </a>
                <button className="control-button" onClick={onOpenPalette} title="Open layout editor">
                    ✎ Layout Editor
                </button>
                <span
                    className={`layout-lock-indicator ${layoutLocked ? "locked" : "unlocked"}`}
                    aria-label={layoutLocked ? "Layout locked" : "Layout unlocked"}
                    title={layoutLocked ? "Layout locked" : "Layout unlocked"}
                >
                    {layoutLocked ? "🔒" : "🔓"}
                </span>
            </div>
        </div>
    );
}
