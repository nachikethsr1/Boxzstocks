import { useEffect, useState } from "react";
import type { CrossAssetEvent } from "../../api/v14";
import { fetchCrossEvents, fmtDate } from "../../api/v14";
import { EmptyState, ErrorState, LoadingState, SectionHeader, Selector } from "./ui";

const CATEGORIES = [
  "all",
  "simultaneous_volatility",
  "correlation_spike",
  "broad_movement",
  "divergence",
  "regime_cluster_change",
];

function EvidenceList({ event }: { event: CrossAssetEvent }) {
  return (
    <ul className="intel-list">
      {event.evidence.map((e, i) => (
        <li key={i}>
          {Object.entries(e)
            .map(([k, v]) => `${k}=${typeof v === "number" ? v.toFixed(4) : String(v)}`)
            .join(" · ")}
        </li>
      ))}
    </ul>
  );
}

export default function CrossEventsPage() {
  const [category, setCategory] = useState("all");
  const [events, setEvents] = useState<CrossAssetEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [selected, setSelected] = useState<CrossAssetEvent | null>(null);

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    fetchCrossEvents(category === "all" ? undefined : category, 80).then((res) => {
      if (cancelled) return;
      if (res) { setEvents(res.events); setTotal(res.total); setState("ready"); }
      else setState("error");
    });
    return () => { cancelled = true; };
  }, [category]);

  return (
    <div>
      <SectionHeader
        title="Cross-Asset Event Radar"
        hint="Descriptive detections over the aligned synthetic universe (simultaneous volatility, correlation spikes, broad movements, divergence, regime-change clusters). No probabilities are attached to these detections."
      />
      <div className="v14-controls">
        <Selector label="Category" value={category} options={CATEGORIES} onChange={setCategory} />
        <span className="hint">{total} stored events{category !== "all" ? ` in ${category}` : ""}</span>
      </div>
      {state === "loading" && <LoadingState message="Loading stored cross-asset events…" />}
      {state === "error" && <ErrorState message="Events unavailable. Run python3 scripts/run_cross_asset_experiments.py to detect and store them." />}
      {state === "ready" && !events.length && (
        <EmptyState message="No events in this category. Detections are written by the cross-asset experiment runner — nothing is invented for display." />
      )}
      {state === "ready" && events.length > 0 && (
        <div className="v14-events-layout">
          <div className="event-evidence">
            {events.map((e) => (
              <button
                key={e.event_id}
                type="button"
                className={`event-card v14-event-row${selected?.event_id === e.event_id ? " selected" : ""}`}
                onClick={() => setSelected(e)}
              >
                <span className="event-type">{e.category.replace(/_/g, " ")}</span>
                <span>{fmtDate(e.detected_at)}</span>
                <span>{e.affected_assets.map((a) => a.replace("SYNTH_", "")).join(", ")}</span>
                <span className="dim">{e.event_id}</span>
              </button>
            ))}
          </div>
          {selected && (
            <section className="event-card">
              <header>
                <strong>{selected.category.replace(/_/g, " ")}</strong>
                <span className="status-chip">{selected.event_id}</span>
              </header>
              <p className="hint">
                Detected {fmtDate(selected.detected_at)} · assets: {selected.affected_assets.join(", ")} ·
                origin synthetic
              </p>
              <p>{selected.explanation}</p>
              <p className="hint">Threshold: {selected.threshold}</p>
              <p className="hint">Evidence quality: {selected.evidence_quality}</p>
              <strong>Supporting observations</strong>
              <EvidenceList event={selected} />
              <strong>Limitations</strong>
              <ul className="intel-list">
                {selected.limitations.map((l, i) => <li key={i}>{l}</li>)}
              </ul>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
