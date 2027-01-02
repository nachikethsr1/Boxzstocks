import { useState } from "react";
import MarketOverviewPage from "./MarketOverviewPage";
import CorrelationExplorerPage from "./CorrelationExplorerPage";
import SimilarityPage from "./SimilarityPage";
import ClusterPage from "./ClusterPage";
import MarketRegimePage from "./MarketRegimePage";
import CrossEventsPage from "./CrossEventsPage";
import ResearchLabPage from "./ResearchLabPage";

/**
 * V1.4 Cross-Asset Intelligence Center.
 * Seven functional pages over the shared /api/v14 backend (same service
 * as the MCP cross-asset tools). All numbers are measured from stored
 * synthetic observations; nothing is hardcoded.
 */
const PAGES = [
  { id: "overview", label: "Market Overview" },
  { id: "correlation", label: "Correlation Explorer" },
  { id: "similarity", label: "Asset Similarity" },
  { id: "clusters", label: "Cluster Explorer" },
  { id: "regime", label: "Market Regime Monitor" },
  { id: "events", label: "Cross-Asset Event Radar" },
  { id: "research", label: "Research Lab" },
] as const;

type PageId = (typeof PAGES)[number]["id"];

export default function V14Center() {
  const [page, setPage] = useState<PageId>("overview");
  return (
    <section className="card v14-center">
      <div className="synthetic-watermark" role="note">
        SYNTHETIC EDUCATIONAL DATA — NOT REAL MARKET PRICES
      </div>
      <h2>Cross-Asset Intelligence (V1.4)</h2>
      <p className="hint">
        Multi-asset analysis over the five synthetic demo assets: correlations, similarity,
        clusters, market-wide behaviour, regimes and cross-asset events — every number calculated
        from stored observations with provenance.
      </p>
      <nav className="v14-nav" aria-label="Cross-asset pages">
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
      {page === "overview" && <MarketOverviewPage />}
      {page === "correlation" && <CorrelationExplorerPage />}
      {page === "similarity" && <SimilarityPage />}
      {page === "clusters" && <ClusterPage />}
      {page === "regime" && <MarketRegimePage />}
      {page === "events" && <CrossEventsPage />}
      {page === "research" && <ResearchLabPage />}
    </section>
  );
}
