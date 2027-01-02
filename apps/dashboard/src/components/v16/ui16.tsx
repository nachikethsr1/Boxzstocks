/** Shared V1.6 dashboard helpers: selectors, decision chips, meters. */

export const ASSETS = ["SYNTH_NVDA", "SYNTH_AMD", "SYNTH_AAPL", "SYNTH_MSFT", "SYNTH_SENSEX"];
export const TIMEFRAMES = ["5m", "15m", "30m", "1h"];

export function Sel({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: string[];
}) {
  return (
    <label className="v16-sel">
      {label}
      <select
        className="v15-field"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    </label>
  );
}

export function DecisionChip({ decision }: { decision?: string }) {
  const d = (decision ?? "WAIT").toUpperCase();
  const cls = ["BUY", "SELL", "HOLD", "WAIT"].includes(d) ? d.toLowerCase() : "wait";
  return <span className={`v16-chip v16-chip-${cls}`}>{d}</span>;
}

export function Meter({
  label,
  value,
  min = 0,
  max = 1,
  digits = 3,
}: {
  label: string;
  value?: number | null;
  min?: number;
  max?: number;
  digits?: number;
}) {
  const v = typeof value === "number" && Number.isFinite(value) ? value : null;
  const pct = v === null ? 0 : Math.max(0, Math.min(100, ((v - min) / (max - min)) * 100));
  const neg = v !== null && v < 0;
  return (
    <div className="v16-meter">
      <span className="dim">{label}</span>
      <span className="v16-meter-track">
        <span
          className={`v16-meter-fill${neg ? " neg" : ""}`}
          style={{ display: "block", width: `${pct}%` }}
        />
      </span>
      <span>{v === null ? "—" : v.toFixed(digits)}</span>
    </div>
  );
}
