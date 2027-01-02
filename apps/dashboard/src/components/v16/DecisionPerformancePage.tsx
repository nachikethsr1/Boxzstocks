import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v16";
import { fetchEvaluation16, fmtNum, fmtPct } from "../../api/v16";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader } from "../v14/ui";
import { ASSETS, DecisionChip, Sel } from "./ui16";

export default function DecisionPerformancePage() {
  const [symbol, setSymbol] = useState("ALL");
  const [data, setData] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    setPhase("loading");
    fetchEvaluation16(symbol).then((res) => {
      if (res) {
        setData(res);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  }, [symbol]);

  const ev: AnyObj | null = data?.evaluation ?? null;
  const acct: AnyObj | null = data?.accounting ?? null;
  const calib: AnyObj[] = ev?.confidence_calibration ?? [];
  const scenCalib: AnyObj[] = Object.entries(ev?.scenario_calibration ?? {}).map(([k, v]) => ({
    scenario: k,
    ...(v as AnyObj),
  }));
  const byDecision: AnyObj[] = Object.entries(ev?.subsequent_returns_by_decision ?? {}).map(([k, v]) => ({
    decision: k,
    ...(v as AnyObj),
  }));
  const byCond: AnyObj[] = Object.entries(ev?.accuracy_by_condition ?? {}).map(([k, v]) => ({
    condition: k,
    ...(v as AnyObj),
  }));

  return (
    <div>
      <SectionHeader
        title="Decision Performance"
        hint="Out-of-sample evaluation of the latest stored replay: decisions were recorded before outcomes, then scored. Directional accuracy is not profitability — judge by the simulated-position accounting (identical V1.5 costs) against the buy-and-hold benchmark."
      />
      <div className="v16-controls">
        <Sel label="Instrument (latest replay)" value={symbol} onChange={setSymbol} options={["ALL", ...ASSETS]} />
      </div>
      {phase === "loading" && <LoadingState />}
      {phase === "error" && <ErrorState message="Evaluation report unavailable — is the REST API running?" />}
      {phase === "ready" && data?.status === "unavailable" && (
        <EmptyState message={`${data.reason ?? "No replay stored yet."} Run one in the Policy Laboratory.`} />
      )}
      {phase === "ready" && data?.status === "ok" && ev && (
        <>
          <div className="v14-metric-grid">
            <MetricCard label="Directional accuracy" value={ev.directional_accuracy != null ? fmtNum(ev.directional_accuracy, 4) : "—"} sub={`BUY/SELL only · n=${ev.directional_n ?? 0}`} />
            <MetricCard label="Buy precision" value={fmtNum(ev.buy_precision, 4)} sub={`recall ${fmtNum(ev.buy_recall_vs_up_moves, 4)}`} />
            <MetricCard label="Scenario Brier (mean)" value={fmtNum(ev.scenario_brier_mean, 4)} sub="lower is better · 0.75 ≈ uniform" />
            <MetricCard label="Simulated return" value={fmtPct(acct?.total_return)} sub={`benchmark ${fmtPct(acct?.benchmark_buy_and_hold_return)}`} />
          </div>
          <ChartCard title={`Replay ${data.replay_id} — decision mix & horizon`}>
            <p>
              {(["BUY", "SELL", "HOLD", "WAIT"] as const).map((d) => (
                <span key={d} style={{ marginRight: 12 }}>
                  <DecisionChip decision={d} /> × {ev.decision_counts?.[d] ?? 0}
                </span>
              ))}
              <span className="dim"> · horizon H={ev.horizon} bars · total {ev.total_decisions}</span>
            </p>
            <p className="hint">{ev.note}</p>
          </ChartCard>
          {calib.length > 0 && (
            <ChartCard title="Confidence calibration (BUY/SELL deciles)">
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Confidence calibration">
                  <thead><tr><th>Confidence bin</th><th>n</th><th>Mean confidence</th><th>Realized accuracy</th></tr></thead>
                  <tbody>
                    {calib.map((b: AnyObj, i: number) => (
                      <tr key={i}>
                        <td>{fmtNum(b.bin?.[0], 1)}–{fmtNum(b.bin?.[1], 1)}</td>
                        <td>{b.n}</td>
                        <td>{fmtNum(b.mean_confidence, 4)}</td>
                        <td>{fmtNum(b.accuracy, 4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}
          {scenCalib.length > 0 && (
            <ChartCard title="Scenario calibration (predicted vs realized frequency)">
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Scenario calibration">
                  <thead><tr><th>Scenario</th><th>n</th><th>Mean predicted</th><th>Realized frequency</th></tr></thead>
                  <tbody>
                    {scenCalib.map((s: AnyObj) => (
                      <tr key={s.scenario}>
                        <td>{s.scenario}</td>
                        <td>{s.n}</td>
                        <td>{fmtNum(s.mean_predicted, 4)}</td>
                        <td>{fmtNum(s.realized_frequency, 4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="hint">
                Where predicted and realized diverge, scenario probabilities are not reliable — that
                gap is the measured result, reported rather than hidden.
              </p>
            </ChartCard>
          )}
          {byDecision.length > 0 && (
            <ChartCard title="Subsequent H-bar log returns by decision">
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Subsequent returns by decision">
                  <thead><tr><th>Decision</th><th>n</th><th>Mean log return</th><th>Median</th></tr></thead>
                  <tbody>
                    {byDecision.map((r: AnyObj) => (
                      <tr key={r.decision}>
                        <td><DecisionChip decision={r.decision} /></td>
                        <td>{r.n}</td>
                        <td>{fmtNum(r.mean_log_return, 6)}</td>
                        <td>{fmtNum(r.median_log_return, 6)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}
          {byCond.length > 0 && (
            <ChartCard title="Directional accuracy by market condition">
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Accuracy by condition">
                  <thead><tr><th>Condition</th><th>n (directional)</th><th>Accuracy</th></tr></thead>
                  <tbody>
                    {byCond.map((r: AnyObj) => (
                      <tr key={r.condition}>
                        <td>{r.condition}</td>
                        <td>{r.n_directional}</td>
                        <td>{fmtNum(r.accuracy, 4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="hint">Small-n conditions are unproven — treat them as such.</p>
            </ChartCard>
          )}
        </>
      )}
    </div>
  );
}
