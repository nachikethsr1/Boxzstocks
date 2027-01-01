import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v15";
import { fetchCandles15, fetchFeatures15, fetchInstruments, fetchQuality15 } from "../../api/v15";
import { ChartCard, EmptyState, ErrorState, LoadingState, SectionHeader, Selector } from "../v14/ui";
import { LineChart } from "../v14/charts";

const FEATURE_CHOICES = ["rsi_14", "macd", "bollinger_pctb_20", "rolling_vol_50", "relative_volume_20", "atr_14"];
const TIMEFRAMES = ["5m", "15m", "30m", "1h", "1d"];

export default function MarketExplorerPage() {
  const [symbols, setSymbols] = useState<string[]>([]);
  const [symbol, setSymbol] = useState("");
  const [tf, setTf] = useState("5m");
  const [feature, setFeature] = useState("rsi_14");
  const [candles, setCandles] = useState<AnyObj | null>(null);
  const [feat, setFeat] = useState<AnyObj | null>(null);
  const [quality, setQuality] = useState<AnyObj | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    fetchInstruments().then((res) => {
      const withData = ((res?.instruments ?? []) as AnyObj[])
        .filter((i) => i.availability && Object.keys(i.availability).length)
        .map((i) => i.internal_id);
      setSymbols(withData);
      if (withData.length && !symbol) setSymbol(withData.includes("SYNTH_NVDA") ? "SYNTH_NVDA" : withData[0]);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!symbol) return;
    let cancelled = false;
    setState("loading");
    Promise.all([
      fetchCandles15(symbol, tf),
      fetchFeatures15(symbol, tf, feature),
      fetchQuality15(symbol, tf),
    ]).then(([c, f, q]) => {
      if (cancelled) return;
      setCandles(c); setFeat(f); setQuality(q);
      setState(c ? "ready" : "error");
    });
    return () => { cancelled = true; };
  }, [symbol, tf, feature]);

  const closePts = ((candles?.candles ?? []) as AnyObj[]).map((c) => ({ ts: c.ts as number, value: c.close as number }));
  const volPts = ((candles?.candles ?? []) as AnyObj[]).map((c) => ({ ts: c.ts as number, value: c.volume as number }));
  const featPts = ((feat?.series?.[feature] ?? []) as { ts: number; value: number }[]);

  return (
    <div>
      <SectionHeader
        title="Market Explorer"
        hint="Stored historical/synthetic bars with causal indicators and the V1.5 data-quality report. Missing bars are absent — never fabricated. Synthetic data is labelled."
      />
      <div className="v14-controls">
        <Selector label="Instrument" value={symbol} options={symbols} onChange={setSymbol} />
        <Selector label="Timeframe" value={tf} options={TIMEFRAMES} onChange={setTf} />
        <Selector label="Indicator / feature" value={feature} options={FEATURE_CHOICES} onChange={setFeature} />
      </div>
      {state === "loading" && <LoadingState message="Loading stored bars and causal features…" />}
      {state === "error" && <ErrorState message="No stored bars for this instrument/timeframe. Import a CSV (daily/intraday) or generate synthetic data first." />}
      {state === "ready" && (
        <>
          <ChartCard title={`Close price — ${symbol} (${tf})`}>
            {closePts.length ? <LineChart series={[{ label: "close", color: "#5aa9e6", points: closePts }]} yLabel="close" /> : <EmptyState message="No bars in this window." />}
          </ChartCard>
          <div className="v14-chart-grid">
            <ChartCard title="Volume">
              {volPts.length ? <LineChart series={[{ label: "volume", color: "#8ea0b3", points: volPts }]} yLabel="volume" zeroLine={false} /> : <EmptyState message="No volume data." />}
            </ChartCard>
            <ChartCard title={`${feature} (causal, trailing only)`}>
              {featPts.length ? <LineChart series={[{ label: feature, color: "#e8a13a", points: featPts }]} yLabel={feature} /> : <EmptyState message="Feature in warm-up / insufficient bars." />}
              {feat?.catalog?.[feature] && (
                <p className="hint">
                  Formula: {feat.catalog[feature].formula} · lookback {String(feat.catalog[feature].lookback)} ·
                  warm-up {String(feat.catalog[feature].warmup)} · units {feat.catalog[feature].units} ·
                  limitation: {feat.catalog[feature].limitations}
                </p>
              )}
            </ChartCard>
          </div>
          {quality && (
            <ChartCard title={`Data quality — overall: ${quality.overall_status} (${quality.bar_count} bars)`}>
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Data quality checks">
                  <thead><tr><th>Check</th><th>Status</th><th>Count</th><th>Detail</th></tr></thead>
                  <tbody>
                    {(quality.checks ?? []).map((c: AnyObj) => (
                      <tr key={c.check}>
                        <td>{c.check}</td><td>{c.status}</td><td>{c.count}</td><td>{c.detail}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="hint">
                Sources: {Object.entries(quality.by_source ?? {}).map(([k, v]) => `${k}=${v}`).join(", ") || "n/a"} ·
                dataset hash {(quality.dataset_hash ?? "").slice(0, 12)}…
              </p>
            </ChartCard>
          )}
        </>
      )}
    </div>
  );
}
