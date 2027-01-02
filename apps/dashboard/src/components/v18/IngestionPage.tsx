import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v18";
import {
  fetchV18Quality,
  fetchV18Runs,
  fmtNum,
  fmtTs,
  postIngestDatasetB,
} from "../../api/v18";
import { ChartCard, ErrorState, LoadingState, SectionHeader } from "../v14/ui";

export default function IngestionPage() {
  const [quality, setQuality] = useState<AnyObj | null>(null);
  const [runs, setRuns] = useState<AnyObj[]>([]);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");
  const [busy, setBusy] = useState(false);
  const [lastResult, setLastResult] = useState<string>("");

  const load = () => {
    Promise.all([fetchV18Quality(), fetchV18Runs(15)]).then(([q, r]) => {
      if (q && r) {
        setQuality(q);
        setRuns((r.runs ?? []) as AnyObj[]);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  };

  useEffect(load, []);

  const ingestSample = async () => {
    setBusy(true);
    const report = await postIngestDatasetB({
      timeframe: "1d",
      instrument_id: "SYN:XSYN:F0001",
    });
    setBusy(false);
    if (report) {
      setLastResult(
        `Run ${String(report.run_id)} · status ${String(report.status)} · ` +
          `accepted ${fmtNum(report.accepted)} · duplicates ${fmtNum(report.duplicates_identical)} · ` +
          `conflicts ${fmtNum(report.conflicts)} (synthetic Dataset B -> sidecar store)`
      );
      load();
    } else {
      setLastResult("Ingestion request failed — is the REST API running?");
    }
  };

  const prov: AnyObj = quality?.provenance ?? {};
  const quarantine: AnyObj = quality?.quarantine ?? {};
  const recentMissing: AnyObj[] = quality?.recent_missing ?? [];

  return (
    <div>
      <SectionHeader
        title="Ingestion Runs, Validation & Data Quality"
        hint="Idempotent pipeline: adapter -> validation -> normalization -> mapping -> provenance -> sidecar CandleStore. Conflicts are quarantined (never overwritten); missing bars are enumerated, never fabricated. Writes go to the V1.8 sidecar store, never the live charts store."
      />
      {phase === "loading" && <LoadingState />}
      {phase === "error" && (
        <ErrorState message="Ingestion status unavailable — is the REST API running (python3 -m data.rest_api)?" />
      )}
      {phase === "ready" && (
        <>
          <ChartCard title="Data-quality summary (provenance store)">
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Quality summary">
                <tbody>
                  <tr><td>Provenance records</td><td>{fmtNum(prov.provenance_records)}</td></tr>
                  <tr><td>Adjusted candles (separate series)</td><td>{fmtNum(prov.adjusted_candles)}</td></tr>
                  <tr><td>Quarantined records</td><td>{fmtNum(quarantine.total)}</td></tr>
                  <tr>
                    <td>Quarantine by reason</td>
                    <td>
                      {Object.entries(quarantine.by_reason ?? {})
                        .map(([k, v]) => `${k}: ${fmtNum(v)}`)
                        .join(" · ") || "none"}
                    </td>
                  </tr>
                  <tr>
                    <td>Runs by status</td>
                    <td>
                      {Object.entries(prov.runs_by_status ?? {})
                        .map(([k, v]) => `${k}: ${fmtNum(v)}`)
                        .join(" · ") || "no runs yet"}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            {recentMissing.length > 0 && (
              <ul className="intel-list">
                {recentMissing.slice(0, 10).map((m, i) => (
                  <li key={i}>
                    {String(m.instrument_id)} — missing {fmtNum(m.missing_count)} bars
                    (basis: {String(m.basis ?? "unknown")}; reported, never filled)
                  </li>
                ))}
              </ul>
            )}
          </ChartCard>

          <ChartCard title="Synthetic ingestion demo (Dataset B -> sidecar store)">
            <p className="hint">
              Ingests SYN:XSYN:F0001 daily synthetic bars through the full pipeline.
              Re-running is idempotent: identical bars count as duplicates, never
              rewrites. Dataset B is simulated — these are not market observations.
            </p>
            <button type="button" className="v14-button" onClick={ingestSample} disabled={busy}>
              {busy ? "Ingesting…" : "Ingest Dataset B sample (F0001 · 1d)"}
            </button>
            {lastResult && <p className="hint">{lastResult}</p>}
          </ChartCard>

          <ChartCard title="Validation history (ingestion runs)">
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Ingestion runs">
                <thead>
                  <tr>
                    <th>Started</th><th>Run</th><th>Provider</th><th>Instrument</th>
                    <th>TF</th><th>Status</th><th>Accepted / Fetched</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.length === 0 && (
                    <tr><td colSpan={7}>No ingestion runs recorded yet.</td></tr>
                  )}
                  {runs.map((r) => {
                    const stats: AnyObj = r.stats ?? {};
                    return (
                      <tr key={String(r.run_id)}>
                        <td>{fmtTs(r.started_at)}</td>
                        <td>{String(r.run_id).slice(0, 14)}…</td>
                        <td>{String(r.provider_id)}</td>
                        <td>{r.instrument_id ? String(r.instrument_id) : "—"}</td>
                        <td>{String(r.timeframe)}</td>
                        <td>{String(r.status)}</td>
                        <td>
                          {fmtNum(stats.accepted)} / {fmtNum(stats.fetched)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </ChartCard>
        </>
      )}
    </div>
  );
}
