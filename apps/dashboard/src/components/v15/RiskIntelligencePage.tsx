import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v15";
import { fetchBacktest, fetchBacktests, fmtNum, fmtPct, runRobustness } from "../../api/v15";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader, Selector } from "../v14/ui";
import { BarList, LineChart } from "../v14/charts";

export default function RiskIntelligencePage() {
  const [runs, setRuns] = useState<AnyObj[]>([]);
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<AnyObj | null>(null);
  const [rob, setRob] = useState<AnyObj | null>(null);
  const [robRunning, setRobRunning] = useState(false);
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
    setRob(null);
    fetchBacktest(selected).then((res) => setDetail(res));
  }, [selected]);

  const metrics = detail?.metrics as AnyObj | undefined;
  const perf = metrics?.performance as AnyObj | undefined;
  const risk = metrics?.risk as AnyObj | undefined;

  const doRobustness = async () => {
    if (!detail) return;
    setRobRunning(true);
    const res = await runRobustness({
      symbol: detail.symbol, timeframe: detail.timeframe,
      strategy_id: detail.strategy_id, params: detail.params, config: detail.config,
    });
    setRobRunning(false);
    if (res) setRob(res);
  };

  const foldPoints = ((rob?.walk_forward?.folds ?? []) as AnyObj[]).map((f, i) => ({
    ts: f.first_ts as number, value: (f.total_return ?? 0) * 100,
    label: i,
  }));

  return (
    <div>
      <SectionHeader
        title="Risk Intelligence"
        hint="Drawdown, volatility, Sharpe/Sortino/Calmar, VaR and exposure — each with documented assumptions; insufficient samples show warnings, never invented numbers. Robustness runs parameter sensitivity, cost stress and chronological walk-forward folds."
      />
      {state === "loading" && <LoadingState />}
      {state === "error" && <ErrorState message="Risk data unavailable (API unreachable)." />}
      {state === "ready" && !runs.length && <EmptyState message="No stored backtests to analyse. Run one in the Strategy Laboratory." />}
      {state === "ready" && runs.length > 0 && (
        <>
          <div className="v14-controls">
            <Selector label="Stored backtest" value={selected}
              options={runs.map((r) => `${r.backtest_id} · ${r.strategy_id} · ${r.symbol}`)}
              onChange={(v) => setSelected(v.split(" · ")[0])} />
            <button type="button" className="v14-button" onClick={doRobustness} disabled={robRunning || !detail}>
              {robRunning ? "Running robustness…" : "Run robustness suite"}
            </button>
          </div>
          {!detail ? <LoadingState message="Loading risk metrics…" /> : (
            <>
              <div className="v14-metric-grid">
                <MetricCard label="Max drawdown" value={fmtPct(risk?.max_drawdown)} sub={`over ${risk?.max_drawdown_duration_bars ?? "—"} bars`} />
                <MetricCard label="Volatility (annualised)" value={fmtPct(risk?.volatility_annualised)} sub="documented annualisation" />
                <MetricCard label="Sharpe" value={fmtNum(risk?.sharpe)} sub={`rf=${metrics?.assumptions?.risk_free_annual ?? "—"}`} />
                <MetricCard label="Sortino" value={fmtNum(risk?.sortino)} sub="downside deviation based" />
                <MetricCard label="Calmar" value={fmtNum(risk?.calmar)} sub="ann. return / |max DD|" />
                <MetricCard label="VaR 95 (per bar)" value={fmtPct(risk?.var_95_bar)} sub={risk?.var_95_bar == null ? "insufficient history" : "historical quantile"} />
                <MetricCard label="CVaR 95 (per bar)" value={fmtPct(risk?.cvar_95_bar)} sub="expected tail loss" />
                <MetricCard label="Exposure" value={fmtPct(risk?.exposure_bar_fraction, 0)} sub="share of bars invested" />
                <MetricCard label="Win rate" value={fmtPct(perf?.win_rate, 1)} sub={`${perf?.round_trips ?? "—"} round trips`} />
                <MetricCard label="Profit factor" value={fmtNum(perf?.profit_factor)} sub="gross profit / gross loss" />
              </div>
              {(metrics?.insufficient ?? []).map((s: string, i: number) => (
                <p key={i} className="hint">⚠ Insufficient evidence: {s}</p>
              ))}
              <p className="hint">
                Assumptions: bars/year {metrics?.assumptions?.bars_per_year ?? "—"} ({metrics?.assumptions?.annualisation ?? ""}) ·
                VaR method: {metrics?.assumptions?.var_method ?? "—"}.
                All metrics describe this SIMULATED backtest on stored data.
              </p>
            </>
          )}
          {rob && (
            <>
              <ChartCard title="Walk-forward folds (fixed parameters, chronological)">
                {foldPoints.length ? (
                  <LineChart series={[{ label: "fold return %", color: "#5aa9e6", points: foldPoints.map((p) => ({ ts: p.ts, value: p.value })) }]} yLabel="fold return %" />
                ) : <EmptyState message="Insufficient bars for folds." />}
                <div className="intel-table-wrap">
                  <table className="intel-table" aria-label="Walk-forward folds">
                    <thead><tr><th>Fold</th><th>Bars</th><th>Total return</th><th>Max drawdown</th><th>Sharpe</th><th>Trades</th></tr></thead>
                    <tbody>
                      {((rob.walk_forward?.folds ?? []) as AnyObj[]).map((f) => (
                        <tr key={f.fold}>
                          <td>{f.fold}</td><td>{f.bars}</td><td>{fmtPct(f.total_return)}</td>
                          <td>{fmtPct(f.max_drawdown)}</td><td>{fmtNum(f.sharpe)}</td><td>{f.trade_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="hint">
                  Positive-fold fraction: {rob.walk_forward?.fold_positive_fraction ?? "—"} ·
                  fold-return stdev: {fmtNum(rob.walk_forward?.fold_return_stdev)} ·
                  parameters were NOT re-selected per fold.
                </p>
              </ChartCard>
              <div className="v14-chart-grid">
                <ChartCard title="Cost & delay stress (simulated total return)">
                  <BarList rows={Object.entries((rob.cost_stress?.stress ?? {}) as Record<string, AnyObj>).map(([k, v]) => ({
                    label: k, value: v.total_return ?? 0, display: fmtPct(v.total_return),
                  }))} />
                </ChartCard>
                <ChartCard title="Parameter sensitivity summary">
                  <p className="hint">
                    Variants: {rob.parameter_sensitivity?.summary?.n_variants} ·
                    positive fraction: {rob.parameter_sensitivity?.summary?.positive_fraction ?? "—"} ·
                    fragile (documented rule): {String(rob.parameter_sensitivity?.summary?.fragile_by_documented_rule)}
                  </p>
                  <BarList rows={((rob.parameter_sensitivity?.variants ?? []) as AnyObj[]).map((v) => ({
                    label: v.variant, value: v.total_return ?? 0, display: fmtPct(v.total_return),
                  }))} />
                </ChartCard>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
