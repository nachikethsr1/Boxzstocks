import { useState } from "react";
import ResearchOverviewPage from "./ResearchOverviewPage";
import MarketExplorerPage from "./MarketExplorerPage";
import StrategyLabPage from "./StrategyLabPage";
import BacktestStudioPage from "./BacktestStudioPage";
import RiskIntelligencePage from "./RiskIntelligencePage";
import AiAnalystPage from "./AiAnalystPage";
import ExperimentCenterPage from "./ExperimentCenterPage";
import ProductCenterPage from "./ProductCenterPage";

/**
 * V1.5 Research & Product Foundation center — 8 pages over /api/v15/*.
 * Historical research and hypothetical simulation only; every number comes
 * from the shared ResearchService backend (same logic as MCP).
 */
const PAGES = [
  { id: "overview", label: "Research Overview" },
  { id: "market", label: "Market Explorer" },
  { id: "lab", label: "Strategy Laboratory" },
  { id: "studio", label: "Backtest Studio" },
  { id: "risk", label: "Risk Intelligence" },
  { id: "analyst", label: "AI Research Analyst" },
  { id: "experiments", label: "Experiment Center" },
  { id: "product", label: "Product & System" },
] as const;

type PageId = (typeof PAGES)[number]["id"];

export default function V15Center() {
  const [page, setPage] = useState<PageId>("overview");
  return (
    <section className="card v14-center">
      <div className="synthetic-watermark" role="note">
        SIMULATED / HISTORICAL RESEARCH — NOT REAL TRADING · NO BROKER CONNECTION
      </div>
      <h2>Research Foundation (V1.5)</h2>
      <p className="hint">
        Historical data quality, causal features, reproducible strategies, backtests with explicit
        costs, risk & robustness analytics, honest ML comparison, and an evidence-based analyst —
        over the canonical store. Simulated results are labelled and never presented as earnings.
      </p>
      <nav className="v14-nav" aria-label="V1.5 research pages">
        {PAGES.map((p) => (
          <button key={p.id} type="button"
            className={`v14-nav-btn${page === p.id ? " active" : ""}`}
            onClick={() => setPage(p.id)}>
            {p.label}
          </button>
        ))}
      </nav>
      {page === "overview" && <ResearchOverviewPage />}
      {page === "market" && <MarketExplorerPage />}
      {page === "lab" && <StrategyLabPage />}
      {page === "studio" && <BacktestStudioPage />}
      {page === "risk" && <RiskIntelligencePage />}
      {page === "analyst" && <AiAnalystPage />}
      {page === "experiments" && <ExperimentCenterPage />}
      {page === "product" && <ProductCenterPage />}
    </section>
  );
}
