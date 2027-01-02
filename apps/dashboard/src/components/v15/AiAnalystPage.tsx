import { useState } from "react";
import type { AnyObj } from "../../api/v15";
import { askAnalyst } from "../../api/v15";
import { ChartCard, EmptyState, SectionHeader } from "../v14/ui";

const PRESETS = [
  "Which strategy had the lowest historical drawdown?",
  "Did the strategies outperform the buy-and-hold benchmark after costs?",
  "Was performance consistent across walk-forward folds?",
  "Which parameters were unstable?",
  "How did higher hypothetical transaction costs affect the results?",
  "Did the model outperform simple baselines?",
  "What are the weaknesses of this experiment?",
  "What happened during the stored period for SYNTH_NVDA?",
];

export default function AiAnalystPage() {
  const [question, setQuestion] = useState(PRESETS[0]);
  const [answer, setAnswer] = useState<AnyObj | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const ask = async (q: string) => {
    setBusy(true);
    setError("");
    setQuestion(q);
    const res = await askAnalyst(q);
    setBusy(false);
    if (res) setAnswer(res);
    else { setAnswer(null); setError("Analyst unavailable (API unreachable)."); }
  };

  return (
    <div>
      <SectionHeader
        title="AI Research Analyst"
        hint="Evidence-based explanations composed ONLY from stored research records, with citations to backtest/experiment IDs. When evidence is missing or weak it says so — it never invents prices, metrics, or recommendations."
      />
      <div className="v15-chip-row">
        {PRESETS.map((p) => (
          <button key={p} type="button" className={`v14-chip${question === p ? " selected" : ""}`}
            onClick={() => { setQuestion(p); ask(p); }}>
            {p}
          </button>
        ))}
      </div>
      <div className="v14-controls">
        <label className="v15-question">
          Your question
          <input type="text" value={question} onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") ask(question); }} />
        </label>
        <button type="button" className="v14-button" onClick={() => ask(question)} disabled={busy}>
          {busy ? "Checking evidence…" : "Ask analyst"}
        </button>
      </div>
      {error && <p className="hint v14-error">⚠ {error}</p>}
      {!answer && !busy && <EmptyState message="Ask a question — the analyst answers from stored backtests, robustness runs, model evaluations and instrument statistics." />}
      {answer && (
        <ChartCard title={`Answer (${answer.status}) · report ${answer.report_id ?? "—"}`}>
          <p>{answer.answer}</p>
          {(answer.evidence ?? []).length > 0 && (
            <>
              <strong>Evidence</strong>
              <ul className="intel-list">{(answer.evidence as string[]).map((e, i) => <li key={i}>{e}</li>)}</ul>
            </>
          )}
          {(answer.citations ?? []).length > 0 && (
            <>
              <strong>Citations</strong>
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Analyst citations">
                  <thead><tr><th>Kind</th><th>ID</th><th>Detail</th></tr></thead>
                  <tbody>
                    {(answer.citations as AnyObj[]).map((c, i) => (
                      <tr key={i}><td>{c.kind}</td><td className="dim">{c.id}</td><td>{c.detail}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          <strong>Limitations</strong>
          <ul className="intel-list">{(answer.limitations as string[]).map((l, i) => <li key={i}>{l}</li>)}</ul>
          <p className="hint">{answer.data_origin_note}</p>
        </ChartCard>
      )}
    </div>
  );
}
