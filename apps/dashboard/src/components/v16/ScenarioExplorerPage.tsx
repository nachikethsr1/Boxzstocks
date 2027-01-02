import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v16";
import { fetchScenarios16, fmtNum, fmtPct } from "../../api/v16";
import { ChartCard, ErrorState, LoadingState, MetricCard, SectionHeader } from "../v14/ui";
import { ASSETS, Sel, TIMEFRAMES } from "./ui16";

const HORIZONS = ["12", "24", "48"];

export default function ScenarioExplorerPage() {
  const [symbol, setSymbol] = useState(ASSETS[0]);
  const [tf, setTf] = useState("5m");
  const [horizon, setHorizon] = useState("12");
  const [data, setData] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    setPhase("loading");
    fetchScenarios16(symbol, tf, Number(horizon)).then((res) => {
      if (res) {
        setData(res);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  }, [symbol, tf, horizon]);

  const scen: AnyObj | null = data?.scenarios ?? null;
  const ok = scen?.status === "ok";
  const sum = ok ? (scen.scenarios ?? []).reduce((a: number, s: AnyObj) => a + (s.probability ?? 0), 0) : 0;

  return (
    <div>
      <SectionHeader
        title="Scenario Explorer"
        hint="Mutually exclusive forward scenarios over the horizon, as empirical conditioned frequencies (same trailing-volatility tercile, outcomes already realized). Probabilities sum to 1 by construction — their out-of-sample calibration is measured in Decision Performance, not assumed."
      />
      <div className="v16-controls">
        <Sel label="Instrument" value={symbol} onChange={setSymbol} options={ASSETS} />
        <Sel label="Timeframe" value={tf} onChange={setTf} options={TIMEFRAMES} />
        <Sel label="Horizon (bars)" value={horizon} onChange={setHorizon} options={HORIZONS} />
      </div>
      {phase === "loading" && <LoadingState />}
      {phase === "error" && <ErrorState message="Scenario analysis unavailable — is the REST API running (python3 -m data.rest_api)?" />}
      {phase === "ready" && data && (
        <>
          {ok ? (
            <>
              <div className="v14-metric-grid">
                <MetricCard label="σ over horizon" value={fmtNum(scen.sigma_h, 4)} sub="trailing vol × √H" />
                <MetricCard label="Vol tercile" value={String(scen.vol_tercile ?? "—")} sub="0 low · 1 mid · 2 high" />
                <MetricCard label="Conditioned windows" value={String(scen.conditioned_windows ?? "—")} sub="realized outcomes only" />
                <MetricCard label="Market condition" value={String(data.condition?.label ?? "—")} sub={String(data.condition?.tier ?? "")} />
              </div>
              <ChartCard title={`Scenario probabilities (H=${scen.horizon} bars) — sum ${fmtNum(sum, 4)}`}>
                {(scen.scenarios ?? []).map((s: AnyObj) => (
                  <div className="v16-prob-row" key={s.scenario}>
                    <span>{s.scenario}</span>
                    <span className="v16-prob-track">
                      <span className="v16-prob-fill" style={{ display: "block", width: `${(s.probability ?? 0) * 100}%` }} />
                    </span>
                    <span>{fmtPct(s.probability)}</span>
                    <span className="dim">
                      n={s.count} · E={fmtNum(s.expected_log_return, 4)} · σ={fmtNum(s.std_log_return, 4)}
                    </span>
                  </div>
                ))}
                <p className="hint">{scen.method}</p>
              </ChartCard>
            </>
          ) : (
            <div className="v16-warn">
              <strong>Insufficient evidence.</strong> {scen?.reason ?? "Scenario probabilities are not fabricated below the minimum sample."}
              {scen?.conditioned_windows != null ? ` Conditioned windows so far: ${scen.conditioned_windows} (minimum 200).` : ""}
            </div>
          )}
        </>
      )}
    </div>
  );
}
