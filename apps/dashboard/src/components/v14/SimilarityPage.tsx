import { useEffect, useState } from "react";
import type { SimilarityResponse } from "../../api/v14";
import { fetchSimilarity } from "../../api/v14";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader, Selector } from "./ui";
import { BarList } from "./charts";

export default function SimilarityPage() {
  const [asset, setAsset] = useState("SYNTH_NVDA");
  const [data, setData] = useState<SimilarityResponse | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    fetchSimilarity(asset).then((res) => {
      if (cancelled) return;
      if (res) { setData(res); setState("ready"); }
      else setState("error");
    });
    return () => { cancelled = true; };
  }, [asset]);

  const neighbours = data?.selected_asset?.neighbours ?? [];
  const assets = data?.assets ?? ["SYNTH_NVDA", "SYNTH_AMD", "SYNTH_AAPL", "SYNTH_MSFT", "SYNTH_SENSEX"];

  return (
    <div>
      <SectionHeader
        title="Asset Similarity"
        hint="Z-standardized Euclidean distance over calculated characteristics (returns, volatility, skew, kurtosis, drawdown, volume, autocorrelation, regime mix). Similarity = 1/(1+distance). Large scales cannot dominate."
      />
      <div className="v14-controls">
        <Selector label="Asset" value={asset} options={assets} onChange={setAsset} />
      </div>
      {state === "loading" && <LoadingState />}
      {state === "error" && <ErrorState message="Similarity unavailable. Build asset profiles first (scripts/generate_v13_data.py)." />}
      {state === "ready" && data && data.status !== "ok" && (
        <EmptyState message={`Insufficient data for similarity: ${data.reason ?? "not enough complete feature vectors"}.`} />
      )}
      {state === "ready" && data?.status === "ok" && (
        <>
          <div className="v14-metric-grid">
            <MetricCard label="Features used" value={String(data.features_used?.length ?? "—")} sub={(data.features_used ?? []).slice(0, 4).join(", ") + "…"} />
            <MetricCard label="Nearest neighbour" value={neighbours[0]?.asset_id.replace("SYNTH_", "") ?? "—"} sub={neighbours[0] ? `similarity ${neighbours[0].similarity.toFixed(3)}` : ""} />
            <MetricCard label="Most distant" value={neighbours[neighbours.length - 1]?.asset_id.replace("SYNTH_", "") ?? "—"} sub={neighbours.length ? `similarity ${neighbours[neighbours.length - 1].similarity.toFixed(3)}` : ""} />
          </div>
          <ChartCard title={`Nearest neighbours of ${asset}`}>
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Ranked nearest neighbours">
                <thead>
                  <tr><th>Rank</th><th>Asset</th><th>Similarity</th><th>Distance</th><th>Largest contributing features</th></tr>
                </thead>
                <tbody>
                  {neighbours.map((n, i) => (
                    <tr key={n.asset_id}>
                      <td>{i + 1}</td>
                      <td>{n.asset_id}</td>
                      <td>{n.similarity.toFixed(3)}</td>
                      <td>{n.distance.toFixed(3)}</td>
                      <td>
                        {n.largest_contributors.map((c) => `${c.feature.replace("regime_", "reg:")} ${(c.share * 100).toFixed(0)}%`).join(" · ")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ChartCard>
          {neighbours[0] && (
            <ChartCard title={`Why ${asset.replace("SYNTH_", "")} ≈ ${neighbours[0].asset_id.replace("SYNTH_", "")} (feature contribution shares)`}>
              <BarList
                rows={Object.entries(neighbours[0].feature_contributions ?? {})
                  .sort((a, b) => b[1] - a[1])
                  .slice(0, 8)
                  .map(([label, v]) => ({ label, value: v, display: `${(v * 100).toFixed(1)}%` }))}
              />
              <p className="hint">Shares sum to 100% of the pair's squared standardized distance — the features that differ most between the two assets.</p>
            </ChartCard>
          )}
        </>
      )}
    </div>
  );
}
