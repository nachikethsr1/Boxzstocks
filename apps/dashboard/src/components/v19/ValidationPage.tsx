import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v19";
import { fetchV19Latest, fetchV19Overview, fmtVal, postV19Run } from "../../api/v19";
import { fmtNum } from "../../api/v18";
import { ChartCard, ErrorState, LoadingState, SectionHeader } from "../v14/ui";

function statusChip(status: string) {
  const cls = status === "passed" ? "v16-chip-hold" : "v16-chip-wait";
  return <span className={`v14-chip ${cls}`}>{String(status).toUpperCase()}</span>;
}

export default function ValidationPage() {
  const [overview, setOverview] = useState<AnyObj | null>(null);
  const [latest, setLatest] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");
  const [running, setRunning] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([fetchV19Overview(), fetchV19Latest()]).then(([o, l]) => {
      if (o && l) {
        setOverview(o);
        setLatest(l);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  }, []);

  const runSuite = async () => {
    setRunning(true);
    const payload = await postV19Run();
    setRunning(false);
    if (payload) {
      setLatest({
        status: payload.summary?.failed ? "completed_with_failures" : "completed",
        run_id: payload.run_id,
        summary: payload.summary,
        results: payload,
      });
      const ov = await fetchV19Overview();
      if (ov) setOverview(ov);
    }
  };

  const results: AnyObj = latest?.results ?? {};
  const scenarios: AnyObj[] = results.scenarios ?? [];
  const summary: AnyObj = latest?.summary ?? results.summary ?? {};
  const byCategory: AnyObj = summary.by_category ?? {};
  const selected = scenarios.find((s) => s.id === selectedId) ?? null;
  const neverRun = latest?.status === "never_run";

  return (
    <div>
      <SectionHeader
        title="Adversarial Validation Suite"
        hint="31 deterministic scenarios across 8 categories, executed through the real V1.8 pipeline (adapter -> provenance -> sidecar store -> replay) on synthetic fixtures. Click a scenario for its exact expected-vs-actual evidence."
      />
      {phase === "loading" && <LoadingState />}
      {phase === "error" && (
        <ErrorState message="V1.9 validation endpoints unavailable — is the REST API running (python3 -m data.rest_api)? Endpoints live under /api/v19/*. Note: older cached API processes will not serve /api/v19/*." />
      )}
      {phase === "ready" && (
        <>
          <div className="v14-metric-grid">
            <div className="v14-metric-card">
              <div className="v14-metric-label">Scenarios</div>
              <div className="v14-metric-value">{fmtNum(overview?.scenario_count ?? scenarios.length)}</div>
              <div className="v14-metric-sub">synthetic fixtures only</div>
            </div>
            <div className="v14-metric-card">
              <div className="v14-metric-label">Passed</div>
              <div className="v14-metric-value">{neverRun ? "—" : fmtNum(summary.passed)}</div>
              <div className="v14-metric-sub">failed: {neverRun ? "—" : fmtNum(summary.failed)}</div>
            </div>
            <div className="v14-metric-card">
              <div className="v14-metric-label">Latest run</div>
              <div className="v14-metric-value">{neverRun ? "never run" : String(latest?.run_id ?? "—")}</div>
              <div className="v14-metric-sub">
                {neverRun ? "press Run suite" : `duration ${fmtVal(results.duration_s)}s`}
              </div>
            </div>
          </div>

          <ChartCard title="Run the suite (synthetic, ~20s, temp stores)">
            <p className="hint">
              Executes all scenarios end-to-end and persists the run to the provenance
              sidecar. Results are labelled SYNTHETIC VALIDATION everywhere.
            </p>
            <button type="button" className="v14-nav-btn" onClick={runSuite} disabled={running}>
              {running ? "Running adversarial suite…" : "Run validation suite"}
            </button>
            {neverRun && (
              <span className="hint"> No run recorded yet — the catalogue is loaded, press Run.</span>
            )}
          </ChartCard>

          {!neverRun && scenarios.length > 0 && (
            <>
              <ChartCard title="By category">
                <div className="intel-table-wrap">
                  <table className="intel-table" aria-label="Validation by category">
                    <thead>
                      <tr><th>Category</th><th>Total</th><th>Passed</th><th>Failed</th></tr>
                    </thead>
                    <tbody>
                      {Object.entries(byCategory).map(([cat, v]: [string, any]) => (
                        <tr key={cat}>
                          <td>{cat}</td>
                          <td>{fmtNum(v.total)}</td>
                          <td>{fmtNum(v.passed)}</td>
                          <td>{fmtNum(v.failed)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </ChartCard>

              <ChartCard title="Scenarios (click for evidence)">
                <div className="intel-table-wrap">
                  <table className="intel-table" aria-label="Validation scenarios">
                    <thead>
                      <tr><th>ID</th><th>Category</th><th>Scenario</th><th>Status</th></tr>
                    </thead>
                    <tbody>
                      {scenarios.map((s) => (
                        <tr
                          key={String(s.id)}
                          onClick={() => setSelectedId(String(s.id))}
                          style={{ cursor: "pointer", fontWeight: String(s.id) === selectedId ? 700 : 400 }}
                        >
                          <td>{String(s.id)}</td>
                          <td>{String(s.category)}</td>
                          <td>{String(s.title)}</td>
                          <td>{statusChip(String(s.status))}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </ChartCard>

              {selected && (
                <ChartCard title={`${String(selected.id)} — ${String(selected.title)}`}>
                  <p><strong>Expected:</strong> {String(selected.expected)}</p>
                  <p><strong>Actual:</strong> {String(selected.actual)}</p>
                  <p><strong>Status:</strong> {statusChip(String(selected.status))}</p>
                  <div className="intel-table-wrap">
                    <table className="intel-table" aria-label="Scenario evidence">
                      <thead><tr><th>Evidence</th><th>Value</th></tr></thead>
                      <tbody>
                        {Object.entries(selected.evidence ?? {}).map(([k, v]) => (
                          <tr key={k}>
                            <td>{k}</td>
                            <td>{typeof v === "object" ? JSON.stringify(v) : fmtVal(v)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </ChartCard>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
