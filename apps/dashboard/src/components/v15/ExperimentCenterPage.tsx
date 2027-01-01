import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v15";
import { fetchBacktests, fetchExperiments, fetchModelEvals, fmtNum } from "../../api/v15";
import { ChartCard, EmptyState, LoadingState, SectionHeader } from "../v14/ui";

function MetricCell({ exp }: { exp: AnyObj }) {
  const m = exp.metrics as AnyObj | null;
  if (!m) return "—";
  if (m.total_return_display) return String(m.total_return_display);
  const parts: string[] = [];
  if (m.total_return != null) parts.push(`return ${(m.total_return * 100).toFixed(2)}%`);
  if (m.excess_vs_buy_and_hold != null) parts.push(`excess ${(m.excess_vs_buy_and_hold * 100).toFixed(2)}pp`);
  if (m.max_drawdown != null) parts.push(`maxDD ${(m.max_drawdown * 100).toFixed(2)}%`);
  if (m.sharpe != null) parts.push(`Sharpe ${fmtNum(m.sharpe)}`);
  if (m.summary?.positive_fraction != null) parts.push(`positive fraction ${m.summary.positive_fraction}`);
  if (m.fold_positive_fraction != null) parts.push(`fold-positive ${m.fold_positive_fraction}`);
  return parts.join(" · ") || "see details";
}

export default function ExperimentCenterPage() {
  const [experiments, setExperiments] = useState<AnyObj[]>([]);
  const [backtests, setBacktests] = useState<AnyObj[]>([]);
  const [evals, setEvals] = useState<AnyObj[]>([]);
  const [selected, setSelected] = useState<AnyObj | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    Promise.all([fetchExperiments(), fetchBacktests(), fetchModelEvals()]).then(([e, b, m]) => {
      setExperiments((e?.experiments ?? []) as AnyObj[]);
      setBacktests((b?.backtests ?? []) as AnyObj[]);
      setEvals((m?.model_evaluations ?? []) as AnyObj[]);
      setState(e ? "ready" : "error");
    });
  }, []);

  return (
    <div>
      <SectionHeader
        title="Experiment Center"
        hint="Append-only research history: every backtest (deterministic ID), experiment run and ML comparison with dataset hash, configuration and reproducibility status. Records are never silently overwritten."
      />
      {state === "loading" && <LoadingState />}
      {state === "ready" && (
        <>
          <ChartCard title={`Experiment runs (${experiments.length})`}>
            {experiments.length ? (
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Experiments">
                  <thead><tr><th>Experiment</th><th>Kind</th><th>Strategy · Instrument</th><th>Headline</th><th>Status</th><th>Recorded</th></tr></thead>
                  <tbody>
                    {experiments.map((e) => (
                      <tr key={e.experiment_id} onClick={() => setSelected(e)} style={{ cursor: "pointer" }}>
                        <td className="dim">{e.experiment_id}</td>
                        <td>{e.kind}</td>
                        <td>{e.strategy_id ?? "—"} · {e.symbol ?? "—"}</td>
                        <td><MetricCell exp={e} /></td>
                        <td>{e.status}</td>
                        <td>{String(e.created_at ?? "").slice(0, 19).replace("T", " ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <EmptyState message="No experiments recorded yet. Run backtests/robustness/ML from the laboratory pages." />}
          </ChartCard>
          <div className="v14-chart-grid">
            <ChartCard title={`Backtest records (${backtests.length})`}>
              {backtests.length ? (
                <div className="intel-table-wrap">
                  <table className="intel-table" aria-label="Backtests">
                    <thead><tr><th>ID</th><th>Strategy</th><th>Dataset hash</th></tr></thead>
                    <tbody>
                      {backtests.map((b) => (
                        <tr key={b.backtest_id}>
                          <td className="dim">{String(b.backtest_id).slice(0, 16)}</td>
                          <td>{b.strategy_id} · {b.symbol}</td>
                          <td className="dim">{String(b.dataset_hash ?? "").slice(0, 12)}…</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <EmptyState message="No backtest records." />}
            </ChartCard>
            <ChartCard title={`ML evaluations vs baselines (${evals.length})`}>
              {evals.length ? (
                <div className="intel-table-wrap">
                  <table className="intel-table" aria-label="Model evaluations">
                    <thead><tr><th>Evaluation</th><th>Instrument</th><th>Persistence dir-acc</th><th>Ridge dir-acc</th></tr></thead>
                    <tbody>
                      {evals.map((e) => {
                        const r = (e.results as AnyObj)?.results ?? {};
                        return (
                          <tr key={e.eval_id}>
                            <td className="dim">{e.eval_id}</td>
                            <td>{e.symbol} (h={e.horizon})</td>
                            <td>{fmtNum(r.persistence_zero?.directional_accuracy)}</td>
                            <td>{fmtNum(r.ridge?.directional_accuracy)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : <EmptyState message="No ML comparisons stored yet — see the evaluation docs for the V1.2 record." />}
            </ChartCard>
          </div>
          {selected && (
            <ChartCard title={`${selected.experiment_id} — ${selected.kind}`}>
              <p className="hint">
                Status: {selected.status} · timeframe {selected.timeframe ?? "—"} · dataset hash {String(selected.dataset_hash ?? "").slice(0, 16)}… ·
                duration {(selected.duration_s ?? "—")}s · recorded {String(selected.created_at ?? "").slice(0, 19)}
              </p>
              <strong>Configuration</strong>
              <pre className="v14-json">{JSON.stringify(selected.config, null, 2)}</pre>
              {(selected.warnings ?? []).length > 0 && (
                <>
                  <strong>Warnings</strong>
                  <ul className="intel-list">{(selected.warnings as string[]).map((w, i) => <li key={i}>{w}</li>)}</ul>
                </>
              )}
              <details>
                <summary>Full metrics JSON</summary>
                <pre className="v14-json">{JSON.stringify(selected.metrics, null, 2)}</pre>
              </details>
            </ChartCard>
          )}
        </>
      )}
    </div>
  );
}
