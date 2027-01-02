import type { EventRecord } from "../../api/v13";
import { fmtTs } from "../../api/v13";

function ProbBar({ label, value, cls }: { label: string; value: number; cls: string }) {
  return (
    <div className="regime-row">
      <span className="regime-name">{label}</span>
      <span className="regime-bar">
        <span className={`prob-fill ${cls}`} style={{ width: `${Math.round(value * 100)}%` }} />
      </span>
      <span>{(value * 100).toFixed(1)}%</span>
    </div>
  );
}

export function EventCard({ event }: { event: EventRecord }) {
  const f = event.forecast;
  const probs = f.direction_probabilities;
  return (
    <article className="event-card">
      <header>
        <strong>{event.asset_id}</strong>
        <span className="event-type">{event.event_type.replace(/_/g, " ")}</span>
        <span className={`status-chip status-${event.status}`}>{event.status}</span>
      </header>
      <p className="hint">
        Detected {fmtTs(event.created_at)} · horizon {f.horizon} ({f.horizon_bars} bars) · origin{" "}
        {event.data_origin} · model {event.model_version ?? "—"}
      </p>
      {probs ? (
        <div>
          <ProbBar label="upward" value={probs.upward} cls="prob-up" />
          <ProbBar label="downward" value={probs.downward} cls="prob-down" />
          <ProbBar label="sideways" value={probs.sideways} cls="prob-side" />
          <p className="hint">
            Expected change {f.expected_change_percent?.toFixed(2) ?? "—"}% · range{" "}
            {f.change_range_percent?.lower?.toFixed(2) ?? "—"}% … {f.change_range_percent?.upper?.toFixed(2) ?? "—"}% ·
            outcome threshold ±{f.outcome_threshold_percent?.toFixed(2) ?? "—"}% (based on{" "}
            {f.based_on_resolved_samples ?? "—"} resolved historical windows)
          </p>
        </div>
      ) : (
        <p className="hint">
          <strong>insufficient_evidence</strong> — not enough resolved historical samples for this
          context; no probability is shown rather than inventing one.
        </p>
      )}
      <div className="event-evidence">
        <strong>Evidence:</strong>
        <ul className="intel-list">
          {event.evidence.map((e, i) => (
            <li key={i}>{e.description}</li>
          ))}
        </ul>
      </div>
      {event.invalidation_conditions.length > 0 && (
        <div>
          <strong>Invalidation:</strong>
          <ul className="intel-list">
            {event.invalidation_conditions.map((c, i) => (
              <li key={i}>{c.description}</li>
            ))}
          </ul>
        </div>
      )}
      {event.resolution.actual_outcome && (
        <p className="hint">
          Resolved {fmtTs(event.resolution.resolved_at)}: actual{" "}
          {event.resolution.actual_return_percent?.toFixed(2)}% → {event.resolution.actual_outcome}
          {event.resolution.forecast_correct != null
            ? ` (${event.resolution.forecast_correct ? "correct" : "incorrect"})`
            : ""}
        </p>
      )}
    </article>
  );
}

export default function EventRadar({ events }: { events: EventRecord[] }) {
  if (!events.length) {
    return (
      <p className="hint">
        No active events right now. Forecasts appear when the detector fires on new observations —
        and are never shown with invented probabilities.
      </p>
    );
  }
  return (
    <div className="event-grid">
      {events.map((e) => (
        <EventCard key={e.event_id} event={e} />
      ))}
    </div>
  );
}
