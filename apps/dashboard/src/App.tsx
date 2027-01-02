import { useCallback, useEffect, useMemo, useState } from "react";
import { fetchState, fmtNum, fmtPct, fmtUsd, pnlClass } from "./api/state";
import type { LoadResult } from "./api/types";
import {
  fetchCandles,
  fetchHealth,
  fetchQuality,
  fetchReplayItems,
  postReplayControl,
} from "./api/marketData";
import type { Candle, QualityReport, ReplayStatus } from "./api/marketData";
import Watchlist from "./components/Watchlist";
import PriceChart from "./components/PriceChart";
import CandlestickChart from "./components/CandlestickChart";
import ReplayControls from "./components/ReplayControls";
import AiPanel from "./components/AiPanel";
import IntelligenceCenter from "./components/IntelligenceCenter";
import V13Center from "./components/v13/V13Center";
import V14Center from "./components/v14/V14Center";
import V15Center from "./components/v15/V15Center";
import V16Center from "./components/v16/V16Center";
import V18Center from "./components/v18/V18Center";
import V19Center from "./components/v19/V19Center";
import PortfolioPanel from "./components/PortfolioPanel";
import ModePanel from "./components/ModePanel";
import TradesTable from "./components/TradesTable";

const TIMEFRAMES = ["1m", "5m", "15m", "1h"] as const;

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

  // --- V1.1 market-data (candles + replay) state ---
  const [apiAvailable, setApiAvailable] = useState<boolean | null>(null);
  const [timeframe, setTimeframe] = useState<string>("1m");
  const [marketCandles, setMarketCandles] = useState<Candle[]>([]);
  const [quality, setQuality] = useState<QualityReport | null>(null);
  const [replayStatus, setReplayStatus] = useState<ReplayStatus | null>(null);
  const [replayItems, setReplayItems] = useState<Candle[]>([]);
  const [resetToken, setResetToken] = useState(0);
  const [showSMA, setShowSMA] = useState(true);
  const [showEMA, setShowEMA] = useState(true);
  const [showRSI, setShowRSI] = useState(true);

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

  // Market-data backend availability (same store the MCP server reads).
  useEffect(() => {
    let cancelled = false;
    void fetchHealth().then((ok) => {
      if (!cancelled) setApiAvailable(ok);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  // Fetch candles + quality for the current selection from the REST API.
  useEffect(() => {
    if (!apiAvailable || !selected) return;
    let cancelled = false;
    void fetchCandles(selected, timeframe)
      .then((rows) => {
        if (!cancelled) setMarketCandles(rows);
      })
      .catch(() => {
        if (!cancelled) setMarketCandles([]);
      });
    void fetchQuality(selected, timeframe).then((q) => {
      if (!cancelled) setQuality(q);
    });
    setResetToken((t) => t + 1);
    return () => {
      cancelled = true;
    };
  }, [apiAvailable, selected, timeframe]);

  // Poll replay emissions while a session is loaded (chart reveal).
  useEffect(() => {
    if (!apiAvailable || !replayStatus?.initialized) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const { status, items } = await fetchReplayItems();
        if (!cancelled) {
          setReplayStatus(status);
          setReplayItems(items);
        }
      } catch {
        /* transient poll failures are retried next tick */
      }
    };
    void poll();
    const id = window.setInterval(poll, 350);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [apiAvailable, replayStatus?.initialized]);

  const configureReplay = useCallback(async () => {
    if (!selected) return;
    const status = await postReplayControl({
      action: "configure",
      symbol: selected,
      timeframe,
    });
    setReplayStatus(status);
    setReplayItems([]);
    setResetToken((t) => t + 1);
  }, [selected, timeframe]);

  const state = result?.status === "ok" ? result.state : null;
  const symbolInfo = useMemo(
    () => state?.symbols.find((s) => s.symbol === selected) ?? null,
    [state, selected],
  );
  const prediction = useMemo(
    () => state?.predictions.find((p) => p.symbol === selected) ?? null,
    [state, selected],
  );

  const replayForSelection =
    Boolean(replayStatus?.initialized) &&
    replayStatus?.symbol === selected &&
    replayStatus?.timeframe === timeframe;
  const displayedCandles = replayForSelection ? replayItems : marketCandles;
  const predictionMarker = prediction
    ? {
        expectedReturn: prediction.expected_returns[1] ?? prediction.expected_returns[0] ?? 0,
        label: `${prediction.expected_returns[1] !== undefined ? "+" : ""}${
          ((prediction.expected_returns[1] ?? 0) * 100).toFixed(2)
        }% · 20t`,
      }
    : null;

  const toggle = (
    label: string,
    active: boolean,
    onClick: () => void,
  ) => (
    <button
      className={active ? "toggle-chip active" : "toggle-chip"}
      aria-pressed={active}
      onClick={onClick}
    >
      {label}
    </button>
  );

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">◈</span>
          <div>
            <h1>STOCKMIND AI</h1>
            <p>Autonomous paper-trading research terminal · data intelligence layer</p>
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
                    <p className="hint">
                      {apiAvailable
                        ? quality
                          ? `${timeframe} candles · source: ${Object.keys(quality.by_source).join(", ") || "—"} · coverage ${(quality.coverage * 100).toFixed(1)}% · missing bars: ${quality.missing_count} (reported, never fabricated)`
                          : `${timeframe} candles · loading quality report…`
                        : "market-data API offline — showing engine snapshot series"}
                    </p>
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
                        <dt>RSI14 (engine)</dt>
                        <dd>{fmtNum(symbolInfo.rsi14, 1)}</dd>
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

                {apiAvailable && (
                  <div className="chart-toolbar">
                    <div className="mode-tabs" role="tablist" aria-label="Candle timeframes">
                      {TIMEFRAMES.map((tf) => (
                        <button
                          key={tf}
                          role="tab"
                          aria-selected={timeframe === tf}
                          className={timeframe === tf ? "mode-tab active" : "mode-tab"}
                          onClick={() => setTimeframe(tf)}
                        >
                          {tf}
                        </button>
                      ))}
                    </div>
                    <div className="toggle-row">
                      {toggle("SMA", showSMA, () => setShowSMA((v) => !v))}
                      {toggle("EMA", showEMA, () => setShowEMA((v) => !v))}
                      {toggle("RSI", showRSI, () => setShowRSI((v) => !v))}
                    </div>
                  </div>
                )}

                {symbolInfo?.decision_reason && (
                  <p className="hint">Engine: {symbolInfo.decision_reason}</p>
                )}

                {apiAvailable ? (
                  <CandlestickChart
                    candles={displayedCandles}
                    symbol={selected}
                    timeframe={timeframe}
                    showSMA={showSMA}
                    showEMA={showEMA}
                    showRSI={showRSI}
                    prediction={predictionMarker}
                    resetToken={resetToken}
                    replayActive={replayForSelection}
                  />
                ) : (
                  <PriceChart symbol={selected} series={state.series[selected] ?? []} />
                )}
              </div>

              <ReplayControls
                symbol={selected}
                timeframe={timeframe}
                status={replayStatus}
                apiAvailable={Boolean(apiAvailable)}
                onStatusChange={setReplayStatus}
                onConfigure={configureReplay}
              />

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
              <IntelligenceCenter />
              <V13Center />
              <V14Center />
              <V15Center />
              <V16Center />
              <V18Center />
              <V19Center />
            </section>
          </main>
        </>
      )}

      <footer className="footer">
        <p>
          Fictional symbols and generated data only · paper simulation — no broker connection, no
          real-money execution · candles are observed bars (source/quality labelled); dashed amber
          markers are AI prediction estimates, not observed data · missing bars are gaps, never
          fabricated · simulated results do not predict future performance.
        </p>
        <p>
          {state ? `${state.generated_by} · ` : ""}mode {state?.mode ?? "—"} · state loaded{" "}
          {loadedAt ? loadedAt.toLocaleTimeString() : "—"} · rerun{" "}
          <code>scripts/run_pipeline.py</code> for portfolio state,{" "}
          <code>scripts/seed_market_data.py</code> for candles,{" "}
          <code>python3 -m data.rest_api</code> for the market-data backend.
        </p>
      </footer>
    </div>
  );
}
