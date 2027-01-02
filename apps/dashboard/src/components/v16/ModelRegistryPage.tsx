import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v16";
import { fetchPolicies16, fmtNum } from "../../api/v16";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader } from "../v14/ui";

export default function ModelRegistryPage() {
  const [data, setData] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    fetchPolicies16().then((res) => {
      if (res) {
        setData(res);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  }, []);

  const defaultPolicy: AnyObj | null = data?.default_policy ?? null;
  const registered: AnyObj[] = data?.registered_policies ?? [];
  const mlEvals: AnyObj[] = data?.ml_comparisons?.evaluations ?? [];
  const mlStatus: string = data?.ml_comparisons?.status ?? "unavailable";

  return (
    <div>
      <SectionHeader
        title="Model Registry"
        hint="Versioned decision policy (the V1.6 decision model) alongside the V1.5 ML comparisons. Ridge/logistic/MLP rows are baselines measured under purged chronological splits — they are never assumed superior, and the rule policy is never assumed superior either."
      />
      {phase === "loading" && <LoadingState />}
      {phase === "error" && <ErrorState message="Model registry unavailable — is the REST API running?" />}
      {phase === "ready" && data && (
        <>
          <div className="v14-metric-grid">
            <MetricCard label="Algorithm version" value={String(data.algorithm_version ?? "—")} sub="decision_engine" />
            <MetricCard label="Model version" value={String(data.model_version ?? "—")} sub="rule-based scorer + state machine" />
            <MetricCard label="Default policy" value={String(data.default_policy_version ?? "—")} sub={`${registered.length} registered`} />
            <MetricCard label="ML comparisons" value={mlStatus} sub="V1.5 purged-split baselines" />
          </div>
          {defaultPolicy && (
            <ChartCard title="Default policy parameters">
              <div className="intel-table-wrap">
                <table className="intel-table" aria-label="Default policy parameters">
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
          <ChartCard title="Registered policies (stored)">
            {registered.length ? (
              registered.map((p: AnyObj, i: number) => (
                <pre key={i} className="v16-json">{JSON.stringify(p, null, 2)}</pre>
              ))
            ) : (
              <EmptyState message="No policies registered yet — registering happens on the first persisted evaluation/replay." />
            )}
          </ChartCard>
          <ChartCard title="ML comparisons (V1.5, same store)">
            {mlStatus === "ok" && mlEvals.length ? (
              mlEvals.map((e: AnyObj) => (
                <div key={e.eval_id}>
                  <p className="hint">
                    {e.eval_id} · {e.symbol} · H={e.horizon}
                  </p>
                  <div className="intel-table-wrap">
                    <table className="intel-table" aria-label={`ML comparison ${e.eval_id}`}>
                      <thead><tr><th>Model</th><th>Directional accuracy</th><th>MAE</th><th>Brier</th></tr></thead>
                      <tbody>
                        {(Object.entries(e.results ?? {}) as [string, AnyObj][]).map(([name, r]) => (
                          <tr key={name}>
                            <td>{name}</td>
                            <td>{fmtNum(r.directional_accuracy, 4)}</td>
                            <td>{fmtNum(r.mae, 6)}</td>
                            <td>{fmtNum(r.brier, 4)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))
            ) : (
              <EmptyState message="No V1.5 ML comparison stored yet — run one from the V1.5 Strategy Laboratory. Until then the registry says so plainly." />
            )}
            <p className="hint">{data.note}</p>
          </ChartCard>
        </>
      )}
    </div>
  );
}
