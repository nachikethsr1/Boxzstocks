import { useEffect, useState } from "react";
import type { MarketOverview } from "../../api/v14";
import { fetchMarketOverview } from "../../api/v14";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader, Selector } from "./ui";
import { BarList, LineChart } from "./charts";

export default function MarketOverviewPage() {
  const [tf, setTf] = useState("5m");
  const [data, setData] = useState<MarketOverview | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    fetchMarketOverview(tf).then((res) => {
      if (cancelled) return;
      if (res) { setData(res); setState("ready"); }
      else setState("error");
    });
    return () => { cancelled = true; };
  }, [tf]);

  return (
    <div>
      <SectionHeader
        title="Market Overview"
        hint="Equal-weighted aggregates over timestamp-aligned synthetic assets. Missing observations are excluded — never zero-filled."
      />
      <div className="v14-controls">
        <Selector label="Timeframe" value={tf} options={["5m", "15m", "1h"]} onChange={setTf} />
      </div>
      {state === "loading" && <LoadingState />}
      {state === "error" && <ErrorState message="Market overview unavailable. Run python3 scripts/generate_v13_data.py, then restart the REST API." />}
      {state === "ready" && data && (
        <>
          <div className="v14-metric-grid">
            <MetricCard label="Assets in universe" value={String(data.summary.assets?.length ?? "—")} sub={(data.summary.assets ?? []).join(", ")} />
            <MetricCard
              label="Latest % positive"
              value={data.summary.latest_percent_positive != null ? `${(data.summary.latest_percent_positive * 100).toFixed(0)}%` : "—"}
              sub="share of assets with positive return at latest bar"
            />
            <MetricCard
              label="Avg pairwise correlation"
              value={data.summary.average_correlation_latest != null ? Number(data.summary.average_correlation_latest).toFixed(3) : "—"}
              sub="latest rolling window"
            />
            <MetricCard
              label="Median volatility percentile"
              value={data.summary.median_volatility_trailing_percentile != null ? `${(Number(data.summary.median_volatility_trailing_percentile) * 100).toFixed(0)}th` : "—"}
              sub="latest median vol vs its own history"
            />
            <MetricCard
              label="Mean EW return / bar"
              value={data.summary.mean_equal_weighted_return_percent != null ? `${Number(data.summary.mean_equal_weighted_return_percent).toFixed(4)}%` : "—"}
              sub="equal-weighted across assets"
            />
            <MetricCard
              label="Latest dispersion"
              value={data.summary.latest_dispersion_percent != null ? `${Number(data.summary.latest_dispersion_percent).toFixed(3)}%` : "—"}
              sub="cross-sectional std at latest bar"
            />
          </div>
          <div className="v14-chart-grid">
            <ChartCard title="Equal-weighted cumulative return (%)">
              <LineChart
                series={[{ label: "EW cumulative", color: "#4cc38a", points: data.series.equal_weighted_cumulative_percent }]}
                yLabel="cumulative %"
              />
            </ChartCard>
            <ChartCard title="Breadth (% assets positive)">
              <LineChart
                series={[{ label: "% positive", color: "#5aa9e6", points: data.series.percent_positive.map((p) => ({ ts: p.ts, value: p.value * 100 })) }]}
                yLabel="% positive"
              />
            </ChartCard>
            <ChartCard title="Median asset volatility (rolling)">
              <LineChart
                series={[{ label: "median vol", color: "#e8a13a", points: data.series.median_volatility }]}
                yLabel="volatility"
                zeroLine={false}
              />
            </ChartCard>
            <ChartCard title="Average pairwise correlation (rolling 100)">
              <LineChart
                series={[{
                  label: "avg corr",
                  color: "#9a7ee6",
                  points: data.series.average_pairwise_correlation
                    .filter((p) => p.average_correlation != null)
                    .map((p) => ({ ts: p.ts, value: p.average_correlation as number })),
                }]}
                yLabel="correlation"
              />
            </ChartCard>
          </div>
          {data.series.regime_distribution && (
            <ChartCard title="Asset regime distribution (sampled bars, synthetic heuristic)">
              <BarList
                rows={Object.entries(data.series.regime_distribution).map(([label, v]) => ({
                  label,
                  value: v.fraction ?? 0,
                  display: `${((v.fraction ?? 0) * 100).toFixed(1)}% (n=${v.count})`,
                }))}
              />
            </ChartCard>
          )}
          <p className="hint">
            Dataset hash: {data.dataset_hash?.slice(0, 16)}… · Aggregates describe the synthetic
            universe only; they are not market-wide real measurements.
          </p>
        </>
      )}
      {state === "ready" && !data && <EmptyState message="No market data returned." />}
    </div>
  );
}
