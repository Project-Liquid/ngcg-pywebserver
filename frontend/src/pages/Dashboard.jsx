import { useEffect, useRef, useState } from "react";
import BitfieldWidget from "../components/BitfieldWidget";
import BrowserWidget from "../components/BrowserWidget";
import ControlBar from "../components/ControlBar";
import DischargeCalcWidget, {
    DEFAULT_DISCHARGE_FORMULA,
    DischargeCalcSettings,
} from "../components/DischargeCalcWidget";
import Editor from "../components/Editor";
import FullHistoryGraph from "../components/FullHistoryGraph";
import KeyButtonWidget from "../components/KeyButtonWidget";
import KeySendWidget from "../components/KeySendWidget";
import LinePlotWidget from "../components/LinePlotWidget";
import NumberWidget from "../components/NumberWidget";
import Palette from "../components/Palette";
import RadioWidget from "../components/RadioWidget";
import RawSerialWidget from "../components/RawSerialWidget";
import SendWidget from "../components/SendWidget";
import { CANDataDebugger, CanProcProvider } from "../components/parsers/canproc";
import { CsvProcProvider } from "../components/parsers/csvproc";
import { api } from "../services/api";
import { errorMessage } from "../services/errors";
import { websocket } from "../services/websocket";
import { normalizeBrowserUrl } from "../utils/browserUrl";
import { createConfig, getDefaultConfig, loadConfig, saveConfig, validateConfig } from "../utils/config";
import { emitClearAll } from "../utils/clearAll";
import { parseCSVLog } from "../utils/csvLogParser";
import { parseCRTD } from "../utils/crtdParser";
import { loadCsvAliases, saveCsvAliases } from "../utils/csvAliases";
import "../Dashboard.css";

const GRID_SIZE = 28;

const COMPONENTS = [
    { type: "number", label: "Number", w: 4, h: 3, defaultName: "Number Widget", defaultField: "speed" },
    {
        type: "bitfield",
        label: "Bitfield",
        w: 6,
        h: 6,
        defaultName: "Bitfield Widget",
        defaultField: "",
        defaultBitNames: "",
        defaultBitFormat: "binary",
        defaultBitOrder: "msb-first",
    },
    {
        type: "discharge-calc",
        label: "Discharge Calc",
        w: 4,
        h: 3,
        defaultName: "Discharge Calc Widget",
        defaultField: "",
        defaultInputA: "RPM",
        defaultInputB: "Throttle",
        defaultInputC: "EngineTemp",
        defaultConstantD: 0,
        defaultConstantE: 0,
        defaultFormula: DEFAULT_DISCHARGE_FORMULA,
    },
    { type: "line-plot", label: "Line Plot", w: 8, h: 4, defaultName: "Line Plot Widget", defaultField: "speed" },
    { type: "raw-serial", label: "Raw Serial", w: 8, h: 6, defaultName: "Raw Serial Widget", defaultField: "" },
    {
        type: "browser",
        label: "Browser",
        w: 12,
        h: 8,
        defaultName: "Browser",
        defaultField: "",
        defaultUrl: "https://play.tetris.com/",
    },
    {
        type: "can-data",
        label: "can interpreter",
        w: 10,
        h: 6,
        defaultName: "CAN Data Widget",
        defaultField: "",
    },
    { type: "radio", label: "Radio", w: 6, h: 4, defaultName: "Radio Widget", defaultField: "" },
    { type: "send", label: "Send", w: 8, h: 5, defaultName: "Send Widget", defaultField: "" },
    { type: "key-send", label: "Key Send", w: 6, h: 4, defaultName: "Key Send Widget", defaultField: "" },
    {
        type: "key-button",
        label: "Key Button",
        w: 6,
        h: 4,
        defaultName: "Key Button",
        defaultField: "",
        defaultSendMessage: "A",
        defaultToggleEnabled: true,
    },
];

const SUPPORTED_TYPES = new Set(COMPONENTS.map(c => c.type));

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function isTypingTarget(target) {
    return (
        target instanceof HTMLElement &&
        (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))
    );
}

function emptyPropertiesEditor() {
    return {
        open: false,
        shapeId: null,
        name: "",
        dataField: "",
        sendMessage: "",
        toggleEnabled: true,
        url: "",
        inputA: "",
        inputB: "",
        inputC: "",
        constantD: 0,
        constantE: 0,
        formula: DEFAULT_DISCHARGE_FORMULA,
        bitNames: "",
        bitFormat: "binary",
        bitOrder: "msb-first",
    };
}

function toFiniteNumber(value, fallback = 0) {
    const numeric = typeof value === "number" ? value : Number.parseFloat(value);
    return Number.isFinite(numeric) ? numeric : fallback;
}

function applyWidgetDefaults(shape) {
    const defaults = COMPONENTS.find(c => c.type === shape.type);
    if (!defaults) return shape;
    const out = {
        ...shape,
        name: shape.name || defaults.defaultName,
        dataField: shape.dataField || defaults.defaultField,
    };
    if (defaults.defaultSendMessage !== undefined && (out.sendMessage === undefined || out.sendMessage === null)) {
        out.sendMessage = defaults.defaultSendMessage;
    }
    if (defaults.defaultToggleEnabled !== undefined && (out.toggleEnabled === undefined || out.toggleEnabled === null)) {
        out.toggleEnabled = defaults.defaultToggleEnabled;
    }
    if (defaults.defaultUrl !== undefined && (out.url === undefined || out.url === null)) {
        out.url = defaults.defaultUrl;
    }
    if (defaults.defaultInputA !== undefined && (out.inputA === undefined || out.inputA === null || out.inputA === "")) {
        out.inputA = defaults.defaultInputA;
    }
    if (defaults.defaultInputB !== undefined && (out.inputB === undefined || out.inputB === null || out.inputB === "")) {
        out.inputB = defaults.defaultInputB;
    }
    if (defaults.defaultInputC !== undefined && (out.inputC === undefined || out.inputC === null || out.inputC === "")) {
        out.inputC = defaults.defaultInputC;
    }
    if (defaults.defaultConstantD !== undefined && (out.constantD === undefined || out.constantD === null)) {
        out.constantD = defaults.defaultConstantD;
    }
    if (defaults.defaultConstantE !== undefined && (out.constantE === undefined || out.constantE === null)) {
        out.constantE = defaults.defaultConstantE;
    }
    if (
        defaults.defaultFormula !== undefined &&
        (out.formula === undefined || out.formula === null || out.formula === "")
    ) {
        out.formula = defaults.defaultFormula;
    }
    if (defaults.defaultBitNames !== undefined && (out.bitNames === undefined || out.bitNames === null)) {
        out.bitNames = defaults.defaultBitNames;
    }
    if (defaults.defaultBitFormat !== undefined && (out.bitFormat === undefined || out.bitFormat === null)) {
        out.bitFormat = defaults.defaultBitFormat;
    }
    if (defaults.defaultBitOrder !== undefined && (out.bitOrder === undefined || out.bitOrder === null)) {
        out.bitOrder = defaults.defaultBitOrder;
    }
    return out;
}

function formatTimestamp(seconds) {
    if (seconds == null || isNaN(seconds)) return "0:00.000";
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    const ms = Math.round((seconds % 1) * 1000);
    return `${m}:${String(s).padStart(2, "0")}.${String(ms).padStart(3, "0")}`;
}

// ---------------------------------------------------------------------------
// ReplayBar — transport controls shown in log mode
// ---------------------------------------------------------------------------

function ReplayBar({
    replayInfo,
    replayCurrentIndex,
    isRunning,
    onPlayPause,
    onSeek,
    onStepForward,
    onStepBackward,
    onShowFullHistory,
}) {
    const total = replayInfo?.messages?.length ?? 0;
    const currentTs = replayInfo?.messages?.[Math.min(replayCurrentIndex, total - 1)]?.timestamp ?? 0;
    const totalTs = replayInfo?.messages?.[total - 1]?.timestamp ?? 0;

    const btn = (disabled, active) => ({
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        width: 32,
        height: 32,
        borderRadius: 6,
        border: `1px solid ${active ? "#2e5c3a" : "#3a3a3a"}`,
        background: active ? "#1e3a2a" : disabled ? "#1a1a1a" : "#252525",
        color: active ? "#4caf72" : disabled ? "#444" : "#ccc",
        cursor: disabled ? "not-allowed" : "pointer",
        fontSize: 14,
        flexShrink: 0,
        transition: "background 0.15s, color 0.15s",
    });

    return (
        <div
            style={{
                display: "flex",
                alignItems: "center",
                gap: 10,
                padding: "6px 14px",
                background: "#141414",
                borderBottom: "1px solid #2a2a2a",
                fontFamily: "monospace",
                userSelect: "none",
            }}
        >
            <button
                title="Step backward (← arrow)"
                style={btn(replayCurrentIndex <= 0, false)}
                disabled={replayCurrentIndex <= 0}
                onClick={onStepBackward}
            >
                ⏮
            </button>

            <button
                title={isRunning ? "Pause (Space)" : "Play (Space)"}
                style={btn(total === 0, isRunning)}
                disabled={total === 0}
                onClick={onPlayPause}
            >
                {isRunning ? "⏸" : "▶"}
            </button>

            <button
                title="Step forward (→ arrow)"
                style={btn(replayCurrentIndex >= total - 1, false)}
                disabled={replayCurrentIndex >= total - 1}
                onClick={onStepForward}
            >
                ⏭
            </button>

            <span style={{ fontSize: 11, color: "#888", minWidth: 88, textAlign: "right" }}>
                {formatTimestamp(currentTs)}
            </span>

            <input
                type="range"
                min={0}
                max={Math.max(total - 1, 1)}
                step={1}
                value={replayCurrentIndex}
                onChange={e => onSeek(Number(e.target.value))}
                style={{ flex: 1, accentColor: "#4caf72", cursor: "pointer", height: 4 }}
            />

            <span style={{ fontSize: 11, color: "#555", minWidth: 88 }}>{formatTimestamp(totalTs)}</span>

            <span style={{ fontSize: 11, color: "#555", minWidth: 96, textAlign: "right" }}>
                {replayCurrentIndex} / {total}
            </span>

            <button
                title="Show full-file history graph"
                style={{ ...btn(total === 0, false), width: "auto", padding: "0 10px", fontSize: 12 }}
                disabled={total === 0}
                onClick={onShowFullHistory}
            >
                📈 Full history
            </button>
        </div>
    );
}

function renderComponent(shape, runtimeState = {}) {
    const mode = runtimeState.protocol === "csv" ? "csv" : "can";
    const csvAliases = runtimeState.csvAliases ?? {};
    const onCsvAliasChange = runtimeState.onCsvAliasChange;
    switch (shape.type) {
        case "number":
            return <NumberWidget shape={shape} mode={mode} csvAliases={csvAliases} onCsvAliasChange={onCsvAliasChange} />;
        case "bitfield":
            return (
                <BitfieldWidget
                    key={`bitfield-${shape.id}-${shape.dataField}`}
                    shape={shape}
                    mode={mode}
                    csvAliases={csvAliases}
                    onCsvAliasChange={onCsvAliasChange}
                />
            );
        case "discharge-calc":
            return (
                <DischargeCalcWidget shape={shape} mode={mode} csvAliases={csvAliases} onCsvAliasChange={onCsvAliasChange} />
            );
        case "line-plot":
            return (
                <LinePlotWidget
                    shape={shape}
                    mode={mode}
                    csvAliases={csvAliases}
                    onCsvAliasChange={onCsvAliasChange}
                    isRecording={runtimeState.isRecording ?? false}
                    recordingSession={runtimeState.recordingSession ?? 0}
                    dataSource={runtimeState.dataSource}
                />
            );
        case "raw-serial":
            return <RawSerialWidget isRunning={runtimeState.isRunning} dataSource={runtimeState.dataSource} />;
        case "browser":
            return <BrowserWidget key={`browser-${shape.id}-${shape.url}`} shape={shape} />;
        case "can-data":
            return <CANDataDebugger />;
        case "radio":
            return <RadioWidget />;
        case "send":
            return <SendWidget />;
        case "key-send":
            return <KeySendWidget />;
        case "key-button":
            return <KeyButtonWidget shape={shape} />;
        default:
            return <div className="fallback-block">Unsupported widget</div>;
    }
}

// ---------------------------------------------------------------------------
// Dashboard
// ---------------------------------------------------------------------------

function Dashboard() {
    const [shapes, setShapes] = useState([]);
    const [selectedId, setSelectedId] = useState(null);
    const [panX, setPanX] = useState(0);
    const [panY, setPanY] = useState(0);
    const [zoom, setZoom] = useState(1);
    const [paletteOpen, setPaletteOpen] = useState(false);
    const [dataSource, setDataSource] = useState("live");
    const [protocol, setProtocol] = useState("can");
    const [usbPort, setUsbPort] = useState("");
    const [baudRate, setBaudRate] = useState(115200);
    const [availablePorts, setAvailablePorts] = useState([]);
    const [isScanning, setIsScanning] = useState(false);
    const [recordings, setRecordings] = useState([]);
    const [isScanningRecordings, setIsScanningRecordings] = useState(false);
    const [logFile, setLogFile] = useState("");
    const [csvAliases, setCsvAliases] = useState(() => loadCsvAliases());

    const [recordingActive, setRecordingActive] = useState(false);
    const [recordingName, setRecordingName] = useState("");
    const [liveElapsedSec, setLiveElapsedSec] = useState(0);
    const liveStartRef = useRef(null);
    const liveTimerRef = useRef(null);
    const [recordingSession, setRecordingSession] = useState(0);
    const prevRecordingActiveRef = useRef(false);
    const prevProtocolRef = useRef(protocol);

    const [isClearingAll, setIsClearingAll] = useState(false);
    const [fullHistoryOpen, setFullHistoryOpen] = useState(false);
    const [replayStatus, setReplayStatus] = useState(null);
    const [replayInfo, setReplayInfo] = useState(null);
    const [layoutLocked, setLayoutLocked] = useState(false);
    const [contextMenu, setContextMenu] = useState(null);
    const [propertiesEditor, setPropertiesEditor] = useState(emptyPropertiesEditor);
    const [error, setError] = useState("");
    const [serialReady, setSerialReady] = useState(false);

    const isRunning = dataSource === "live" ? recordingActive : Boolean(replayStatus?.is_playing);
    const isRecording = dataSource === "live" && recordingActive && Boolean(usbPort?.trim());

    function updateCsvAlias(key, value) {
        setCsvAliases(prev => {
            const next = { ...prev, [key]: typeof value === "string" ? value.slice(0, 40) : "" };
            saveCsvAliases(next);
            return next;
        });
    }

    // ---------------------------------------------------------------------------
    // Initial server state + WebSocket listeners
    // ---------------------------------------------------------------------------

    useEffect(() => {
        websocket.connect();
        return () => websocket.disconnect();
    }, []);

    useEffect(() => {
        let cancelled = false;

        async function loadInitialState() {
            const [portsResult, infoResult, recordingResult, replayResult] = await Promise.allSettled([
                api.serial.getPorts(),
                api.serial.getInfo(),
                api.recording.getStatus(),
                api.replay.getStatus(),
            ]);
            if (cancelled) return;

            if (portsResult.status === "fulfilled") {
                const ports = portsResult.value;
                setAvailablePorts(ports);
                if (ports.length === 1) setUsbPort(current => current || ports[0]);
            } else {
                setError(errorMessage(portsResult.reason));
            }

            if (infoResult.status === "fulfilled") {
                const info = infoResult.value;
                if (info.port) setUsbPort(info.port);
                if (info.baud_rate) setBaudRate(info.baud_rate);
            }

            if (recordingResult.status === "fulfilled") {
                const status = recordingResult.value;
                setRecordingActive(status.active);
                if (status.active) {
                    if (status.format) {
                        setProtocol(status.format);
                        prevProtocolRef.current = status.format;
                    }
                    liveStartRef.current = status.started_at ? Date.parse(status.started_at) : Date.now();
                    if (Number.isFinite(liveStartRef.current)) {
                        setLiveElapsedSec(Math.max(0, (Date.now() - liveStartRef.current) / 1000));
                    }
                    setRecordingSession(session => session + 1);
                }
            }

            if (replayResult.status === "fulfilled") {
                const status = replayResult.value;
                setReplayStatus(status);
                if (status.loaded && status.filename) setLogFile(status.filename);
            }

            setSerialReady(true);
        }

        void loadInitialState();
        return () => {
            cancelled = true;
        };
    }, []);

    useEffect(() => {
        const unsubscribeRecording = websocket.onRecordingStatus(message => {
            const active = Boolean(message.active);
            setRecordingActive(active);
            if (active && (message.format === "can" || message.format === "csv")) {
                setProtocol(message.format);
                prevProtocolRef.current = message.format;
            }
            if (active && !prevRecordingActiveRef.current) {
                liveStartRef.current = Date.now();
                setLiveElapsedSec(0);
                setRecordingSession(session => session + 1);
            }
            prevRecordingActiveRef.current = active;
        });

        const unsubscribeReplay = websocket.onReplayStatus(message => {
            setReplayStatus({
                loaded: message.loaded,
                filename: message.filename ?? null,
                format: message.format ?? null,
                is_playing: message.is_playing,
                current_index: message.current_index,
                total_messages: message.total_messages,
                playback_speed: message.playback_speed,
                completed: message.completed,
                duration: message.duration ?? 0,
                current_time: message.current_time ?? 0,
                error: message.error ?? null,
            });
        });

        return () => {
            unsubscribeRecording();
            unsubscribeReplay();
        };
    }, []);

    // Follow the recording state across browsers without starting/stopping it
    // from this effect (the transport buttons own those actions).
    useEffect(() => {
        prevRecordingActiveRef.current = recordingActive;
    }, [recordingActive]);

    // ---------------------------------------------------------------------------
    // Serial connection (server owns the physical port)
    // ---------------------------------------------------------------------------

    const refreshPorts = async () => {
        setIsScanning(true);
        try {
            const ports = await api.serial.getPorts();
            setAvailablePorts(ports);
            setUsbPort(current => current || (ports.length === 1 ? ports[0] : ""));
        } catch (err) {
            setError(errorMessage(err));
        } finally {
            setIsScanning(false);
        }
    };

    useEffect(() => {
        if (!serialReady) return;
        let cancelled = false;

        async function syncSerial() {
            try {
                const info = await api.serial.getInfo();
                if (cancelled) return;

                if (dataSource !== "live" || !usbPort.trim()) {
                    if (info.connected) await api.serial.disconnect();
                    return;
                }

                if (!info.connected || info.port !== usbPort || info.baud_rate !== baudRate) {
                    await api.serial.connect({ port: usbPort, baudrate: baudRate });
                }
            } catch (err) {
                if (!cancelled) setError(errorMessage(err));
            }
        }

        void syncSerial();
        return () => {
            cancelled = true;
        };
    }, [serialReady, usbPort, baudRate, dataSource]);

    // ---------------------------------------------------------------------------
    // Live recording — independent from listening. The serial port stays
    // connected and widgets keep updating whether or not we record.
    // ---------------------------------------------------------------------------

    useEffect(() => {
        if (!recordingActive || dataSource !== "live") {
            if (liveTimerRef.current) {
                clearInterval(liveTimerRef.current);
                liveTimerRef.current = null;
            }
            return;
        }

        if (liveStartRef.current == null) liveStartRef.current = Date.now();
        liveTimerRef.current = setInterval(() => {
            if (liveStartRef.current != null) {
                setLiveElapsedSec((Date.now() - liveStartRef.current) / 1000);
            }
        }, 100);

        return () => {
            if (liveTimerRef.current) {
                clearInterval(liveTimerRef.current);
                liveTimerRef.current = null;
            }
        };
    }, [recordingActive, dataSource]);

    useEffect(() => {
        return () => {
            if (liveTimerRef.current) clearInterval(liveTimerRef.current);
        };
    }, []);

    // Rotating protocol while recording starts a new file in the new format.
    useEffect(() => {
        if (!recordingActive || dataSource !== "live") {
            prevProtocolRef.current = protocol;
            return;
        }
        if (prevProtocolRef.current === protocol) return;
        prevProtocolRef.current = protocol;

        api.recording
            .start(protocol)
            .then(status => setRecordingActive(status.active))
            .catch(err => setError(errorMessage(err)));
        liveStartRef.current = Date.now();
        setLiveElapsedSec(0);
        setRecordingSession(session => session + 1);
    }, [protocol, recordingActive, dataSource]);

    // ---------------------------------------------------------------------------
    // Replay — the server loads and streams the recording
    // ---------------------------------------------------------------------------

    const refreshRecordings = async () => {
        setIsScanningRecordings(true);
        try {
            const list = await api.replay.list();
            setRecordings(list);
            setLogFile(current =>
                current && list.some(item => item.filename === current) ? current : (list[0]?.filename ?? ""),
            );
        } catch (err) {
            setError(errorMessage(err));
        } finally {
            setIsScanningRecordings(false);
        }
    };

    useEffect(() => {
        if (dataSource === "log") void refreshRecordings();
    }, [dataSource]);

    // Load the selected recording into the server and parse its raw contents
    // locally for the transport bar and the full-history graph.
    useEffect(() => {
        if (dataSource !== "log" || !logFile) {
            setReplayInfo(null);
            return;
        }

        let cancelled = false;

        async function loadSelectedRecording() {
            try {
                const response = await fetch(api.recording.downloadUrl(logFile));
                if (!response.ok) throw new Error(`Could not download ${logFile}`);
                const content = await response.text();
                if (cancelled) return;

                const parsed = logFile.toLowerCase().endsWith(".csv") ? parseCSVLog(content) : parseCRTD(content);
                const messages = parsed.messages.map(message => ({
                    ...message,
                    kind: message.kind ?? "can",
                }));
                setReplayInfo({
                    header: parsed.header,
                    messages,
                    messageCount: messages.length,
                    duration: messages.length > 0 ? messages[messages.length - 1].timestamp : 0,
                });
            } catch (err) {
                if (!cancelled) {
                    setReplayInfo(null);
                    setError(errorMessage(err));
                }
            }

            try {
                const status = await api.replay.load(logFile);
                if (!cancelled) setReplayStatus(status);
            } catch (err) {
                if (!cancelled) setError(errorMessage(err));
            }
        }

        void loadSelectedRecording();
        return () => {
            cancelled = true;
        };
    }, [dataSource, logFile]);

    useEffect(() => {
        if (!replayStatus?.is_playing) return;
        const timer = window.setInterval(() => {
            api.replay
                .getStatus()
                .then(setReplayStatus)
                .catch(() => {
                    // A single failed poll is not fatal; the next one can recover.
                });
        }, 250);
        return () => window.clearInterval(timer);
    }, [replayStatus?.is_playing]);

    // ---------------------------------------------------------------------------
    // Transport handlers
    // ---------------------------------------------------------------------------

    async function handleToggleRun(next) {
        if (dataSource === "live") {
            if (next) {
                if (!usbPort.trim()) {
                    setError("Select a serial port before recording");
                    return;
                }
                try {
                    const status = await api.recording.start(protocol);
                    setRecordingActive(status.active);
                    setRecordingName("");
                    liveStartRef.current = Date.now();
                    setLiveElapsedSec(0);
                    setRecordingSession(session => session + 1);
                    setError("");
                } catch (err) {
                    setError(errorMessage(err));
                }
            } else {
                try {
                    const status = await api.recording.stop(recordingName);
                    setRecordingActive(false);
                    setRecordingName("");
                    setError(status.error ?? "");
                } catch (err) {
                    setError(errorMessage(err));
                }
            }
            return;
        }

        if (next) {
            try {
                if (!logFile) {
                    setError("Select a recording before replaying");
                    return;
                }
                if (!replayStatus?.loaded || replayStatus.filename !== logFile) {
                    setReplayStatus(await api.replay.load(logFile));
                }
                setReplayStatus(await api.replay.start(1));
                setError("");
            } catch (err) {
                setError(errorMessage(err));
            }
        } else {
            try {
                setReplayStatus(await api.replay.pause());
                setError("");
            } catch (err) {
                setError(errorMessage(err));
            }
        }
    }

    function changeDataSource(next) {
        if (next === dataSource) return;
        if (next === "log") {
            if (recordingActive) {
                api.recording
                    .stop(recordingName)
                    .then(status => {
                        setRecordingActive(false);
                        setRecordingName("");
                        if (status.error) setError(status.error);
                    })
                    .catch(err => setError(errorMessage(err)));
            }
            setDataSource("log");
            return;
        }
        if (replayStatus?.is_playing) {
            api.replay
                .pause()
                .then(setReplayStatus)
                .catch(err => setError(errorMessage(err)));
        }
        setDataSource("live");
    }

    async function seekReplay(newIndex) {
        if (!replayStatus?.loaded) return;
        const total = replayStatus.total_messages || 1;
        const clamped = Math.max(0, Math.min(newIndex, total - 1));
        try {
            setReplayStatus(await api.replay.seek(clamped));
        } catch (err) {
            setError(errorMessage(err));
        }
    }

    async function stepReplay(newIndex) {
        if (!replayStatus?.loaded) return;
        const total = replayStatus.total_messages || 1;
        const clamped = Math.max(0, Math.min(newIndex, total - 1));
        try {
            setReplayStatus(await api.replay.step(clamped));
        } catch (err) {
            setError(errorMessage(err));
        }
    }

    function togglePlayPause() {
        void handleToggleRun(!isRunning);
    }

    function stepForward() {
        const current = replayStatus?.current_index ?? 0;
        void stepReplay(current + 1);
    }

    function stepBackward() {
        const current = replayStatus?.current_index ?? 0;
        void stepReplay(current - 1);
    }

    // ---------------------------------------------------------------------------
    // Clear All — clears graph + serial widgets, then rotates the live
    // recording (stop current file, begin a new one) when recording.
    // ---------------------------------------------------------------------------

    async function handleClearAll() {
        if (isClearingAll) return;
        setIsClearingAll(true);
        try {
            emitClearAll();

            if (dataSource === "live" && recordingActive && Boolean(usbPort?.trim())) {
                try {
                    const stopped = await api.recording.stop(recordingName);
                    setRecordingName("");
                    if (stopped.error) setError(stopped.error);
                } catch (err) {
                    console.error("Failed to stop live recording on clear all:", err);
                }
                try {
                    const status = await api.recording.start(protocol);
                    setRecordingActive(status.active);
                } catch (err) {
                    console.error("Failed to start live recording on clear all:", err);
                }
                liveStartRef.current = Date.now();
                setLiveElapsedSec(0);
                setRecordingSession(session => session + 1);
            }
        } finally {
            setIsClearingAll(false);
        }
    }

    // ---------------------------------------------------------------------------
    // Context-menu auto-close
    // ---------------------------------------------------------------------------

    useEffect(() => {
        const close = () => setContextMenu(null);
        window.addEventListener("click", close);
        window.addEventListener("scroll", close, true);
        window.addEventListener("resize", close);
        return () => {
            window.removeEventListener("click", close);
            window.removeEventListener("scroll", close, true);
            window.removeEventListener("resize", close);
        };
    }, []);

    // ---------------------------------------------------------------------------
    // Keyboard shortcuts
    // ---------------------------------------------------------------------------

    useEffect(() => {
        const handleKeyDown = event => {
            const key = event.key.toLowerCase();
            const typing = isTypingTarget(event.target);

            if (window.__gcguiKeyCapture && event.key !== "Escape") return;

            if (event.key === "Escape") {
                if (fullHistoryOpen) {
                    event.preventDefault();
                    setFullHistoryOpen(false);
                    return;
                }
                if (propertiesEditor.open) {
                    event.preventDefault();
                    closePropertiesEditor();
                    return;
                }
                if (paletteOpen) {
                    event.preventDefault();
                    setPaletteOpen(false);
                    return;
                }
                if (contextMenu) setContextMenu(null);
                return;
            }

            if (key === "e" && selectedId && !typing && !propertiesEditor.open && !layoutLocked) {
                event.preventDefault();
                openPropertiesEditor(selectedId);
                return;
            }

            if (event.key === "Delete" && selectedId && !typing) {
                event.preventDefault();
                deleteShape(selectedId);
                return;
            }

            if (dataSource === "log" && !typing) {
                if (event.key === "ArrowRight") {
                    event.preventDefault();
                    stepForward();
                    return;
                }
                if (event.key === "ArrowLeft") {
                    event.preventDefault();
                    stepBackward();
                    return;
                }
                if (key === " ") {
                    event.preventDefault();
                    togglePlayPause();
                    return;
                }
            }
        };

        window.addEventListener("keydown", handleKeyDown);
        return () => window.removeEventListener("keydown", handleKeyDown);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [
        selectedId,
        propertiesEditor.open,
        paletteOpen,
        fullHistoryOpen,
        contextMenu,
        layoutLocked,
        shapes,
        dataSource,
        isRunning,
        replayStatus,
        logFile,
    ]);

    // ---------------------------------------------------------------------------
    // Shape management
    // ---------------------------------------------------------------------------

    function addShape(component) {
        if (layoutLocked) return;
        const id = Date.now();
        setShapes(s => [
            ...s,
            {
                id,
                type: component.type,
                x: 0,
                y: 0,
                width: component.w * GRID_SIZE,
                height: component.h * GRID_SIZE,
                name: component.defaultName,
                dataField: component.defaultField,
                sendMessage: component.defaultSendMessage ?? "",
                toggleEnabled: component.defaultToggleEnabled ?? true,
                url: component.defaultUrl ?? "",
                inputA: component.defaultInputA ?? "",
                inputB: component.defaultInputB ?? "",
                inputC: component.defaultInputC ?? "",
                constantD: component.defaultConstantD ?? 0,
                constantE: component.defaultConstantE ?? 0,
                formula: component.defaultFormula ?? "",
                bitNames: component.defaultBitNames ?? "",
                bitFormat: component.defaultBitFormat ?? "binary",
                bitOrder: component.defaultBitOrder ?? "msb-first",
            },
        ]);
        setSelectedId(id);
    }

    function onUpdateShape(id, patch) {
        if (layoutLocked) return;
        setShapes(arr => arr.map(s => (s.id === id ? { ...s, ...patch } : s)));
    }

    function deleteShape(id) {
        if (layoutLocked || !id) return;
        setShapes(arr => arr.filter(s => s.id !== id));
        setContextMenu(menu => (menu?.shapeId === id ? null : menu));
        setPropertiesEditor(curr => (curr.shapeId === id ? emptyPropertiesEditor() : curr));
        setSelectedId(curr => (curr === id ? null : curr));
    }

    function openPropertiesEditor(shapeId) {
        const shape = shapes.find(s => s.id === shapeId);
        if (!shape || layoutLocked) return;
        setPropertiesEditor({
            open: true,
            shapeId,
            name: shape.name || "",
            dataField: shape.dataField || "",
            sendMessage: typeof shape.sendMessage === "string" ? shape.sendMessage : "",
            toggleEnabled: shape.toggleEnabled !== false,
            url: typeof shape.url === "string" ? shape.url : "",
            inputA: typeof shape.inputA === "string" ? shape.inputA : "",
            inputB: typeof shape.inputB === "string" ? shape.inputB : "",
            inputC: typeof shape.inputC === "string" ? shape.inputC : "",
            constantD: toFiniteNumber(shape.constantD),
            constantE: toFiniteNumber(shape.constantE),
            formula:
                typeof shape.formula === "string" && shape.formula.trim()
                    ? shape.formula
                    : DEFAULT_DISCHARGE_FORMULA,
            bitNames: typeof shape.bitNames === "string" ? shape.bitNames : "",
            bitFormat: shape.bitFormat === "integer" ? "integer" : "binary",
            bitOrder: shape.bitOrder === "lsb-first" ? "lsb-first" : "msb-first",
        });
    }

    function closePropertiesEditor() {
        setPropertiesEditor(emptyPropertiesEditor());
    }

    function applyPropertiesEditorChanges() {
        if (layoutLocked || !propertiesEditor.shapeId) return;
        const editingShape = shapes.find(s => s.id === propertiesEditor.shapeId);
        if (editingShape?.type === "key-button") {
            onUpdateShape(propertiesEditor.shapeId, {
                name: propertiesEditor.name.trim() || "Widget",
                sendMessage: propertiesEditor.sendMessage ?? "",
                toggleEnabled: propertiesEditor.toggleEnabled !== false,
            });
        } else if (editingShape?.type === "browser") {
            const rawUrl = propertiesEditor.url ?? "";
            const url = normalizeBrowserUrl(rawUrl);
            if (rawUrl.trim() && !url) {
                alert("Please enter a valid http:// or https:// URL.");
                return;
            }
            onUpdateShape(propertiesEditor.shapeId, {
                name: propertiesEditor.name.trim() || "Widget",
                url,
            });
        } else if (editingShape?.type === "discharge-calc") {
            onUpdateShape(propertiesEditor.shapeId, {
                name: propertiesEditor.name.trim() || "Discharge Calc Widget",
                inputA: propertiesEditor.inputA || "",
                inputB: propertiesEditor.inputB || "",
                inputC: propertiesEditor.inputC || "",
                constantD: toFiniteNumber(propertiesEditor.constantD),
                constantE: toFiniteNumber(propertiesEditor.constantE),
                formula:
                    typeof propertiesEditor.formula === "string" && propertiesEditor.formula.trim()
                        ? propertiesEditor.formula
                        : DEFAULT_DISCHARGE_FORMULA,
            });
        } else if (editingShape?.type === "bitfield") {
            onUpdateShape(propertiesEditor.shapeId, {
                name: propertiesEditor.name.trim() || "Bitfield Widget",
                dataField: propertiesEditor.dataField.trim(),
                bitNames: propertiesEditor.bitNames.trim(),
                bitFormat: propertiesEditor.bitFormat === "integer" ? "integer" : "binary",
                bitOrder: propertiesEditor.bitOrder === "lsb-first" ? "lsb-first" : "msb-first",
            });
        } else {
            onUpdateShape(propertiesEditor.shapeId, {
                name: propertiesEditor.name.trim() || "Widget",
                dataField: propertiesEditor.dataField.trim() || "speed",
            });
        }
        closePropertiesEditor();
    }

    // ---------------------------------------------------------------------------
    // Config persistence
    // ---------------------------------------------------------------------------

    function saveConfiguration() {
        saveConfig(createConfig(shapes, panX, panY, zoom), "pliquidGUI-config");
    }

    function loadConfiguration(file) {
        loadConfig(file)
            .then(loaded => {
                const validated = validateConfig(loaded);
                const supported = validated.shapes.filter(s => SUPPORTED_TYPES.has(s.type)).map(applyWidgetDefaults);
                setShapes(supported);
                setPanX(validated.view.panX);
                setPanY(validated.view.panY);
                setZoom(validated.view.zoom);
                setSelectedId(null);
                setContextMenu(null);
                closePropertiesEditor();
            })
            .catch(err => {
                console.error("Failed to load configuration:", err);
                alert("Failed to load configuration file. Please check the file format.");
            });
    }

    function resetConfiguration() {
        if (layoutLocked) return;
        const def = getDefaultConfig();
        setShapes(def.shapes);
        setPanX(def.view.panX);
        setPanY(def.view.panY);
        setZoom(def.view.zoom);
        setSelectedId(null);
        setContextMenu(null);
        closePropertiesEditor();
    }

    // ---------------------------------------------------------------------------
    // Topbar delta times
    // ---------------------------------------------------------------------------

    const replayMsgs = replayInfo?.messages ?? [];
    const replayCurrentIndex = replayStatus?.current_index ?? 0;
    const replayFirstTs = replayMsgs.length > 0 ? (replayMsgs[0]?.timestamp ?? 0) : 0;
    const replayCurrentTs =
        replayMsgs.length > 0
            ? (replayMsgs[Math.min(replayCurrentIndex, replayMsgs.length - 1)]?.timestamp ?? replayFirstTs)
            : 0;
    const replayLastTs = replayMsgs.length > 0 ? (replayMsgs[replayMsgs.length - 1]?.timestamp ?? replayFirstTs) : 0;
    const replayDeltaSec = Math.max(0, replayCurrentTs - replayFirstTs);
    const replayTotalSec = Math.max(0, replayLastTs - replayFirstTs);

    const editingShape = shapes.find(s => s.id === propertiesEditor.shapeId);
    const editingIsKeyButton = editingShape?.type === "key-button";
    const editingIsBrowser = editingShape?.type === "browser";
    const editingIsDischargeCalc = editingShape?.type === "discharge-calc";
    const editingIsBitfield = editingShape?.type === "bitfield";

    // ---------------------------------------------------------------------------
    // Render
    // ---------------------------------------------------------------------------

    return (
        <CanProcProvider isRunning={isRunning} dataSource={dataSource}>
            <CsvProcProvider isRunning={isRunning} dataSource={dataSource}>
                <div className="app-shell" onClick={() => setContextMenu(null)}>
                    <ControlBar
                        dataSource={dataSource}
                        setDataSource={changeDataSource}
                        protocol={protocol}
                        setProtocol={setProtocol}
                        usbPort={usbPort}
                        setUsbPort={setUsbPort}
                        baudRate={baudRate}
                        setBaudRate={setBaudRate}
                        logFile={logFile}
                        setLogFile={setLogFile}
                        recordings={recordings}
                        isScanningRecordings={isScanningRecordings}
                        onRefreshRecordings={refreshRecordings}
                        isRunning={isRunning}
                        setIsRunning={handleToggleRun}
                        onOpenPalette={() => setPaletteOpen(true)}
                        layoutLocked={layoutLocked}
                        availablePorts={availablePorts}
                        isScanning={isScanning}
                        onRefreshPorts={refreshPorts}
                        onClearAll={handleClearAll}
                        isClearingAll={isClearingAll}
                        liveElapsedSec={liveElapsedSec}
                        replayDeltaSec={replayDeltaSec}
                        replayTotalSec={replayTotalSec}
                        recordingName={recordingName}
                        setRecordingName={setRecordingName}
                    />

                    {error && (
                        <div className="dashboard-error" role="alert">
                            <span>⚠ {error}</span>
                            <button type="button" onClick={() => setError("")} title="Dismiss">
                                ✕
                            </button>
                        </div>
                    )}

                    {dataSource === "log" && (
                        <ReplayBar
                            replayInfo={replayInfo}
                            replayCurrentIndex={replayCurrentIndex}
                            isRunning={Boolean(replayStatus?.is_playing)}
                            onPlayPause={togglePlayPause}
                            onSeek={seekReplay}
                            onStepForward={stepForward}
                            onStepBackward={stepBackward}
                            onShowFullHistory={() => setFullHistoryOpen(true)}
                        />
                    )}

                    <Editor
                        shapes={shapes}
                        onUpdateShape={onUpdateShape}
                        onSelectShape={setSelectedId}
                        onOpenShapeMenu={({ id, x, y }) => setContextMenu({ shapeId: id, x, y })}
                        selectedId={selectedId}
                        panX={panX}
                        setPanX={setPanX}
                        panY={panY}
                        setPanY={setPanY}
                        gridSize={GRID_SIZE}
                        zoom={zoom}
                        setZoom={setZoom}
                        renderShape={shape =>
                            renderComponent(shape, {
                                isRunning,
                                dataSource,
                                protocol,
                                csvAliases,
                                onCsvAliasChange: updateCsvAlias,
                                isRecording,
                                recordingSession,
                            })
                        }
                    />

                    {dataSource === "log" && fullHistoryOpen && replayInfo && (
                        <FullHistoryGraph
                            messages={replayInfo.messages}
                            replayCurrentIndex={replayCurrentIndex}
                            csvAliases={csvAliases}
                            onSeek={seekReplay}
                            onClose={() => setFullHistoryOpen(false)}
                        />
                    )}

                    <Palette
                        components={COMPONENTS}
                        onAdd={addShape}
                        onDelete={() => deleteShape(selectedId)}
                        onSave={saveConfiguration}
                        onLoad={loadConfiguration}
                        onReset={resetConfiguration}
                        hasSelection={Boolean(selectedId)}
                        isOpen={paletteOpen}
                        onClose={() => setPaletteOpen(false)}
                        isLocked={layoutLocked}
                        onToggleLayoutLock={() => setLayoutLocked(v => !v)}
                    />

                    {contextMenu && (
                        <div
                            className="widget-context-menu"
                            style={{ top: contextMenu.y, left: contextMenu.x }}
                            onClick={e => e.stopPropagation()}
                        >
                            <button
                                className="widget-context-option"
                                disabled={layoutLocked}
                                onClick={() => {
                                    openPropertiesEditor(contextMenu.shapeId);
                                    setContextMenu(null);
                                }}
                            >
                                Edit
                            </button>
                            <button
                                className="widget-context-option danger"
                                disabled={layoutLocked}
                                onClick={() => {
                                    deleteShape(contextMenu.shapeId);
                                    setContextMenu(null);
                                }}
                            >
                                Delete
                            </button>
                        </div>
                    )}

                    {propertiesEditor.open && (
                        <div className="properties-overlay" onClick={closePropertiesEditor}>
                            <div className="properties-modal" onClick={e => e.stopPropagation()}>
                                <h3>Widget Properties</h3>
                                <form
                                    className="properties-form"
                                    onSubmit={e => {
                                        e.preventDefault();
                                        applyPropertiesEditorChanges();
                                    }}
                                >
                                    <label htmlFor="widget-name">Name</label>
                                    <input
                                        id="widget-name"
                                        type="text"
                                        value={propertiesEditor.name}
                                        placeholder="Widget name"
                                        onChange={e => setPropertiesEditor(curr => ({ ...curr, name: e.target.value }))}
                                    />
                                    {editingIsKeyButton ? (
                                        <>
                                            <label htmlFor="widget-send-message">Send Message</label>
                                            <input
                                                id="widget-send-message"
                                                type="text"
                                                value={propertiesEditor.sendMessage}
                                                placeholder="Message sent + Enter on press"
                                                onChange={e =>
                                                    setPropertiesEditor(curr => ({ ...curr, sendMessage: e.target.value }))
                                                }
                                            />
                                            <label className="properties-check-row" htmlFor="widget-toggle-enabled">
                                                <input
                                                    id="widget-toggle-enabled"
                                                    type="checkbox"
                                                    checked={propertiesEditor.toggleEnabled !== false}
                                                    onChange={e =>
                                                        setPropertiesEditor(curr => ({ ...curr, toggleEnabled: e.target.checked }))
                                                    }
                                                />
                                                <span>Toggle (latch ON/OFF on press)</span>
                                            </label>
                                        </>
                                    ) : editingIsBrowser ? (
                                        <>
                                            <label htmlFor="widget-url">URL</label>
                                            <input
                                                id="widget-url"
                                                type="text"
                                                value={propertiesEditor.url}
                                                placeholder="https://example.com"
                                                spellCheck={false}
                                                onChange={e =>
                                                    setPropertiesEditor(curr => ({ ...curr, url: e.target.value }))
                                                }
                                            />
                                            <div className="properties-hint">
                                                HTTP and HTTPS pages are supported. Bare addresses are opened over
                                                HTTPS; localhost and private network addresses use HTTP.
                                            </div>
                                        </>
                                    ) : editingIsDischargeCalc ? (
                                        <DischargeCalcSettings
                                            editor={propertiesEditor}
                                            onChange={setPropertiesEditor}
                                            mode={protocol === "csv" ? "csv" : "can"}
                                            csvAliases={csvAliases}
                                        />
                                    ) : editingIsBitfield ? (
                                        <>
                                            <label htmlFor="widget-data-field">Data Field</label>
                                            <input
                                                id="widget-data-field"
                                                type="text"
                                                value={propertiesEditor.dataField}
                                                placeholder="Data field (e.g. DigitalInputs)"
                                                onChange={e =>
                                                    setPropertiesEditor(curr => ({ ...curr, dataField: e.target.value }))
                                                }
                                            />
                                            <label htmlFor="widget-bit-names">Bit Names</label>
                                            <input
                                                id="widget-bit-names"
                                                type="text"
                                                value={propertiesEditor.bitNames}
                                                placeholder="e.g. Pump, Valve, Ignition"
                                                spellCheck={false}
                                                onChange={e =>
                                                    setPropertiesEditor(curr => ({ ...curr, bitNames: e.target.value }))
                                                }
                                            />
                                            <div className="properties-hint">
                                                Comma-separated names in display order. Missing names fall back to
                                                &quot;Bit N&quot;.
                                            </div>
                                            <label htmlFor="widget-bit-order">Bit Order</label>
                                            <select
                                                id="widget-bit-order"
                                                value={propertiesEditor.bitOrder}
                                                onChange={e =>
                                                    setPropertiesEditor(curr => ({ ...curr, bitOrder: e.target.value }))
                                                }
                                            >
                                                <option value="msb-first">
                                                    Most significant first (left to right)
                                                </option>
                                                <option value="lsb-first">Least significant first (bit 0 first)</option>
                                            </select>
                                            <label htmlFor="widget-bit-format">Value Format</label>
                                            <select
                                                id="widget-bit-format"
                                                value={propertiesEditor.bitFormat}
                                                onChange={e =>
                                                    setPropertiesEditor(curr => ({ ...curr, bitFormat: e.target.value }))
                                                }
                                            >
                                                <option value="binary">Binary digits (e.g. 1011010)</option>
                                                <option value="integer">Integer (e.g. 90 → 1011010)</option>
                                            </select>
                                        </>
                                    ) : (
                                        <>
                                            <label htmlFor="widget-data-field">Data Field</label>
                                            <input
                                                id="widget-data-field"
                                                type="text"
                                                value={propertiesEditor.dataField}
                                                placeholder="Data field"
                                                onChange={e =>
                                                    setPropertiesEditor(curr => ({ ...curr, dataField: e.target.value }))
                                                }
                                            />
                                        </>
                                    )}
                                    <div className="properties-actions">
                                        <button type="button" className="secondary" onClick={closePropertiesEditor}>
                                            Cancel
                                        </button>
                                        <button type="submit" className="primary">
                                            Save
                                        </button>
                                    </div>
                                </form>
                            </div>
                        </div>
                    )}
                </div>
            </CsvProcProvider>
        </CanProcProvider>
    );
}

export default Dashboard;
