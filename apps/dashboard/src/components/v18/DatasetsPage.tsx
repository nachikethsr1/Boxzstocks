import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v18";
import { fetchV18Coverage, fetchV18Overview, fmtNum } from "../../api/v18";
import { ChartCard, ErrorState, LoadingState, SectionHeader } from "../v14/ui";

function labelChip(dataset: AnyObj) {
  const cls = dataset.id === "A" ? "v16-chip-wait" : dataset.id === "B" ? "v16-chip-hold" : "v16-chip-wait";
  return <span className={`v14-chip ${cls}`}>{String(dataset.label ?? "")}</span>;
}

export default function DatasetsPage() {
  const [overview, setOverview] = useState<AnyObj | null>(null);
  const [coverage, setCoverage] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    Promise.all([fetchV18Overview(), fetchV18Coverage()]).then(([o, c]) => {
      if (o && c) {
        setOverview(o);
        setCoverage(c);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  }, []);

  const datasets: AnyObj[] = overview?.datasets ?? [];
  const datasetC: AnyObj[] = coverage?.dataset_c ?? [];
  const datasetB: AnyObj = coverage?.dataset_b ?? {};

  return (
    <div>
      <SectionHeader
        title="Datasets & Instrument Coverage"
        hint="A = research package with no records · B = synthetic (never real observations) · C = metadata (no prices). Engine symbols are minted uniquely per exchange-qualified instrument; NSE and BSE are never merged."
      />
      {phase === "loading" && <LoadingState />}
      {phase === "error" && (
        <ErrorState message="V1.8 overview unavailable — is the REST API running (python3 -m data.rest_api)? Historical endpoints live under /api/v18/*." />
      )}
      {phase === "ready" && (
        <>
          <div className="v14-metric-grid">
            {datasets.map((d) => (
              <div className="v14-metric-card" key={String(d.id)}>
                <div className="v14-metric-label">
                  Dataset {String(d.id)} {labelChip(d)}
                </div>
                <div className="v14-metric-value">{fmtNum(d.records)}</div>
                <div className="v14-metric-sub">
                  {String(d.name)} · {String(d.data_status)}
                  {d.instruments ? ` · ${fmtNum(d.instruments)} instruments` : ""}
                </div>
                <div className="v14-metric-sub">{String(d.note ?? "")}</div>
              </div>
            ))}
          </div>

          <ChartCard title="Dataset B synthetic ingestion (sidecar store)">
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Dataset B coverage">
                <tbody>
                  <tr><td>Instruments (prepared)</td><td>{fmtNum(datasetB.instruments)}</td></tr>
                  <tr><td>Engine symbols minted</td><td>{fmtNum(datasetB.engine_symbols_minted)}</td></tr>
                  <tr><td>Instruments with ingested bars</td><td>{fmtNum(datasetB.instruments_with_data)}</td></tr>
                  <tr>
                    <td>Bars by timeframe</td>
                    <td>
                      {Object.entries(datasetB.bars_by_timeframe ?? {})
                        .map(([tf, n]) => `${tf}: ${fmtNum(n)}`)
                        .join(" · ") || "none ingested yet"}
                    </td>
                  </tr>
                  <tr><td>Label</td><td>{String(datasetB.label ?? "SYNTHETIC — NOT REAL OBSERVATIONS")}</td></tr>
                </tbody>
              </table>
            </div>
          </ChartCard>

          <ChartCard title="Dataset C instrument coverage (23 exchange-qualified instruments)">
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Dataset C coverage">
                <thead>
                  <tr>
                    <th>Instrument ID</th><th>Symbol</th><th>Exchange</th>
                    <th>Verification</th><th>Engine symbol</th><th>Data</th>
                  </tr>
                </thead>
                <tbody>
                  {datasetC.map((r) => (
                    <tr key={String(r.instrument_id)}>
                      <td>{String(r.instrument_id)}</td>
                      <td>{String(r.symbol)}</td>
                      <td>{String(r.exchange_code)}</td>
                      <td>{String(r.verification_status)}</td>
                      <td>{r.engine_symbol ? String(r.engine_symbol) : "—"}</td>
                      <td>
                        {r.data_present ? (
                          <span className="v14-chip v16-chip-hold">DATA PRESENT</span>
                        ) : (
                          <span className="v14-chip v16-chip-wait">NO DATA HELD</span>
                        )}
                      </td>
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
