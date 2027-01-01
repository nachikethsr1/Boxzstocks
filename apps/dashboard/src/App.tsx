import { useCallback, useEffect, useMemo, useState } from "react";
import { fetchState, fmtNum, fmtPct, fmtUsd, pnlClass } from "./api/state";
import type { LoadResult } from "./api/types";
import Watchlist from "./components/Watchlist";
import PriceChart from "./components/PriceChart";
import AiPanel from "./components/AiPanel";
import PortfolioPanel from "./components/PortfolioPanel";
import ModePanel from "./components/ModePanel";
import TradesTable from "./components/TradesTable";

function StatStrip({ label, value, className = "" }: { label: string; value: string; className?: string }) {
  return (
    <div className="stat">
      <span className="stat-label">{label}</span>
      <span className={`stat-value ${className}`}>{value}</span>
    </div>
  );
}

export default function App() {
  const [result, setResult] = useState<LoadResult | null>(null);
  const [loadedAt, setLoadedAt] = useState<Date | null>(null);
  const [selected, setSelected] = useState<string>("");

  const load = useCallback(async () => {
    const next = await fetchState();
    setResult(next);
    setLoadedAt(new Date());
    if (next.status === "ok") {
      setSelected((prev) =>
        prev && next.state.symbols.some((s) => s.symbol === prev)
          ? prev
          : next.state.symbols[0]?.symbol ?? "",
      );
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const state = result?.status === "ok" ? result.state : null;
  const symbolInfo = useMemo(
    () => state?.symbols.find((s) => s.symbol === selected) ?? null,
    [state, selected],
  );

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">◈</span>
          <div>
            <h1>STOCKMIND AI</h1>
            <p>Autonomous paper-trading research terminal</p>
          </div>
        </div>
        <div className="topbar-right">
          {state && (
            <>
              <span className="mode-badge big">{state.mode} MODE</span>
              <span className={`status-dot ${state.risk.halted ? "down" : "up"}`} />
              <span className="status-text">
                {state.risk.halted ? "RISK HALT" : "SIM RUNNING"} · {fmtNum(state.ticks_processed, 0)} ticks
              </span>
            </>
          )}
          <button className="btn" onClick={() => void load()}>
            Refresh state
          </button>
        </div>
      </header>

      {!result && <p className="banner">Loading simulation state…</p>}
      {result && result.status !== "ok" && (
        <div className="banner error">
          <strong>No simulation state.</strong> {result.message}
          <br />
          <code>python3 scripts/run_pipeline.py</code> runs feed → validation → AI inference →
          C++ simulation and writes <code>public/state.json</code>.
        </div>
      )}

      {state && (
        <>
          {state.risk.halted && (
            <div className="banner error">
              <strong>Risk halt active.</strong> {state.risk.halt_reason} New buys are blocked;
              the engine liquidates longs while halted.
            </div>
          )}

          <div className="stat-strip">
            <StatStrip label="Equity (virtual)" value={fmtUsd(state.equity)} />
            <StatStrip label="Virtual cash" value={fmtUsd(state.cash)} />
            <StatStrip
              label="Session P&L"
              value={`${fmtUsd(state.equity - state.initial_cash)} (${fmtPct(
                ((state.equity - state.initial_cash) / state.initial_cash) * 100,
              )})`}
              className={pnlClass(state.equity - state.initial_cash)}
            />
            <StatStrip label="Realized P&L" value={fmtUsd(state.realized_pnl)} className={pnlClass(state.realized_pnl)} />
            <StatStrip label="Open positions" value={String(state.positions.length)} />
            <StatStrip label="Fills" value={String(state.trades.length)} />
          </div>

          <main className="layout">
            <aside className="layout-side">
              <Watchlist symbols={state.symbols} selected={selected} onSelect={setSelected} />
              <ModePanel activeMode={state.mode} />
            </aside>

            <section className="layout-main">
              <div className="card chart-card">
                <header className="chart-head">
                  <div>
                    <h2>{selected || "—"}</h2>
                    <p className="hint">fictional symbol · generated feed</p>
                  </div>
                  {symbolInfo && (
                    <dl className="chart-stats">
                      <div>
                        <dt>Last</dt>
                        <dd>{fmtNum(symbolInfo.last, 2)}</dd>
                      </div>
                      <div>
                        <dt>Bid / Ask</dt>
                        <dd>
                          {fmtNum(symbolInfo.bid, 2)} / {fmtNum(symbolInfo.ask, 2)}
                        </dd>
                      </div>
                      <div>
                        <dt>Change</dt>
                        <dd className={pnlClass(symbolInfo.change_pct)}>{fmtPct(symbolInfo.change_pct)}</dd>
                      </div>
                      <div>
                        <dt>SMA 10/30</dt>
                        <dd>
                          {fmtNum(symbolInfo.sma_fast, 2)} / {fmtNum(symbolInfo.sma_slow, 2)}
                        </dd>
                      </div>
                      <div>
                        <dt>RSI14</dt>
                        <dd>{fmtNum(symbolInfo.rsi14, 1)}</dd>
                      </div>
                      <div>
                        <dt>Vol/tick</dt>
                        <dd>{fmtNum(symbolInfo.volatility, 4)}</dd>
                      </div>
                      <div>
                        <dt>Decision</dt>
                        <dd>
                          <span className={`chip chip-${symbolInfo.decision.toLowerCase()}`}>
                            {symbolInfo.decision}
                          </span>
                        </dd>
                      </div>
                    </dl>
                  )}
                </header>
                {symbolInfo?.decision_reason && (
                  <p className="hint">Engine: {symbolInfo.decision_reason}</p>
                )}
                <PriceChart symbol={selected} series={state.series[selected] ?? []} />
              </div>

              <div className="two-col">
                <AiPanel
                  predictions={state.predictions}
                  selected={selected}
                  modelName={state.model?.name}
                  modelParameters={state.model?.parameters}
                  provider={state.prediction_provider}
                />
                <PortfolioPanel state={state} />
              </div>

              <TradesTable trades={state.trades} />
            </section>
          </main>
        </>
      )}

      <footer className="footer">
        <p>
          Fictional symbols and generated data only · paper simulation — no broker connection, no
          real-money execution · model outputs are probabilistic estimates, not certainties ·
          simulated results do not predict future performance.
        </p>
        <p>
          {state ? `${state.generated_by} · ` : ""}mode {state?.mode ?? "—"} · state loaded{" "}
          {loadedAt ? loadedAt.toLocaleTimeString() : "—"} · rerun{" "}
          <code>scripts/run_pipeline.py</code> to regenerate.
        </p>
      </footer>
    </div>
  );
}
