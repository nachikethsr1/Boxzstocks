import { useCallback, useEffect, useState } from "react";
import type { AnyObj } from "../../api/v16";
import { evaluateLive16, fetchLatestDecision, fetchV16State, fmtNum } from "../../api/v16";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader } from "../v14/ui";
import { ASSETS, DecisionChip, Meter, Sel, TIMEFRAMES } from "./ui16";

export default function DecisionMonitorPage() {
  const [symbol, setSymbol] = useState(ASSETS[0]);
  const [tf, setTf] = useState("5m");
  const [stateData, setStateData] = useState<AnyObj | null>(null);
  const [latest, setLatest] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  const load = useCallback(async () => {
    const [s, l] = await Promise.all([fetchV16State(symbol, tf), fetchLatestDecision(symbol, tf)]);
    if (s) {
      setStateData(s);
      setLatest(l);
      setPhase("ready");
    } else {
      setPhase("error");
    }
  }, [symbol, tf]);

  useEffect(() => {
    void load();
  }, [load]);

  const evaluateLive = async () => {
    setBusy(true);
    setMsg("");
    const r = await evaluateLive16({ symbol, timeframe: tf });
    setBusy(false);
    if (r) {
      setMsg(`Persisted hypothetical decision ${r.decision} (${r.decision_id}) — simulated, not an order.`);
      await load();
    } else {
      setMsg("Live evaluation failed — see System Health for diagnostics.");
    }
  };

  const rec: AnyObj | null = latest?.decision_record ?? latest?.preview ?? null;
  const stored = latest?.source === "stored";
  const explanationText: string | undefined = rec?.explanation?.text;

  return (
    <div>
      <SectionHeader
        title="Decision Monitor"
        hint="Current simulated research state and the latest BUY/SELL/HOLD/WAIT label from the latest stored bars. Labels are hypothetical — evaluating live persists a research record, never a transaction."
      />
      <div className="v16-controls">
        <Sel label="Instrument" value={symbol} onChange={setSymbol} options={ASSETS} />
        <Sel label="Timeframe" value={tf} onChange={setTf} options={TIMEFRAMES} />
        <button type="button" className="btn" disabled={busy} onClick={() => void evaluateLive()}>
          {busy ? "Evaluating…" : "Evaluate live & persist"}
        </button>
      </div>
      {msg && <p className="hint">{msg}</p>}
      {phase === "loading" && <LoadingState />}
      {phase === "error" && (
        <ErrorState message="Decision monitor unavailable. Start the REST API (python3 -m data.rest_api) — it serves /api/v16/* from the canonical store." />
      )}
      {phase === "ready" && stateData && (
        <>
          <div className="v14-metric-grid">
            <MetricCard label="Simulated state" value={String(stateData.state ?? "—")} sub={stateData.state_meaning ?? ""} />
            <MetricCard label="Latest decision" value={String(rec?.decision ?? "—")} sub={stored ? "stored record" : "live preview (not persisted)"} />
            <MetricCard label="Score" value={fmtNum(rec?.score, 3)} sub="weighted evidence in [−1, 1]" />
            <MetricCard label="Confidence" value={fmtNum(rec?.confidence, 3)} sub="|score| reduced by conflict" />
          </div>
          <ChartCard title="Evidence balance">
            <Meter label="Score" value={rec?.score ?? null} min={-1} max={1} />
            <Meter label="Confidence" value={rec?.confidence ?? null} />
            <Meter label="Uncertainty" value={rec?.uncertainty ?? null} />
            <Meter label="Conflict share" value={rec?.conflict_share ?? null} />
            <p className="hint">
              Decision: <DecisionChip decision={rec?.decision} /> · condition{" "}
              <strong>{rec?.condition ?? stateData.latest_stored_observation_classification ?? "—"}</strong>
              {typeof rec?.condition === "object" && rec?.condition?.label ? ` (${rec.condition.label})` : ""} ·
              observation freshness <strong>{stateData.freshness?.status ?? "—"}</strong> (latest bar:{" "}
              {stateData.freshness?.classification_of_latest_bar ?? "—"})
            </p>
            {!stored && rec && (
              <div className="v16-warn">
                Live preview computed from the latest stored bars — <strong>not persisted</strong>. Use
                “Evaluate live &amp; persist” to append a research decision record.
              </div>
            )}
          </ChartCard>
          {explanationText ? (
            <ChartCard title="Latest explanation">
              <p>{explanationText}</p>
            </ChartCard>
          ) : (
            <EmptyState message="No decision yet for this instrument — evaluate live or run a replay in the Policy Laboratory." />
          )}
        </>
      )}
    </div>
  );
}
