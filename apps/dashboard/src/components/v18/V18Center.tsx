import { useState } from "react";
import DatasetsPage from "./DatasetsPage";
import IngestionPage from "./IngestionPage";
import ProvidersPage from "./ProvidersPage";

/**
 * V1.8 Historical Data Infrastructure Center — datasets/coverage,
 * providers/licensing, ingestion/quality over /api/v18/*.
 *
 * Labelling is load-bearing: Dataset A is a research package with ZERO
 * records (never shown as data), Dataset B is SYNTHETIC (never shown as
 * real observations), Dataset C is metadata. No broker, no orders.
 */
const PAGES = [
  { id: "datasets", label: "Datasets & Coverage" },
  { id: "providers", label: "Providers & Licensing" },
  { id: "ingestion", label: "Ingestion & Quality" },
] as const;

type PageId = (typeof PAGES)[number]["id"];

export default function V18Center() {
  const [page, setPage] = useState<PageId>("datasets");
  return (
    <section className="card v14-center">
      <div className="synthetic-watermark" role="note">
        HISTORICAL DATA (V1.8) · DATASET A = RESEARCH ONLY, NO RECORDS · DATASET B =
        SYNTHETIC · DATASET C = METADATA · NO BROKER CONNECTION
      </div>
      <h2>Historical Data Management (V1.8)</h2>
      <p className="hint">
        Provider adapters, exchange-qualified instrument mapping, a session-aware
        timestamp engine, auditable corporate-action adjustment and an idempotent
        ingestion pipeline with provenance + licensing gates — feeding sidecar
        stores only. Real licensed data can be accepted in the future once written
        rights exist; today the testable corpus is synthetic Dataset B.
      </p>
      <nav className="v14-nav" aria-label="V1.8 historical-data pages">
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
      {page === "datasets" && <DatasetsPage />}
      {page === "providers" && <ProvidersPage />}
      {page === "ingestion" && <IngestionPage />}
    </section>
  );
}
