import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v16";
import { fetchPolicies16, fmtNum, fmtPct, runReplay16, runRobustness16 } from "../../api/v16";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader } from "../v14/ui";
import { ASSETS, DecisionChip, Sel, TIMEFRAMES } from "./ui16";

export default function PolicyLaboratoryPage() {
  const [symbol, setSymbol] = useState(ASSETS[0]);
  const [tf, setTf] = useState("1h");
  const [horizon, setHorizon] = useState("12");
  const [buyT, setBuyT] = useState(0.45);
  const [sellT, setSellT] = useState(0.45);
  const [policy, setPolicy] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");
  const [busy, setBusy] = useState<"" | "replay" | "robust">("");
  const [replayRes, setReplayRes] = useState<AnyObj | null>(null);
  const [robRes, setRobRes] = useState<AnyObj | null>(null);
  const [runMsg, setRunMsg] = useState("");

  useEffect(() => {
    fetchPolicies16().then((res) => {
      if (res) {
        setPolicy(res);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  }, []);

  const policyBody = () => ({
    buy_threshold: buyT,
    sell_threshold: sellT,
    horizon: Number(horizon),
  });

  const runReplay = async () => {
    setBusy("replay");
    setRunMsg("");
    const r = await runReplay16({ symbol, timeframe: tf, horizon: Number(horizon), policy: policyBody() });
    setBusy("");
    if (r) {
      setReplayRes(r);
      setRobRes(null);
    } else {
      setRunMsg("Replay failed — check the REST API and System Health.");
    }
  };

  const runRobust = async () => {
    setBusy("robust");
    setRunMsg("");
    const r = await runRobustness16({ symbol, timeframe: tf, horizon: Number(horizon), policy: policyBody() });
    setBusy("");
    if (r) {
      setRobRes(r);
    } else {
      setRunMsg("Robustness run failed — check the REST API and System Health.");
    }
  };

  const ev = replayRes?.evaluation;
  const acct = replayRes?.accounting;
  const defaultPolicy: AnyObj | null = policy?.default_policy ?? null;

  const numField = (label: string, value: number, set: (v: number) => void) => (
    <label className="v16-sel">
      {label}
      <input
        className="v15-field"
        type="number"
        step={0.05}
        min={0.05}
        max={0.95}
        value={value}
        onChange={(e) => {
          const v = parseFloat(e.target.value);
          if (Number.isFinite(v)) set(v);
        }}
      />
    </label>
  );

  return (
    <div>
      <SectionHeader
        title="Policy Laboratory"
        hint="Versioned decision policy + chronological replay. Replay is deterministic and idempotent: identical inputs reproduce identical decision IDs. Decisions are recorded before outcomes are known; costs use the V1.5 accounting core."
      />
      {phase === "loading" && <LoadingState />}
      {phase === "error" && <ErrorState message="Policy registry unavailable — is the REST API running?" />}
      {phase === "ready" && (
        <>
          {defaultPolicy && (
            <ChartCard title={`Default policy (${policy?.default_policy_version ?? "—"})`}>
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Default policy">
                  <tbody>
                    {Object.entries(defaultPolicy).map(([k, v]) => (
                      <tr key={k}>
                        <td>{k}</td>
                        <td>{typeof v === "object" ? JSON.stringify(v) : String(v)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}
          <div className="v16-controls">
            <Sel label="Instrument" value={symbol} onChange={setSymbol} options={ASSETS} />
            <Sel label="Timeframe" value={tf} onChange={setTf} options={TIMEFRAMES} />
            <Sel label="Horizon (bars)" value={horizon} onChange={setHorizon} options={["6", "12", "24", "48"]} />
            {numField("Buy threshold", buyT, setBuyT)}
            {numField("Sell threshold", sellT, setSellT)}
            <button type="button" className="btn" disabled={busy !== ""} onClick={() => void runReplay()}>
              {busy === "replay" ? "Replaying…" : "Run replay"}
            </button>
            <button type="button" className="btn" disabled={busy !== ""} onClick={() => void runRobust()}>
              {busy === "robust" ? "Running…" : "Run robustness"}
            </button>
          </div>
          {tf === "5m" && (
            <div className="v16-warn">
              A 5m replay covers 19,656 bars and takes roughly 1–2 minutes. 1h is the default for a reason.
            </div>
          )}
          {runMsg && <p className="hint">{runMsg}</p>}
          {busy !== "" && <LoadingState />}
          {replayRes && ev && (
            <>
              <div className="v14-metric-grid">
                <MetricCard label="Decisions created" value={String(replayRes.counts?.decisions_created ?? "—")} sub={`of ${ev.total_decisions ?? "—"} total (idempotent)`} />
                <MetricCard label="Directional accuracy" value={ev.directional_accuracy != null ? fmtNum(ev.directional_accuracy, 4) : "—"} sub={`BUY/SELL only, n=${ev.directional_n ?? 0}`} />
                <MetricCard label="Simulated-position return" value={fmtPct(acct?.total_return)} sub="V1.5 cost accounting" />
                <MetricCard label="Buy-and-hold benchmark" value={fmtPct(acct?.benchmark_buy_and_hold_return)} sub="identical costs" />
              </div>
              <ChartCard title={`Replay ${replayRes.replay_id} — decision mix`}>
                <p>
                  {(["BUY", "SELL", "HOLD", "WAIT"] as const).map((d) => (
                    <span key={d} style={{ marginRight: 12 }}>
                      <DecisionChip decision={d} /> × {ev.decision_counts?.[d] ?? 0}
                    </span>
                  ))}
                </p>
                <p className="hint">
                  Final state {replayRes.final_state} · max drawdown {fmtPct(acct?.max_drawdown)} · Sharpe{" "}
                  {fmtNum(acct?.sharpe, 3)} · dataset {String(replayRes.dataset_hash ?? "—").slice(0, 16)}… —
                  directional accuracy is not profitability; see Decision Performance.
                </p>
              </ChartCard>
            </>
          )}
          {robRes && (
            <ChartCard title="Robustness variants (identical replay, one change each)">
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Robustness variants">
                  <thead>
                    <tr><th>Variant</th><th>Mix B/S/H/W</th><th>Dir. accuracy</th><th>n</th><th>Policy return</th><th>Skipped (not fresh)</th></tr>
                  </thead>
                  <tbody>
                    {(Object.entries(robRes.variants ?? {}) as [string, AnyObj][]).map(([name, v]) => (
                      <tr key={name}>
                        <td>{name}</td>
                        <td>{v.decision_counts?.BUY ?? 0}/{v.decision_counts?.SELL ?? 0}/{v.decision_counts?.HOLD ?? 0}/{v.decision_counts?.WAIT ?? 0}</td>
                        <td>{v.directional_accuracy != null ? fmtNum(v.directional_accuracy, 4) : "—"}</td>
                        <td>{v.directional_n}</td>
                        <td>{fmtPct(v.policy_return)}</td>
                        <td>{v.skipped_not_fresh ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="hint">{robRes.note}</p>
            </ChartCard>
          )}
          {!replayRes && !robRes && busy === "" && (
            <EmptyState message="Run a replay to generate a chronological, append-only decision record for this instrument." />
          )}
        </>
      )}
    </div>
  );
}
