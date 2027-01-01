import { useEffect, useMemo, useState } from "react";
import type { AnyObj } from "../../api/v15";
import { fetchBacktests, fetchInstruments, fetchStrategies, fmtPct, runBacktest } from "../../api/v15";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader, Selector } from "../v14/ui";

export default function StrategyLabPage() {
  const [strategies, setStrategies] = useState<AnyObj[]>([]);
  const [symbols, setSymbols] = useState<string[]>([]);
  const [strategyId, setStrategyId] = useState("ma_crossover");
  const [symbol, setSymbol] = useState("SYNTH_NVDA");
  const [tf, setTf] = useState("5m");
  const [params, setParams] = useState<Record<string, string>>({});
  const [cfg, setCfg] = useState({ initial_balance: "10000", commission_bps: "5", slippage_bps: "5", spread_bps: "0", execution_delay_bars: "1", max_exposure: "0.95" });
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<AnyObj | null>(null);
  const [runError, setRunError] = useState("");
  const [runs, setRuns] = useState<AnyObj[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    Promise.all([fetchStrategies(), fetchInstruments(), fetchBacktests()]).then(([s, inst, bt]) => {
      if (s) setStrategies((s.strategies ?? []) as AnyObj[]);
      const withData = ((inst?.instruments ?? []) as AnyObj[])
        .filter((i) => i.availability && Object.keys(i.availability).length)
        .map((i) => i.internal_id);
      setSymbols(withData);
      if (withData.length) setSymbol(withData.includes("SYNTH_NVDA") ? "SYNTH_NVDA" : withData[0]);
      setRuns((bt?.backtests ?? []) as AnyObj[]);
      setState(s ? "ready" : "error");
    });
  }, []);

  const current = useMemo(() => strategies.find((s) => s.strategy_id === strategyId), [strategies, strategyId]);
  const paramDefs: Record<string, number> = current?.parameters ?? {};

  useEffect(() => {
    const init: Record<string, string> = {};
    Object.entries(paramDefs).forEach(([k, v]) => { init[k] = String(v); });
    setParams(init);
  }, [strategyId, strategies]); // eslint-disable-line react-hooks/exhaustive-deps

  const doRun = async () => {
    setRunning(true);
    setRunError("");
    const numParams: AnyObj = {};
    Object.entries(params).forEach(([k, v]) => { numParams[k] = Number(v); });
    const config: AnyObj = {};
    Object.entries(cfg).forEach(([k, v]) => { config[k] = Number(v); });
    const res = await runBacktest({ symbol, timeframe: tf, strategy_id: strategyId, params: numParams, config });
    setRunning(false);
    if (res && res.status === "ok") {
      setResult(res);
      const bt = await fetchBacktests();
      if (bt) setRuns((bt.backtests ?? []) as AnyObj[]);
    } else {
      setResult(null);
      setRunError(res ? `Backtest not run: ${res.reason ?? res.status ?? "unknown error"}` : "Backtest request failed (API unreachable or invalid parameters).");
    }
  };

  return (
    <div>
      <SectionHeader
        title="Strategy Laboratory"
        hint="Experimental research rules over stored history. Configure a hypothetical experiment — costs, slippage and execution delay are explicit and stored. Results are simulations, not recommendations."
      />
      {state === "loading" && <LoadingState />}
      {state === "error" && <ErrorState message="Strategy library unavailable (API unreachable)." />}
      {state === "ready" && (
        <>
          <div className="v14-controls">
            <Selector label="Strategy" value={strategyId} options={strategies.map((s) => s.strategy_id)} onChange={setStrategyId} />
            <Selector label="Instrument" value={symbol} options={symbols} onChange={setSymbol} />
            <Selector label="Timeframe" value={tf} options={["5m", "15m", "30m", "1h", "1d"]} onChange={setTf} />
          </div>
          {current && (
            <ChartCard title={`${current.name} (${current.strategy_id} v${current.version})`}>
              <p>{current.description}</p>
              <p className="hint">
                Entry: {current.entry_logic} · Exit: {current.exit_logic} · Sizing: {current.sizing} ·
                Features: {(current.feature_dependencies ?? []).join(", ") || "none"} ·
                Timeframes: {(current.supported_timeframes ?? []).join(", ")}
              </p>
            </ChartCard>
          )}
          <div className="v14-chart-grid">
            <ChartCard title="Strategy parameters">
              {Object.keys(paramDefs).length ? Object.entries(paramDefs).map(([k, def]) => (
                <label key={k} className="v15-field">
                  {k}
                  <input type="number" step="any" value={params[k] ?? String(def)}
                    onChange={(e) => setParams((p) => ({ ...p, [k]: e.target.value }))} />
                </label>
              )) : <EmptyState message="No parameters (benchmark/baseline)." />}
            </ChartCard>
            <ChartCard title="Execution assumptions (stored with the experiment)">
              {Object.entries(cfg).map(([k, v]) => (
                <label key={k} className="v15-field">
                  {k}
                  <input type="number" step="any" value={v}
                    onChange={(e) => setCfg((c) => ({ ...c, [k]: e.target.value }))} />
                </label>
              ))}
              <button type="button" className="v14-button" onClick={doRun} disabled={running}>
                {running ? "Running simulation…" : "Run simulated backtest"}
              </button>
              {runError && <p className="hint v14-error">{runError}</p>}
            </ChartCard>
          </div>
          {result && (
            <>
              <div className="v14-metric-grid">
                <MetricCard label="Simulated total return" value={fmtPct(result.total_return)} sub={String(result.backtest_id).slice(0, 16)} />
                <MetricCard label="Excess vs buy-and-hold" value={fmtPct(result.excess_vs_buy_and_hold)} sub="identical costs" />
                <MetricCard label="Trades (simulated fills)" value={String(result.trade_count)} sub={`exposure ${(result.invested_bar_fraction * 100).toFixed(0)}% of bars`} />
                <MetricCard label="Max drawdown" value={fmtPct(result.metrics?.risk?.max_drawdown)} sub={`Sharpe ${result.metrics?.risk?.sharpe?.toFixed?.(3) ?? "—"}`} />
              </div>
              {(result.warnings ?? []).map((w: string, i: number) => (
                <p key={i} className="hint">⚠ {w}</p>
              ))}
              <p className="hint">Open Backtest Studio to inspect the equity curve and fills. Label: SIMULATED historical backtest — not real execution, not a profit claim.</p>
            </>
          )}
          <ChartCard title="Stored simulated backtests">
            {runs.length ? (
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Stored backtests">
                  <thead><tr><th>Backtest</th><th>Strategy</th><th>Instrument</th><th>TF</th><th>Return</th><th>Excess</th><th>Drawdown</th></tr></thead>
                  <tbody>
                    {runs.map((b) => (
                      <tr key={b.backtest_id}>
                        <td className="dim">{String(b.backtest_id).slice(0, 16)}</td>
                        <td>{b.strategy_id}</td><td>{b.symbol}</td><td>{b.timeframe}</td>
                        <td>{fmtPct(b.total_return)}</td>
                        <td>{b.excess_vs_buy_and_hold != null ? fmtPct(b.excess_vs_buy_and_hold) : "—"}</td>
                        <td>{fmtPct(b.max_drawdown)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState message="No stored backtests yet — run one above." />
            )}
          </ChartCard>
        </>
      )}
    </div>
  );
}
