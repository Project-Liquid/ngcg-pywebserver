import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { websocket } from "../../services/websocket";

// A parser for comma separated values.
// Each line is `time, value1, value2, ...` and produces fields named
// "time" for the 0th element, then "datapoint 1", "datapoint 2", ... for
// each element after it. Values are numeric when parseable, while `raw`
// keeps the original cell text (including leading zeros).

export const CSVDataContext = createContext();

export const parseCSVMessage = rawMessage => {
    try {
        const message = rawMessage.trim();
        if (!message || !message.includes(",")) return null;

        const cells = message.split(",").map(cell => cell.trim());
        if (cells.length === 0) return null;

        const timestamp = new Date().toISOString();

        const toField = cell => {
            if (cell === "") return { value: null, unit: "", raw: cell };
            const num = Number(cell);
            // Keep raw as the untouched text: a bitfield like "0001010"
            // must retain every leading zero, not collapse to 1010.
            if (!Number.isNaN(num)) return { value: num, unit: "", raw: cell };
            return { value: cell, unit: "", raw: cell };
        };

        const fields = { time: toField(cells[0]) };
        for (let i = 1; i < cells.length; i++) {
            fields[`datapoint ${i}`] = toField(cells[i]);
        }

        return { id: "csv", name: "CSV", timestamp, fields };
    } catch (error) {
        console.error("Error parsing CSV message:", error, rawMessage);
        return null;
    }
};

// ---------------------------------------------------------------------------
// Global state hook
// ---------------------------------------------------------------------------
const useCSVData = () => {
    const [csvData, setCSVData] = useState({});
    const [lastUpdate, setLastUpdate] = useState(null);
    const [connectionStatus, setConnectionStatus] = useState(false);

    const handleSerialData = useCallback(data => {
        const parsedMessage = parseCSVMessage(data.toString());
        if (parsedMessage) {
            setCSVData(prev => ({ ...prev, [parsedMessage.id]: parsedMessage }));
            setLastUpdate(new Date());
        }
    }, []);

    const handleConnectionStatus = useCallback(status => setConnectionStatus(status), []);

    return { csvData, lastUpdate, connectionStatus, handleSerialData, handleConnectionStatus };
};

// ---------------------------------------------------------------------------
// Provider
// ---------------------------------------------------------------------------
export const CsvProcProvider = ({ children, isRunning = true, dataSource = "live" }) => {
    const csvData = useCSVData();
    const { handleSerialData, handleConnectionStatus } = csvData;

    useEffect(() => {
        // Live serial data and server-side replay both arrive as the same
        // "serial_data" WebSocket message, so the parser needs one listener.
        const cleanupData = websocket.onSerialData(message => {
            handleSerialData(message.data);
        });
        const cleanupStatus = websocket.onSerialStatus(status => {
            handleConnectionStatus(status.connected);
        });

        // In replay mode, data can flow even when the physical port is closed.
        const cleanupReplayStatus = websocket.onReplayStatus(status => {
            if (dataSource === "log") {
                handleConnectionStatus(status.is_playing);
            }
        });

        // In log mode, set initial connection status based on isRunning
        if (dataSource === "log") {
            handleConnectionStatus(isRunning);
        }

        return () => {
            cleanupData();
            cleanupStatus();
            cleanupReplayStatus();
        };
    }, [handleSerialData, handleConnectionStatus, isRunning, dataSource]);

    return <CSVDataContext.Provider value={csvData}>{children}</CSVDataContext.Provider>;
};

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------
export const useCSVDataHook = () => {
    const context = useContext(CSVDataContext);
    if (!context) throw new Error("useCSVDataHook must be used within a CsvProcProvider");
    return context;
};

export default CsvProcProvider;
