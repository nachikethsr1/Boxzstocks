import type { PredictionView } from "../api/types";
import { fmtNum } from "../api/state";

interface Props {
  predictions: PredictionView[];
  selected: string;
  modelName?: string;
  modelParameters?: number;
  provider: string;
}

const HORIZON_LABELS = ["+5t", "+20t", "+60t"];

function Meter({ value, label }: { value: number; label: string }) {
  const pct = Math.max(0, Math.min(100, value * 100));
  return (
    <div className="meter-row">
      <span className="meter-label">{label}</span>
      <div className="meter">
        <div className="meter-fill" style={{ width: `${pct}%` }} />
      </div>
      <span className="meter-value">{value.toFixed(2)}</span>
    </div>
  );
}

export default function AiPanel({ predictions, selected, modelName, modelParameters, provider }: Props) {
  const visible = predictions.filter((p) => p.symbol === selected);
  const shown = visible.length ? visible : predictions;
  return (
    <section className="card">
      <h2>AI predictions</h2>
      <p className="hint">
        StockMindTransformer ({modelName || provider}
        {modelParameters ? ` · ${fmtNum(modelParameters, 0)} params` : ""}). Estimates under
        uncertainty — not certainties.
      </p>
      {shown.length === 0 && <p className="hint">No model predictions in this run (technicals only).</p>}
      {shown.map((p) => (
        <article key={p.symbol} className="prediction">
          <header>
            <span className="sym">{p.symbol}</span>
            <span className={`chip chip-${p.signal.toLowerCase()}`}>{p.signal}</span>
            <span className="regime">{p.regime}</span>
          </header>
          <Meter value={p.confidence} label="Confidence" />
          <Meter value={p.uncertainty} label="Uncertainty" />
          <div className="pred-returns">
            {p.expected_returns.map((r, i) => (
              <span key={i} className={r >= 0 ? "pos" : "neg"}>
                {HORIZON_LABELS[i] ?? `+${i}`}: {(r * 100).toFixed(2)}%
              </span>
            ))}
            <span>vol {fmtNum(p.volatility, 4)}</span>
          </div>
        </article>
      ))}
    </section>
  );
}
