import { useState } from "react";
import type { ReplayStatus } from "../api/marketData";
import { postReplayControl } from "../api/marketData";

interface Props {
  symbol: string;
  timeframe: string;
  status: ReplayStatus | null;
  apiAvailable: boolean;
  onStatusChange: (status: ReplayStatus) => void;
  onConfigure: () => void;
}

const SPEEDS = [1, 2, 5, 10, 30, 60];

/**
 * Historical replay transport controls. Actions go to the shared backend
 * (POST /api/replay/control); the chart reveals emitted candles as the
 * session advances. Deterministic: same dataset + same control sequence
 * always emits the same sequence (see backend emission_hash).
 */
export default function ReplayControls({
  symbol,
  timeframe,
  status,
  apiAvailable,
  onStatusChange,
  onConfigure,
}: Props) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const act = async (payload: Parameters<typeof postReplayControl>[0]) => {
    setBusy(true);
    setError(null);
    try {
      const next = await postReplayControl(payload);
      onStatusChange(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const loadedForSelection =
    status?.initialized && status.symbol === symbol && status.timeframe === timeframe;
  const playing = Boolean(status?.playing);
  const pct = status?.total ? Math.round(((status.emitted ?? 0) / status.total) * 100) : 0;

  return (
    <section className="card replay-card">
      <h2>Historical replay</h2>
      {!apiAvailable && (
        <p className="hint">
          Market-data API offline — start it with <code>python3 -m data.rest_api</code> (port 8787)
          to enable replay. The chart falls back to the engine snapshot series.
        </p>
      )}
      <div className="replay-controls">
        <button
          className="btn"
          disabled={!apiAvailable || busy}
          onClick={() => {
            void onConfigure();
          }}
        >
          Load {symbol} · {timeframe}
        </button>
        <button
          className="btn"
          disabled={!apiAvailable || busy || !loadedForSelection}
          onClick={() => void act({ action: playing ? "pause" : "play" })}
        >
          {playing ? "❚❚ Pause" : "▶ Play"}
        </button>
        <button
          className="btn"
          disabled={!apiAvailable || busy || !loadedForSelection}
          onClick={() => void act({ action: "step", value: 1 })}
        >
          Step +1
        </button>
        <button
          className="btn"
          disabled={!apiAvailable || busy || !loadedForSelection}
          onClick={() => void act({ action: "step", value: 10 })}
        >
          Step +10
        </button>
        <button
          className="btn"
          disabled={!apiAvailable || busy || !loadedForSelection}
          onClick={() => void act({ action: "reset" })}
        >
          ↺ Reset
        </button>
        <label className="replay-speed">
          Speed
          <select
            disabled={!apiAvailable || !loadedForSelection}
            value={status?.speed_items_per_second ?? 1}
            onChange={(e) => void act({ action: "speed", value: Number(e.target.value) })}
          >
            {SPEEDS.map((s) => (
              <option key={s} value={s}>{s}/s</option>
            ))}
          </select>
        </label>
      </div>
      <div className="replay-progress">
        <div className="meter">
          <div className="meter-fill" style={{ width: `${pct}%` }} />
        </div>
        <span className="hint">
          {!status?.initialized
            ? loadedForSelection === false && status
              ? `session loaded for ${status.symbol ?? "—"}`
              : "no replay session loaded"
            : `${status.emitted ?? 0}/${status.total ?? 0} bars · ${pct}%${
                status.finished ? " · finished" : playing ? " · playing" : " · paused"
              }`}
        </span>
      </div>
      {status?.initialized && (
        <p className="hint">
          dataset <code>{(status.dataset_hash ?? "").slice(0, 12)}…</code> · emission{" "}
          <code>{(status.emission_hash ?? "").slice(0, 12)}…</code> · identical inputs replay identically
        </p>
      )}
      {error && <p className="neg hint">Replay error: {error}</p>}
    </section>
  );
}
