import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v19";
import { fetchV19Latest, fmtVal } from "../../api/v19";
import { fetchV18Quality, fmtNum } from "../../api/v18";
import { ChartCard, EmptyState, ErrorState, LoadingState, SectionHeader } from "../v14/ui";

function EvidenceRows({ id, byId }: { id: string; byId: Record<string, AnyObj> }) {
  const s = byId[id];
  if (!s) return <p className="hint">Scenario {id} not in latest run.</p>;
  return (
    <>
      <p>
        <strong>{String(s.id)}</strong> {String(s.title)} — {String(s.status)}
      </p>
      <p className="hint">{String(s.actual)}</p>
      <div className="intel-table-wrap">
        <table className="intel-table" aria-label={`Evidence ${id}`}>
          <tbody>
            {Object.entries(s.evidence ?? {}).map(([k, v]) => (
              <tr key={k}>
                <td>{k}</td>
                <td>{typeof v === "object" ? JSON.stringify(v) : fmtVal(v)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

const SECTIONS: Array<{ title: string; ids: string[]; note: string }> = [
  {
    title: "Raw vs Adjusted Prices",
    ids: ["S1.1", "S1.2", "S1.5"],
    note: "Raw stored prices are never overwritten; adjusted series live separately with audit factors. Wrong-basis deliveries are quarantined, not merged.",
  },
  {
    title: "Corporate Actions & Replay",
    ids: ["S2.1", "S2.2", "S2.4"],
    note: "Point-in-time (as-of) adjustment excludes not-yet-announced actions — no future corporate-action leakage into earlier bars.",
  },
  {
    title: "Missing 5-Minute Intervals",
    ids: ["S3.1", "S3.3", "S3.4"],
    note: "Gaps are enumerated, never fabricated. Holidays are not missing data; early-close days have shorter expected sessions; unlisted dates stay UNKNOWN.",
  },
  {
    title: "Provider Conflicts",
    ids: ["S4.1", "S4.2", "S4.4"],
    note: "Identical deliveries keep both providers' provenance. Conflicts quarantine by default; explicit provider_priority supersession is logged per record.",
  },
  {
    title: "Late & Out-of-Order Data",
    ids: ["S5.2", "S5.3", "S5.4"],
    note: "Event time vs receive time are both preserved. Late bars never rewrite earlier decisions (prefix invariant); stale observations are never fresh news.",
  },
  {
    title: "ML Leakage Audit",
    ids: ["S6.2", "S6.3", "S6.4"],
    note: "Purge must cover label horizon + feature lookback (old purge leaked 63 bars into later splits). Label-like payload columns can no longer become features; scalers fit on train only. Detectors are proven to fail on intentionally leaky features (tests/v19).",
  },
  {
    title: "Performance & Reproducibility (measured)",
    ids: ["S8.1", "S8.2"],
    note: "Throughputs measured on this run's fixtures (20k records) — indicative on this hardware only, not extrapolated claims.",
  },
];

export default function EvidencePage() {
  const [latest, setLatest] = useState<AnyObj | null>(null);
  const [quality, setQuality] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    Promise.all([fetchV19Latest(), fetchV18Quality()]).then(([l, q]) => {
      if (l) {
        setLatest(l);
        setQuality(q);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  }, []);

  const scenarios: AnyObj[] = latest?.results?.scenarios ?? [];
  const byId: Record<string, AnyObj> = Object.fromEntries(
    scenarios.map((s) => [String(s.id), s]),
  );
  const quarantine: AnyObj = quality?.quarantine ?? {};
  const neverRun = latest?.status === "never_run";

  return (
    <div>
      <SectionHeader
        title="Evidence Detail"
        hint="Exact numbers from the latest suite run (synthetic fixtures). Quarantine counts below come from the live V1.8 sidecar provenance."
      />
      {phase === "loading" && <LoadingState />}
      {phase === "error" && (
        <ErrorState message="V1.9 evidence unavailable — is the REST API running with the V1.9 build?" />
      )}
      {phase === "ready" && neverRun && (
        <EmptyState message="No validation run recorded yet. Open 'Validation Results' and press 'Run validation suite'." />
      )}
      {phase === "ready" && !neverRun && (
        <>
          {SECTIONS.map((sec) => (
            <ChartCard key={sec.title} title={sec.title}>
              <p className="hint">{sec.note}</p>
              {sec.ids.map((id) => (
                <EvidenceRows key={id} id={id} byId={byId} />
              ))}
            </ChartCard>
          ))}
          <ChartCard title="Quarantined Records (live sidecar provenance)">
            <p className="hint">
              Total quarantined: {fmtNum(quarantine.total)} — every rejected record is
              preserved with full original values for audit.
            </p>
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Quarantine by reason">
                <thead><tr><th>Reason</th><th>Count</th></tr></thead>
                <tbody>
                  {Object.entries(quarantine.by_reason ?? {}).map(([reason, n]: [string, any]) => (
                    <tr key={reason}><td>{reason}</td><td>{fmtNum(n)}</td></tr>
                  ))}
                  {Object.keys(quarantine.by_reason ?? {}).length === 0 && (
                    <tr><td colSpan={2}>Nothing quarantined in this sidecar store yet.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </ChartCard>
        </>
      )}
    </div>
  );
}
