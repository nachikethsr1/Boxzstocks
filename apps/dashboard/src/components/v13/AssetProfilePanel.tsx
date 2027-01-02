import { useEffect, useState } from "react";
import {
  fetchAssetLimitations,
  fetchAssetPatterns,
  fetchAssetProfile,
  fetchAssetResearch,
  fetchAssetStatistics,
} from "../../api/v13";
import { fmtNum } from "../../api/state";

type AnyRecord = Record<string, unknown>;

function num(v: unknown, digits = 5): string {
  return typeof v === "number" ? v.toFixed(digits) : "—";
}

export default function AssetProfilePanel({ assetId }: { assetId: string }) {
  const [profile, setProfile] = useState<AnyRecord | null>(null);
  const [stats, setStats] = useState<AnyRecord | null>(null);
  const [patterns, setPatterns] = useState<AnyRecord[]>([]);
  const [research, setResearch] = useState<AnyRecord[]>([]);
  const [limitations, setLimitations] = useState<{ category: string; severity: string; description: string }[]>([]);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoaded(false);
    Promise.all([
      fetchAssetProfile(assetId),
      fetchAssetStatistics(assetId),
      fetchAssetPatterns(assetId),
      fetchAssetResearch(assetId),
      fetchAssetLimitations(assetId),
    ]).then(([p, s, pa, r, l]) => {
      if (cancelled) return;
      setProfile((p?.profile as AnyRecord) ?? null);
      setStats((s as unknown as AnyRecord) ?? null);
      setPatterns(pa?.patterns ?? []);
      setResearch(r?.experiments ?? []);
      setLimitations(l?.limitations ?? []);
      setLoaded(true);
    });
    return () => { cancelled = true; };
  }, [assetId]);

  if (!loaded) return <p className="hint">Loading asset intelligence profile…</p>;
  if (!profile) {
    return (
      <p className="hint">
        No profile available yet for this asset. Run{" "}
        <code>python3 scripts/generate_v13_data.py</code> — profiles are built from the generated
        dataset and cached; nothing is shown until measured.
      </p>
    );
  }

  const summary = (profile.knowledge_summary ?? {}) as AnyRecord;
  const frames = ((stats?.timeframes ?? {}) as AnyRecord) as Record<string, AnyRecord>;
  const regimes = (frames["5m"]?.regime_distribution ?? {}) as Record<string, { count: number; fraction: number | null }>;
  const maxFrac = Math.max(0.0001, ...Object.values(regimes).map((r) => r?.fraction ?? 0));

  return (
    <div>
      <h3>Asset Intelligence Center — {assetId}</h3>
      <p className="hint">
        Synthetic profile computed from this asset's own generated dataset. Statistics describe the
        simulation generator, not the real company.
      </p>

      <div className="intel-two-col">
        <div>
          <h4>Knowledge summary</h4>
          {(
            [
              ["Historical characteristics", summary.historical_characteristics],
              ["Observed behaviours", summary.observed_behaviours],
              ["Research findings", summary.research_findings],
            ] as [string, unknown][]
          ).map(([label, items]) => (
            <div key={label}>
              <strong>{label}</strong>
              <ul className="intel-list">
                {(Array.isArray(items) ? items : []).map((t, i) => (
                  <li key={i}>{String(t)}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div>
          <h4>Regime distribution (5m, synthetic heuristic)</h4>
          {Object.entries(regimes).map(([name, r]) => (
            <div key={name} className="regime-row">
              <span className="regime-name">{name}</span>
              <span className="regime-bar">
                <span
                  className="regime-fill"
                  style={{ width: `${Math.round(((r?.fraction ?? 0) / maxFrac) * 100)}%` }}
                />
              </span>
              <span>{r ? `${((r.fraction ?? 0) * 100).toFixed(1)}% (n=${fmtNum(r.count, 0)})` : "—"}</span>
            </div>
          ))}
          <p className="hint">Labels are a documented synthetic heuristic — not verified real-world regimes.</p>
        </div>
      </div>

      <h4>Historical statistics by timeframe</h4>
      <div className="intel-table-wrap">
        <table className="intel-table" aria-label="Asset statistics by timeframe">
          <thead>
            <tr>
              <th>Timeframe</th><th>Bars</th><th>Mean ret</th><th>Vol (std)</th><th>Max DD</th>
              <th>Skew</th><th>Kurtosis</th><th>Avg volume</th><th>Roll vol (latest)</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(frames).map(([tf, s]) => (
              <tr key={tf}>
                <td>{tf}</td>
                <td>{fmtNum(Number(s.sample_count ?? 0), 0)}</td>
                <td>{num(s.mean_return)}</td>
                <td>{num(s.return_std)}</td>
                <td>{typeof s.max_drawdown === "number" ? `${(s.max_drawdown * 100).toFixed(1)}%` : "—"}</td>
                <td>{num(s.return_skewness, 3)}</td>
                <td>{num(s.return_kurtosis_excess, 3)}</td>
                <td>{num(s.average_volume, 0)}</td>
                <td>{num(s.rolling_volatility_latest)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h4>Discovered patterns (chronological holdout-tested)</h4>
      <div className="intel-table-wrap">
        <table className="intel-table" aria-label="Discovered patterns">
          <thead>
            <tr><th>Pattern</th><th>Category</th><th>Status</th><th>Holdout n</th><th>Holdout mean fwd ret</th><th>Hit rate &gt;0</th></tr>
          </thead>
          <tbody>
            {patterns.map((p) => {
              const ev = (p.evaluation ?? {}) as AnyRecord;
              const obs = (p.observations ?? {}) as AnyRecord;
              return (
                <tr key={String(p.pattern_id)}>
                  <td>{String(p.name)}</td>
                  <td>{String(p.category)}</td>
                  <td>{String(p.status)}</td>
                  <td>{fmtNum(Number(obs.holdout_occurrences ?? 0), 0)}</td>
                  <td>{num(ev.holdout_forward_return_mean)}</td>
                  <td>{typeof ev.holdout_hit_rate_positive === "number" ? ev.holdout_hit_rate_positive.toFixed(3) : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="hint">
        <code>insufficient_evidence</code> = too few holdout occurrences; no claim is made. Historical
        appearance alone never implies future reliability.
      </p>

      <h4>Historical experiments (baseline comparisons)</h4>
      <div className="intel-table-wrap">
        <table className="intel-table" aria-label="Research experiments">
          <thead>
            <tr><th>Experiment</th><th>Strategy</th><th>Status</th><th>Mean MAE (test)</th><th>Observations</th></tr>
          </thead>
          <tbody>
            {research.map((e) => {
              const res = (e.results ?? {}) as AnyRecord;
              return (
                <tr key={String(e.experiment_id)}>
                  <td>{String(e.experiment_id)}</td>
                  <td>{String(e.strategy_name)}</td>
                  <td>{String(e.status)}</td>
                  <td>{num(res.mean_mae)}</td>
                  <td>{e.number_of_observations != null ? fmtNum(Number(e.number_of_observations), 0) : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <h4>Known limitations</h4>
      <ul className="intel-list">
        {limitations.map((l, i) => (
          <li key={i}>
            <strong>{l.category} ({l.severity}):</strong> {l.description}
          </li>
        ))}
      </ul>
    </div>
  );
}
