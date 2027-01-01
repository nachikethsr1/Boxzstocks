import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v15";
import { fetchSystem } from "../../api/v15";
import { ChartCard, ErrorState, LoadingState, MetricCard, SectionHeader } from "../v14/ui";

export default function ProductCenterPage() {
  const [data, setData] = useState<AnyObj | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    fetchSystem().then((res) => {
      if (res) { setData(res); setState("ready"); }
      else setState("error");
    });
  }, []);

  return (
    <div>
      <SectionHeader
        title="Product & System Center"
        hint="Architecture status, provider licensing records, security checklist and product-readiness state. This page describes engineering readiness only — it does NOT imply legal approval or regulatory authorisation."
      />
      {state === "loading" && <LoadingState />}
      {state === "error" && <ErrorState message="System status unavailable (API unreachable)." />}
      {state === "ready" && data && (
        <>
          <div className="v14-metric-grid">
            <MetricCard label="Algorithm version" value={String(data.algorithm_version ?? "—")} sub="research_engine" />
            <MetricCard label="Symbols stored" value={String((data.symbols_stored ?? []).length)} sub={(data.symbols_stored ?? []).join(", ").slice(0, 60)} />
            <MetricCard label="Backtest records" value={String(data.table_counts?.research_backtests ?? "—")} sub="append-only/deterministic" />
            <MetricCard label="Experiment runs" value={String(data.table_counts?.research_experiments ?? "—")} sub="append-only" />
          </div>
          <ChartCard title="Data providers & licensing records">
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Providers">
                <thead><tr><th>Provider</th><th>Status</th><th>Licensing</th></tr></thead>
                <tbody>
                  {((data.providers ?? []) as AnyObj[]).map((p) => (
                    <tr key={p.provider_id}>
                      <td>{p.provider_id}</td><td>{p.status}</td><td>{p.licensing}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="hint">
              No licensed real-market provider is configured in this build. STOCKMIND never fabricates
              real historical prices; user CSVs are the user's responsibility to license.
            </p>
          </ChartCard>
          <div className="v14-chart-grid">
            <ChartCard title="Hard boundaries (enforced by design)">
              <ul className="intel-list">
                {((data.boundaries ?? []) as string[]).map((b, i) => <li key={i}>{b}</li>)}
              </ul>
            </ChartCard>
            <ChartCard title="Security checklist (engineering state)">
              <ul className="intel-list">
                {((data.security_checklist ?? []) as string[]).map((b, i) => <li key={i}>{b}</li>)}
              </ul>
            </ChartCard>
          </div>
          <ChartCard title="Architecture status">
            <ul className="intel-list">
              <li><strong>Rust</strong> — infrastructure/validation crate (CI-verified; untouched by V1.5).</li>
              <li><strong>C++20</strong> — simulation engine, indicators, portfolio/risk (69/69 tests; untouched by V1.5).</li>
              <li><strong>Python</strong> — research engine (features/strategies/backtest/risk/robustness/ML/analyst), intelligence (V1.2), asset + cross-asset intelligence (V1.3/V1.4).</li>
              <li><strong>SQLite</strong> — single canonical store (`data/store/market.db`), research tables prefixed `research_`.</li>
              <li><strong>REST + MCP</strong> — one shared backend per surface family; MCP strictly read-only (47 tools).</li>
              <li><strong>Dashboard</strong> — V1.0 trading view, V1.2 Intelligence, V1.3/V1.4 centers, V1.5 research pages (this center).</li>
            </ul>
            <p className="hint">
              Product-readiness: see docs/PRODUCT_READINESS.md. A future public product involving securities
              data or investment services would require legal/regulatory review in each jurisdiction — the
              existence of this page is not compliance.
            </p>
          </ChartCard>
        </>
      )}
    </div>
  );
}
