import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v16";
import { fetchDecision, fetchDecisionHistory, fmtNum, fmtTs } from "../../api/v16";
import { ChartCard, EmptyState, ErrorState, LoadingState, SectionHeader } from "../v14/ui";
import { ASSETS, DecisionChip, Sel } from "./ui16";

const DECISIONS = ["ALL", "BUY", "SELL", "HOLD", "WAIT"];

export default function DecisionTimelinePage() {
  const [symbol, setSymbol] = useState("ALL");
  const [decision, setDecision] = useState("ALL");
  const [rows, setRows] = useState<AnyObj[]>([]);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");
  const [detail, setDetail] = useState<AnyObj | null>(null);
  const [detailBusy, setDetailBusy] = useState(false);

  useEffect(() => {
    setPhase("loading");
    fetchDecisionHistory(symbol, decision, 120).then((res) => {
      if (res) {
        setRows(res.decisions ?? []);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  }, [symbol, decision]);

  const openDetail = async (id: string) => {
    setDetailBusy(true);
    const d = await fetchDecision(id);
    setDetail(d);
    setDetailBusy(false);
  };

  const expText: string | undefined = detail?.explanation?.text;
  const evals: AnyObj[] = detail?.evaluations ?? [];

  return (
    <div>
      <SectionHeader
        title="Decision Timeline"
        hint="Append-only research decision history. Records are never overwritten; outcomes are attached afterwards as separate evaluation rows. Click a row for its stored explanation."
      />
      <div className="v16-controls">
        <Sel label="Instrument" value={symbol} onChange={setSymbol} options={["ALL", ...ASSETS]} />
        <Sel label="Decision" value={decision} onChange={setDecision} options={DECISIONS} />
      </div>
      {phase === "loading" && <LoadingState />}
      {phase === "error" && <ErrorState message="Decision history unavailable — is the REST API running?" />}
      {phase === "ready" && (
        <>
          {rows.length ? (
            <ChartCard title={`Decisions (${rows.length})`}>
              <div className="intel-table-wrap">
                <table className="intel-table v16-clickable-rows" aria-label="Decision history">
                  <thead>
                    <tr>
                      <th>Time (UTC)</th><th>Instrument</th><th>Decision</th><th>Score</th>
                      <th>Confidence</th><th>Uncertainty</th><th>Condition</th><th>State</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r: AnyObj) => (
                      <tr key={r.decision_id} onClick={() => void openDetail(r.decision_id)}>
                        <td>{fmtTs(r.ts)}</td>
                        <td>{r.instrument}</td>
                        <td><DecisionChip decision={r.decision} /></td>
                        <td>{fmtNum(r.score, 3)}</td>
                        <td>{fmtNum(r.confidence, 3)}</td>
                        <td>{fmtNum(r.uncertainty, 3)}</td>
                        <td>{typeof r.condition === "string" ? r.condition : r.condition?.label ?? "—"}</td>
                        <td className="dim">{r.state_before} → {r.state_after}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          ) : (
            <EmptyState message="No decisions match. Run a replay in the Policy Laboratory or evaluate live in the Decision Monitor." />
          )}
          {detailBusy && <LoadingState />}
          {detail && !detailBusy && (
            <ChartCard title={`Decision ${detail.decision_id}`}>
              <p>
                <DecisionChip decision={detail.decision} /> · {detail.instrument} · {fmtTs(detail.ts)} ·{" "}
                {detail.state_before} → {detail.state_after} · evaluation: {detail.evaluation_status ?? "—"}
              </p>
              {expText && <p>{expText}</p>}
              {evals.length ? (
                <ul className="intel-list">
                  {evals.map((e: AnyObj, i: number) => (
                    <li key={i}>
                      H={e.horizon}: realized bucket <strong>{e.realized_bucket ?? "—"}</strong>, forward
                      log return {fmtNum(e.realized_log_return, 4)}
                      {e.directional_correct != null ? `, directional ${e.directional_correct ? "correct" : "wrong"}` : ""}
                      {e.scenario_brier != null ? `, scenario Brier ${fmtNum(e.scenario_brier, 4)}` : ""}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="hint">No outcome evaluation attached yet (horizon not reached or pending).</p>
              )}
            </ChartCard>
          )}
        </>
      )}
    </div>
  );
}
