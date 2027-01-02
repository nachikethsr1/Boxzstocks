import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v18";
import { fetchV18Licensing, fetchV18Providers, fmtTs } from "../../api/v18";
import { ChartCard, ErrorState, LoadingState, SectionHeader } from "../v14/ui";

function statusChip(status: string) {
  const cls =
    status === "EXPLICITLY_ALLOWED"
      ? "v16-chip-hold"
      : status === "EXPLICITLY_PROHIBITED"
        ? "v16-chip-sell"
        : "v16-chip-wait";
  return <span className={`v14-chip ${cls}`}>{status}</span>;
}

export default function ProvidersPage() {
  const [providers, setProviders] = useState<AnyObj[] | null>(null);
  const [licensing, setLicensing] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    Promise.all([fetchV18Providers(), fetchV18Licensing()]).then(([p, l]) => {
      if (p && l) {
        setProviders((p.providers ?? []) as AnyObj[]);
        setLicensing(l);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  }, []);

  const decisions: AnyObj[] = licensing?.recent_decisions ?? [];

  return (
    <div>
      <SectionHeader
        title="Providers & Licensing Gates"
        hint="Every adapter declares capabilities and licensing honestly. Training-class use requires EXPLICITLY_ALLOWED terms or a recorded approval — silence is never permission. The licensed real-data provider is a capability record only: no agreement, no credentials, no fetch path."
      />
      {phase === "loading" && <LoadingState />}
      {phase === "error" && (
        <ErrorState message="Providers unavailable — is the REST API running (python3 -m data.rest_api)?" />
      )}
      {phase === "ready" && providers && (
        <>
          <ChartCard title="Registered providers (V1.5 records merged honestly)">
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Providers">
                <thead>
                  <tr>
                    <th>Provider</th><th>Class</th><th>Status</th>
                    <th>Licensing</th><th>Candle source</th><th>Intervals</th>
                  </tr>
                </thead>
                <tbody>
                  {providers.map((p) => (
                    <tr key={String(p.provider_id)}>
                      <td>{String(p.provider_id)}</td>
                      <td>{String(p.dataset_classification ?? "unknown")}</td>
                      <td>{String(p.status)}</td>
                      <td>{statusChip(String(p.licensing_status ?? "NOT_DOCUMENTED"))}</td>
                      <td>{p.candle_source ? String(p.candle_source) : "—"}</td>
                      <td>{Array.isArray(p.supported_intervals) ? p.supported_intervals.join(", ") : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ChartCard>

          <ChartCard title="Licensing gate decisions (persisted)">
            <p className="hint">{String(licensing?.rule ?? "")}</p>
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Gate decisions">
                <thead>
                  <tr><th>When</th><th>Provider</th><th>Purpose</th><th>Decision</th><th>Reason</th></tr>
                </thead>
                <tbody>
                  {decisions.length === 0 && (
                    <tr><td colSpan={5}>No gate decisions recorded yet.</td></tr>
                  )}
                  {decisions.map((d, i) => (
                    <tr key={i}>
                      <td>{fmtTs(d.decided_at)}</td>
                      <td>{String(d.provider_id)}</td>
                      <td>{String(d.purpose)}</td>
                      <td>{d.allowed ? "ALLOWED" : "DENIED"}</td>
                      <td>{String(d.reason).slice(0, 140)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ChartCard>
        </>
      )}
    </div>
  );
}
