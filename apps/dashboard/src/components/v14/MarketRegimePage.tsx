import { useEffect, useState } from "react";
import type { MarketRegime } from "../../api/v14";
import { fetchMarketRegime } from "../../api/v14";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader } from "./ui";
import { BarList, RegimeTimeline } from "./charts";

export default function MarketRegimePage() {
  const [data, setData] = useState<MarketRegime | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    let cancelled = false;
    fetchMarketRegime().then((res) => {
      if (cancelled) return;
      if (res) { setData(res); setState("ready"); }
      else setState("error");
    });
    return () => { cancelled = true; };
  }, []);

  const ev = data?.evaluation_second_half;
  const dist = data?.distribution_full_history ?? {};
  const total = Object.values(dist).reduce((a, b) => a + b, 0) || 1;

  return (
    <div>
      <SectionHeader
        title="Market Regime Monitor"
        hint="Rule-defined cross-asset regimes from trailing aggregates (definitions fixed a priori — see below). Descriptive labels on synthetic data, not predictions. The collapsed V1.2 Transformer regime head is not reused."
      />
      {state === "loading" && <LoadingState message="Classifying market regimes from trailing aggregates…" />}
      {state === "error" && <ErrorState message="Regime monitor unavailable. Ensure synthetic datasets are generated and the API is running." />}
      {state === "ready" && data && (
        <>
          <div className="v14-metric-grid">
            <MetricCard label="Current regime" value={data.current_regime ?? "—"} sub="latest sampled bar" />
            <MetricCard
              label="Regime macro-F1 (vs majority vote)"
              value={ev?.macro_f1 != null ? ev.macro_f1.toFixed(3) : "—"}
              sub="second half; reference is itself heuristic"
            />
            <MetricCard
              label="Persistence baseline accuracy"
              value={ev?.persistence_baseline_accuracy != null ? ev.persistence_baseline_accuracy.toFixed(3) : "—"}
              sub="previous label predicts current"
            />
            <MetricCard
              label="Agreement with majority reference"
              value={ev?.accuracy_vs_reference != null ? ev.accuracy_vs_reference.toFixed(3) : "—"}
              sub="definitional overlap, not skill"
            />
          </div>
          <ChartCard title="Historical regime timeline">
            {data.timeline.length ? (
              <RegimeTimeline points={data.timeline} />
            ) : (
              <EmptyState message="Not enough aligned history for regime classification yet." />
            )}
          </ChartCard>
          <div className="v14-chart-grid">
            <ChartCard title="Regime distribution (full history)">
              <BarList
                rows={Object.entries(dist).map(([label, v]) => ({
                  label,
                  value: v / total,
                  display: `${((v / total) * 100).toFixed(1)}% (n=${v})`,
                }))}
              />
            </ChartCard>
            <ChartCard title="Label definitions (fixed a priori)">
              <ul className="intel-list">
                {Object.entries(data.definitions ?? {}).map(([k, v]) => (
                  <li key={k}><strong>{k}:</strong> {v}</li>
                ))}
              </ul>
            </ChartCard>
          </div>
          {ev?.per_class && (
            <ChartCard title="Per-class precision / recall / F1 vs majority-vote reference (second half)">
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Regime per-class metrics">
                  <thead><tr><th>Regime</th><th>Precision</th><th>Recall</th><th>F1</th><th>Support</th></tr></thead>
                  <tbody>
                    {Object.entries(ev.per_class).map(([label, m]) => (
                      <tr key={label}>
                        <td>{label}</td>
                        <td>{m.precision.toFixed(3)}</td>
                        <td>{m.recall.toFixed(3)}</td>
                        <td>{m.f1.toFixed(3)}</td>
                        <td>{m.support}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <ul className="intel-list">
                {(ev.limitations ?? []).map((l, i) => <li key={i}>{l}</li>)}
              </ul>
            </ChartCard>
          )}
        </>
      )}
    </div>
  );
}
