import type { AssetSummary } from "../../api/v13";
import { fmtNum } from "../../api/state";

interface Props {
  assets: AssetSummary[];
  selected: string | null;
  onSelect: (assetId: string) => void;
}

export default function AssetExplorer({ assets, selected, onSelect }: Props) {
  if (!assets.length) {
    return (
      <p className="hint">
        No synthetic assets found. Run <code>python3 scripts/generate_v13_data.py</code> to generate
        the five demo datasets (NVIDIA / AMD / Apple / Microsoft / BSE Sensex — synthetic).
      </p>
    );
  }
  return (
    <div className="asset-grid">
      {assets.map((a) => (
        <button
          key={a.asset_id}
          type="button"
          className={`asset-card${selected === a.asset_id ? " selected" : ""}`}
          onClick={() => onSelect(a.asset_id)}
        >
          <span className="asset-name">{a.display_name}</span>
          <span className="asset-meta">
            {a.symbol} · {a.asset_type} · {a.exchange ?? ""} · {a.currency ?? ""}
          </span>
          <span className="asset-meta">
            Origin: <strong>{a.data_origin}</strong> · Quality: simulated
          </span>
          <span className="asset-meta">
            Timeframes: {(a.available_timeframes ?? []).join(", ") || "—"}
          </span>
          <span className="asset-meta">
            Candles: {a.candle_count ? fmtNum(a.candle_count, 0) : "not generated"}
          </span>
          <span className="asset-meta">
            Profile:{" "}
            {a.profile_exists
              ? `v${a.profile_version ?? "?"} (${a.profile_status ?? "complete"}${a.cached ? ", cached" : ""})`
              : "not built"}
          </span>
          <span className="asset-meta">
            Last analysis: {typeof a.last_analysis_at === "string" ? a.last_analysis_at.replace("T", " ").slice(0, 19) : "—"}
          </span>
          <span className="asset-meta dim">
            Hash: {a.dataset_hash ? `${a.dataset_hash.slice(0, 12)}…` : "—"}
          </span>
        </button>
      ))}
    </div>
  );
}
