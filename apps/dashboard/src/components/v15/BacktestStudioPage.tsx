import { useEffect, useMemo, useState } from "react";
import type { AnyObj } from "../../api/v15";
import { fetchBacktest, fetchBacktests, fmtPct } from "../../api/v15";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader, Selector } from "../v14/ui";
import { LineChart } from "../v14/charts";

function drawdownSeries(curve: AnyObj[]) {
  let peak = -Infinity;
  return curve.map((p) => {
    peak = Math.max(peak, p.equity as number);
    return { ts: p.ts as number, value: peak > 0 ? (p.equity / peak - 1) * 100 : 0 };
  });
}

export default function BacktestStudioPage() {
  const [runs, setRuns] = useState<AnyObj[]>([]);
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<AnyObj | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    fetchBacktests().then((res) => {
      if (res) {
        const list = (res.backtests ?? []) as AnyObj[];
        setRuns(list);
        if (list.length) setSelected(list[0].backtest_id);
        setState("ready");
      } else setState("error");
    });
  }, []);

  useEffect(() => {
    if (!selected) return;
    fetchBacktest(selected).then((res) => setDetail(res));
  }, [selected]);

  const result = detail?.result as AnyObj | undefined;
  const equity = useMemo(() => (result?.equity_curve ?? []) as AnyObj[], [result]);
  const bench = useMemo(
    () => ((result?.benchmarks?.buy_and_hold?.equity_curve ?? []) as AnyObj[]),
    [result],
  );
  const metrics = detail?.metrics as AnyObj | undefined;

  return (
    <div>
      <SectionHeader
        title="Backtest Studio"
        hint="Historical simulated equity vs the buy-and-hold benchmark (identical costs), drawdown, and every simulated fill with its execution assumptions."
      />
      {state === "loading" && <LoadingState />}
      {state === "error" && <ErrorState message="Backtests unavailable (API unreachable)." />}
      {state === "ready" && !runs.length && <EmptyState message="No stored backtests. Run one in the Strategy Laboratory first." />}
      {state === "ready" && runs.length > 0 && (
        <>
          <div className="v14-controls">
            <Selector label="Stored backtest" value={selected}
              options={runs.map((r) => `${r.backtest_id} · ${r.strategy_id} · ${r.symbol}`)}
              onChange={(v) => setSelected(v.split(" · ")[0])} />
          </div>
          {!detail ? (
            <LoadingState message="Loading backtest detail…" />
          ) : (
            <>
              <div className="v14-metric-grid">
                <MetricCard label="Simulated total return" value={fmtPct(result?.total_return)} sub={`${detail.strategy_id} on ${detail.symbol} (${detail.timeframe})`} />
                <MetricCard label="Final equity (virtual)" value={result?.final_equity != null ? `$${Number(result.final_equity).toFixed(2)}` : "—"} sub={`from $${detail.config?.initial_balance ?? "—"}`} />
                <MetricCard label="Max drawdown" value={fmtPct(metrics?.risk?.max_drawdown)} sub={`duration ${metrics?.risk?.max_drawdown_duration_bars ?? "—"} bars`} />
                <MetricCard label="Simulated fills" value={String(result?.trade_count ?? "—")} sub="hypothetical executions" />
              </div>
              <ChartCard title="Equity curve vs buy-and-hold benchmark (virtual $)">
                {equity.length ? (
                  <LineChart series={[
                    { label: "strategy", color: "#4cc38a", points: equity.map((p) => ({ ts: p.ts, value: p.equity })) },
                    { label: "buy-and-hold", color: "#5aa9e6", points: bench.map((p) => ({ ts: p.ts, value: p.equity })) },
                  ]} yLabel="virtual equity $" />
                ) : <EmptyState message="No equity curve stored." />}
              </ChartCard>
              <ChartCard title="Drawdown (%)">
                {equity.length ? (
                  <LineChart series={[{ label: "drawdown", color: "#e5534b", points: drawdownSeries(equity) }]} yLabel="drawdown %" />
                ) : <EmptyState message="No drawdown data." />}
              </ChartCard>
              <div className="v14-chart-grid">
                <ChartCard title="Execution assumptions (stored)">
                  <pre className="v14-json">{JSON.stringify(detail.config, null, 2)}</pre>
                  <p className="hint">{result?.execution_model}</p>
                  <p className="hint">
                    Params: {JSON.stringify(detail.params)} · dataset hash {String(detail.dataset_hash).slice(0, 16)}…
                  </p>
                </ChartCard>
                <ChartCard title="Simulated fills (first 60)">
                  {(result?.trades ?? []).length ? (
                    <div className="intel-table-wrap">
                      <table className="intel-table" aria-label="Simulated fills">
                        <thead><tr><th>Exec ts</th><th>Side</th><th>Price</th><th>Qty</th><th>Commission</th></tr></thead>
                        <tbody>
                          {((result?.trades ?? []) as AnyObj[]).slice(0, 60).map((t, i) => (
                            <tr key={i}>
                              <td>{new Date(t.execution_ts * 1000).toISOString().slice(0, 19).replace("T", " ")}</td>
                              <td>{t.side}</td><td>{Number(t.price).toFixed(4)}</td>
                              <td>{Number(t.qty).toFixed(4)}</td><td>{Number(t.commission).toFixed(2)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : <EmptyState message="No fills (flat strategy or insufficient signal variation)." />}
                </ChartCard>
              </div>
              {(result?.warnings ?? []).map((w: string, i: number) => <p key={i} className="hint">⚠ {w}</p>)}
            </>
          )}
        </>
      )}
    </div>
  );
}
