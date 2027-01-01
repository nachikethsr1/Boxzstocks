import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v15";
import { fetchOverview, fmtPct } from "../../api/v15";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader } from "../v14/ui";

export default function ResearchOverviewPage() {
  const [data, setData] = useState<AnyObj | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    fetchOverview().then((res) => {
      if (res) { setData(res); setState("ready"); }
      else setState("error");
    });
  }, []);

  return (
    <div>
      <SectionHeader
        title="Research Overview"
        hint="V1.5 historical research foundation over the canonical store. All results are simulated/hypothetical on stored data — no real trading exists in this system."
      />
      {state === "loading" && <LoadingState />}
      {state === "error" && <ErrorState message="Research overview unavailable. Start the REST API (python3 -m data.rest_api) and import/generate data first." />}
      {state === "ready" && data && (
        <>
          <div className="v14-metric-grid">
            <MetricCard label="Instruments registered" value={String(data.instrument_count ?? "—")} sub={`${data.instruments_with_data ?? "—"} with stored bars`} />
            <MetricCard label="Providers configured" value={String((data.providers ?? []).filter((p: AnyObj) => p.status === "configured").length)} sub="licensed provider: not configured (honest)" />
            <MetricCard label="Stored backtests" value={String((data.recent_backtests ?? []).length)} sub="simulated, deterministic IDs" />
            <MetricCard label="Quality warnings" value={String((data.data_quality_warnings ?? []).length)} sub="latest reports needing review" />
            <MetricCard label="Algorithm version" value={String(data.algorithm_version ?? "—")} sub="research_engine" />
          </div>
          <ChartCard title="Recent simulated backtests">
            {(data.recent_backtests ?? []).length ? (
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Recent backtests">
                  <thead><tr><th>Backtest</th><th>Strategy</th><th>Instrument</th><th>Total return</th><th>Excess vs buy-and-hold</th><th>Max drawdown</th><th>Trades</th></tr></thead>
                  <tbody>
                    {(data.recent_backtests ?? []).map((b: AnyObj) => (
                      <tr key={b.backtest_id}>
                        <td className="dim">{String(b.backtest_id).slice(0, 14)}…</td>
                        <td>{b.strategy_id}</td>
                        <td>{b.symbol}</td>
                        <td>{fmtPct(b.total_return)}</td>
                        <td>{b.excess_vs_buy_and_hold != null ? fmtPct(b.excess_vs_buy_and_hold) : "—"}</td>
                        <td>{fmtPct(b.max_drawdown)}</td>
                        <td>{b.trade_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState message="No backtests stored yet. Run one in the Strategy Laboratory." />
            )}
          </ChartCard>
          <ChartCard title="Data-quality warnings (latest reports)">
            {(data.data_quality_warnings ?? []).length ? (
              <ul className="intel-list">
                {(data.data_quality_warnings ?? []).map((w: AnyObj) => (
                  <li key={w.report_id}>
                    <strong>{w.symbol}</strong> ({w.timeframe}): overall <strong>{w.overall_status}</strong> — {w.bar_count} bars. Review in Market Explorer.
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState message="No quality warnings recorded. Run a quality check in Market Explorer." />
            )}
          </ChartCard>
          <p className="hint">{data.label}</p>
        </>
      )}
    </div>
  );
}
