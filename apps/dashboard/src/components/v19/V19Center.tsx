import { useState } from "react";
import EvidencePage from "./EvidencePage";
import ValidationPage from "./ValidationPage";

/**
 * V1.9 Validation Center — adversarial validation of the V1.8
 * historical-data infrastructure. Every number shown comes from
 * deterministic SYNTHETIC fixtures executed through the real pipeline;
 * nothing here is real-market performance evidence.
 */
const PAGES = [
  { id: "validation", label: "Validation Results" },
  { id: "evidence", label: "Gaps, Conflicts & Leakage Evidence" },
] as const;

type PageId = (typeof PAGES)[number]["id"];

export default function V19Center() {
  const [page, setPage] = useState<PageId>("validation");
  return (
    <section className="card v14-center">
      <div className="synthetic-watermark" role="note">
        VALIDATION (V1.9) · SYNTHETIC FIXTURES ONLY · NOT REAL-MARKET PERFORMANCE ·
        DATASET A = RESEARCH ONLY · DATASET B = SYNTHETIC · DATASET C = METADATA ·
        NO BROKER CONNECTION
      </div>
      <h2>Historical Data Quality &amp; Research Validation (V1.9)</h2>
      <p className="hint">
        Adversarial edge-case testing of the V1.8 stack: raw-vs-adjusted prices,
        corporate actions, missing 5-minute candles, multi-provider conflicts,
        late/out-of-order data, and a machine-learning leakage audit — each scenario
        records expected vs actual numbers on synthetic fixtures. Run the suite to
        regenerate evidence on this machine.
      </p>
      <nav className="v14-nav" aria-label="V1.9 validation pages">
        {PAGES.map((p) => (
          <button
            key={p.id}
            type="button"
            className={`v14-nav-btn${page === p.id ? " active" : ""}`}
            onClick={() => setPage(p.id)}
          >
            {p.label}
          </button>
        ))}
      </nav>
      {page === "validation" && <ValidationPage />}
      {page === "evidence" && <EvidencePage />}
    </section>
  );
}
