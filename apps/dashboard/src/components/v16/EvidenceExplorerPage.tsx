import { useState } from "react";
import type { AnyObj } from "../../api/v16";
import { askAnalyst16, fetchDecision, fetchLatestDecision, fmtNum, fmtTs } from "../../api/v16";
import { ChartCard, EmptyState, ErrorState, LoadingState, SectionHeader } from "../v14/ui";
import { ASSETS, DecisionChip, Meter, Sel } from "./ui16";

const PRESETS = [
  "Why did the engine choose WAIT?",
  "Did the engine outperform a simple baseline?",
  "How reliable is its uncertainty?",
  "In which market conditions does it perform worst?",
];

export default function EvidenceExplorerPage() {
  const [symbol, setSymbol] = useState(ASSETS[0]);
  const [tf, setTf] = useState("1h");
  const [idInput, setIdInput] = useState("");
  const [detail, setDetail] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [question, setQuestion] = useState(PRESETS[0]);
  const [analyst, setAnalyst] = useState<AnyObj | null>(null);
  const [analystBusy, setAnalystBusy] = useState(false);

  const load = async (id: string) => {
    setPhase("loading");
    const d = await fetchDecision(id);
    if (d) {
      setDetail(d);
      setPhase("ready");
      setIdInput(d.decision_id ?? id);
    } else {
      setDetail(null);
      setPhase("error");
    }
  };

  const loadLatest = async () => {
    setPhase("loading");
    const r = await fetchLatestDecision(symbol, tf);
    const id = r?.decision_record?.decision_id ?? r?.preview?.snapshot_id;
    if (r?.source === "stored" && id) {
      await load(id);
    } else if (r?.preview) {
      setDetail({ decision: r.preview.decision, instrument: r.preview.symbol, ts: r.preview.ts,
                  explanation: r.preview.explanation, votes: r.preview.votes,
                  score: r.preview.score, confidence: r.preview.confidence,
                  uncertainty: r.preview.uncertainty, condition: r.preview.condition?.label,
                  state_before: r.preview.state_before, state_after: r.preview.state_after,
                  decision_id: "(live preview — not persisted)", evaluations: [], snapshot: null });
      setPhase("ready");
    } else {
      setPhase("error");
    }
  };

  const ask = async (q: string) => {
    setAnalystBusy(true);
    setAnalyst(await askAnalyst16(q));
    setAnalystBusy(false);
  };

  const why: AnyObj = detail?.explanation?.why ?? {};
  const votes: AnyObj[] = detail?.votes ?? why.supporting_votes ?? [];
  const conflicts: AnyObj[] = why.conflicting_votes ?? [];
  const snapValues: AnyObj = detail?.snapshot?.values ?? {};
  const evals: AnyObj[] = detail?.evaluations ?? [];

  return (
    <div>
      <SectionHeader
        title="Evidence Explorer"
        hint="Full stored evidence for one decision: what was observed, what changed, per-source votes, the snapshot features, invalidation conditions — plus the evidence-based analyst, which cites stored records or says the evidence is insufficient."
      />
      <div className="v16-controls">
        <Sel label="Instrument" value={symbol} onChange={setSymbol} options={ASSETS} />
        <Sel label="Timeframe" value={tf} onChange={setTf} options={["5m", "15m", "30m", "1h"]} />
        <button type="button" className="btn" onClick={() => void loadLatest()}>Load latest decision</button>
        <label className="v16-sel">
          Decision ID
          <input className="v15-field" value={idInput} onChange={(e) => setIdInput(e.target.value)} placeholder="DEC_…" />
        </label>
        <button type="button" className="btn" disabled={!idInput.trim()} onClick={() => void load(idInput.trim())}>
          Load by ID
        </button>
      </div>
      {phase === "loading" && <LoadingState />}
      {phase === "error" && <ErrorState message="Decision not found or API unavailable. Check the ID (it must be a stored DEC_ record) or start the REST API." />}
      {phase === "idle" && <EmptyState message="Load the latest decision or paste a DEC_ ID from the Decision Timeline." />}
      {phase === "ready" && detail && (
        <>
          <ChartCard title={`Decision ${detail.decision_id}`}>
            <p>
              <DecisionChip decision={detail.decision} /> · {detail.instrument} · {fmtTs(detail.ts)} ·{" "}
              {detail.state_before} → {detail.state_after} · condition{" "}
              {typeof detail.condition === "string" ? detail.condition : detail.condition?.label ?? "—"}
            </p>
            <Meter label="Score" value={detail.score ?? null} min={-1} max={1} />
            <Meter label="Confidence" value={detail.confidence ?? null} />
            <Meter label="Uncertainty" value={detail.uncertainty ?? null} />
            {detail.explanation?.text && <p style={{ marginTop: 8 }}>{detail.explanation.text}</p>}
            {detail.explanation?.disclaimer && <p className="hint">{detail.explanation.disclaimer}</p>}
          </ChartCard>
          {votes.length > 0 && (
            <ChartCard title="Evidence votes by source">
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Decision votes">
                  <thead><tr><th>Source</th><th>Vote</th><th>Weight</th><th>Contribution</th><th>Rationale</th></tr></thead>
                  <tbody>
                    {votes.map((v: AnyObj, i: number) => (
                      <tr key={i}>
                        <td>{v.source ?? v.name ?? "—"}</td>
                        <td>{fmtNum(v.vote, 3)}</td>
                        <td>{fmtNum(v.weight, 3)}</td>
                        <td>{fmtNum(v.contribution ?? (typeof v.vote === "number" && typeof v.weight === "number" ? v.vote * v.weight : null), 4)}</td>
                        <td className="dim">{v.rationale ?? ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {conflicts.length > 0 && (
                <p className="hint">
                  Conflicting votes: {conflicts.map((v: AnyObj) => v.source ?? v.name).join(", ")} — their
                  weight is reflected in the uncertainty estimate.
                </p>
              )}
            </ChartCard>
          )}
          {Object.keys(snapValues).length > 0 && (
            <ChartCard title="Feature snapshot values (causal, at decision bar)">
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Snapshot values">
                  <tbody>
                    {Object.entries(snapValues).map(([k, v]) => (
                      <tr key={k}>
                        <td>{k}</td>
                        <td>{typeof v === "number" ? fmtNum(v, 6) : String(v)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}
          {evals.length > 0 && (
            <ChartCard title="Outcome evaluations">
              <ul className="intel-list">
                {evals.map((e: AnyObj, i: number) => (
                  <li key={i}>
                    H={e.horizon}: bucket <strong>{e.realized_bucket ?? "—"}</strong>, forward log return{" "}
                    {fmtNum(e.realized_log_return, 4)}
                    {e.directional_correct != null ? `, directional ${e.directional_correct ? "correct" : "wrong"}` : ""}
                  </li>
                ))}
              </ul>
            </ChartCard>
          )}
        </>
      )}
      <ChartCard title="Decision analyst (evidence-based)">
        <div className="v16-controls">
          <label className="v16-sel" style={{ flex: 1, minWidth: 260 }}>
            Question
            <input className="v15-field" value={question} onChange={(e) => setQuestion(e.target.value)} />
          </label>
          <button type="button" className="btn" disabled={analystBusy} onClick={() => void ask(question)}>
            {analystBusy ? "Thinking…" : "Ask"}
          </button>
        </div>
        <div className="v15-chip-row">
          {PRESETS.map((p) => (
            <button key={p} type="button" className="btn" onClick={() => { setQuestion(p); void ask(p); }}>
              {p}
            </button>
          ))}
        </div>
        {analystBusy && <LoadingState />}
        {analyst && !analystBusy && (
          <div>
            <p><strong>Status:</strong> {analyst.status ?? "—"}</p>
            <p>{analyst.answer}</p>
            {(analyst.citations ?? []).length > 0 && (
              <p className="hint">
                Citations: {(analyst.citations ?? []).map((c: AnyObj) => `${c.kind}:${c.id}`).join(" · ")}
              </p>
            )}
          </div>
        )}
      </ChartCard>
    </div>
  );
}
