import { useEffect, useState } from "react";
import type { CrossExperiment } from "../../api/v14";
import { fetchExperiments } from "../../api/v14";
import { ChartCard, EmptyState, ErrorState, LoadingState, SectionHeader } from "./ui";

function headline(exp: CrossExperiment): string {
  const m = (exp.metrics ?? {}) as Record<string, unknown>;
  const parts: string[] = [];
  for (const k of ["mean_max_abs_change", "mean_overlap", "co_membership_agreement", "macro_f1", "divergence_events", "total_cross_asset_events"]) {
    if (m[k] != null) parts.push(`${k}=${typeof m[k] === "number" ? Number(m[k]).toFixed(3) : String(m[k])}`);
  }
  const results = m.results as Record<string, { mae: number; directional_accuracy: number }> | undefined;
  if (results) {
    for (const [name, r] of Object.entries(results)) {
      parts.push(`${name}: MAE ${r.mae.toFixed(5)}, dir-acc ${r.directional_accuracy.toFixed(3)}`);
    }
  }
  return parts.join(" · ") || "see details";
}

export default function ResearchLabPage() {
  const [experiments, setExperiments] = useState<CrossExperiment[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [selected, setSelected] = useState<CrossExperiment | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchExperiments(50).then((res) => {
      if (cancelled) return;
      if (res) { setExperiments(res.experiments); setState("ready"); }
      else setState("error");
    });
    return () => { cancelled = true; };
  }, []);

  return (
    <div>
      <SectionHeader
        title="Research Lab — Experiment Registry"
        hint="Append-only reproducible experiments with dataset hashes, periods and limitations. Failed or null results are recorded, never hidden."
      />
      {state === "loading" && <LoadingState message="Loading experiment registry…" />}
      {state === "error" && <ErrorState message="Experiment registry unavailable. Run python3 scripts/run_cross_asset_experiments.py." />}
      {state === "ready" && !experiments.length && (
        <EmptyState message="No experiments recorded yet. Run scripts/run_cross_asset_experiments.py to populate the registry." />
      )}
      {state === "ready" && experiments.length > 0 && (
        <>
          <ChartCard title="Recorded experiments">
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Cross-asset experiment registry">
                <thead>
                  <tr><th>Experiment</th><th>Kind</th><th>Headline metrics</th><th>Duration</th><th>Recorded</th><th>Dataset hash</th></tr>
                </thead>
                <tbody>
                  {experiments.map((e) => (
                    <tr
                      key={e.experiment_id}
                      className={selected?.experiment_id === e.experiment_id ? "row-transformer" : undefined}
                      onClick={() => setSelected(e)}
                      style={{ cursor: "pointer" }}
                    >
                      <td>{e.experiment_id}</td>
                      <td>{e.kind}</td>
                      <td>{headline(e)}</td>
                      <td>{e._duration_s != null ? `${e._duration_s.toFixed(2)}s` : "—"}</td>
                      <td>{e._recorded_at?.slice(0, 19).replace("T", " ") ?? "—"}</td>
                      <td>{e.dataset_hash?.slice(0, 12)}…</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="hint">Click a row for configuration, periods and limitations.</p>
          </ChartCard>
          {selected && (
            <ChartCard title={`${selected.experiment_id} — ${selected.kind}`}>
              <p className="hint">
                Timeframe {selected.timeframe ?? "—"} · universe: {(selected.asset_universe ?? []).join(", ")} ·
                seed: {String((selected as unknown as Record<string, unknown>).seed ?? "n/a (deterministic)")}
              </p>
              <p><strong>Feature configuration:</strong> {selected.feature_configuration}</p>
              <p>
                <strong>Periods:</strong>{" "}
                {Object.entries(selected.periods ?? {}).map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(" · ")}
              </p>
              <p><strong>Headline:</strong> {headline(selected)}</p>
              <strong>Limitations</strong>
              <ul className="intel-list">
                {(selected.limitations ?? []).map((l, i) => <li key={i}>{l}</li>)}
              </ul>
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
