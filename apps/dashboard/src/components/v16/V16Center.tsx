import { useState } from "react";
import DecisionMonitorPage from "./DecisionMonitorPage";
import ScenarioExplorerPage from "./ScenarioExplorerPage";
import DecisionTimelinePage from "./DecisionTimelinePage";
import PolicyLaboratoryPage from "./PolicyLaboratoryPage";
import DecisionPerformancePage from "./DecisionPerformancePage";
import EvidenceExplorerPage from "./EvidenceExplorerPage";
import ModelRegistryPage from "./ModelRegistryPage";
import SystemHealthPage from "./SystemHealthPage";

/**
 * V1.6 Adaptive Decision Intelligence Center — 8 pages over /api/v16/*.
 * BUY/SELL/HOLD/WAIT here are hypothetical research labels on stored data:
 * never orders, never transactions, never advice. No broker exists.
 */
const PAGES = [
  { id: "monitor", label: "Decision Monitor" },
  { id: "scenarios", label: "Scenario Explorer" },
  { id: "timeline", label: "Decision Timeline" },
  { id: "lab", label: "Policy Laboratory" },
  { id: "performance", label: "Decision Performance" },
  { id: "evidence", label: "Evidence Explorer" },
  { id: "registry", label: "Model Registry" },
  { id: "health", label: "System Health" },
] as const;

type PageId = (typeof PAGES)[number]["id"];

export default function V16Center() {
  const [page, setPage] = useState<PageId>("monitor");
  return (
    <section className="card v14-center">
      <div className="synthetic-watermark" role="note">
        RESEARCH DECISIONS ONLY — HYPOTHETICAL SIMULATION · NOT TRANSACTIONS · NO BROKER CONNECTION
      </div>
      <h2>Adaptive Decision Intelligence (V1.6)</h2>
      <p className="hint">
        Observation-aware BUY / SELL / HOLD / WAIT research labels with explanations, scenario
        probabilities and uncertainty — replayed chronologically over stored data and evaluated
        honestly against outcomes and baselines. A research label is never an order.
      </p>
      <nav className="v14-nav" aria-label="V1.6 decision pages">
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
      {page === "monitor" && <DecisionMonitorPage />}
      {page === "scenarios" && <ScenarioExplorerPage />}
      {page === "timeline" && <DecisionTimelinePage />}
      {page === "lab" && <PolicyLaboratoryPage />}
      {page === "performance" && <DecisionPerformancePage />}
      {page === "evidence" && <EvidenceExplorerPage />}
      {page === "registry" && <ModelRegistryPage />}
      {page === "health" && <SystemHealthPage />}
    </section>
  );
}
