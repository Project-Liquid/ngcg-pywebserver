import { useMemo, useState } from "react";
import { useCANDataHook } from "./parsers/canproc";
import { useCSVDataHook } from "./parsers/csvproc";

function displayValue(field) {
    if (!field) return "—";
    const value = field.value ?? field.raw;
    if (value === null || value === undefined) return "—";
    return field.unit ? `${value} ${field.unit}` : String(value);
}

function timestampLabel(value) {
    if (!value) return "Waiting for data…";
    return `Updated ${value.toLocaleTimeString()}`;
}

/**
 * Small read-only view that proves the JavaScript CAN/CSV parsers are
 * receiving live or replayed lines from the WebSocket.
 *
 * The full dashboard widgets (number, plot, bitfield) will replace this
 * once the layout editor is migrated.
 */
export default function ParsedDataPreview() {
    const [protocol, setProtocol] = useState("can");
    const { canData, lastUpdate: canUpdate } = useCANDataHook();
    const { csvData, lastUpdate: csvUpdate } = useCSVDataHook();

    const rows = useMemo(() => {
        if (protocol === "csv") {
            const fields = csvData.csv?.fields ?? {};
            return Object.entries(fields).slice(0, 12);
        }

        const latest = new Map();
        Object.values(canData).forEach(message => {
            Object.entries(message?.fields ?? {}).forEach(([name, field]) => {
                latest.set(name, field);
            });
        });
        return [...latest.entries()].slice(0, 12);
    }, [protocol, canData, csvData]);

    const lastUpdate = protocol === "csv" ? csvUpdate : canUpdate;

    return (
        <div className="parsed-data-widget">
            <div className="widget-header">
                <div className="widget-name">Parsed data</div>
                <div className="parsed-protocol-toggle">
                    <button
                        type="button"
                        className={protocol === "can" ? "active" : ""}
                        onClick={() => setProtocol("can")}
                    >
                        CAN
                    </button>
                    <button
                        type="button"
                        className={protocol === "csv" ? "active" : ""}
                        onClick={() => setProtocol("csv")}
                    >
                        CSV
                    </button>
                </div>
            </div>

            <div className="parsed-data-status">{timestampLabel(lastUpdate)}</div>

            {rows.length === 0 ? (
                <div className="no-data">
                    {protocol === "csv"
                        ? "Waiting for a CSV line like 0.00,-11.73,-10.20"
                        : "Waiting for a CAN/CRTD line like 2172.562 R29 0000052C 00 00 ..."}
                </div>
            ) : (
                <ul className="parsed-data-list">
                    {rows.map(([name, field]) => (
                        <li key={name}>
                            <span className="parsed-data-name">{name}</span>
                            <span className="parsed-data-value">{displayValue(field)}</span>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}
