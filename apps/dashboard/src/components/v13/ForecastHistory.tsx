import type { EventEvaluation, EventRecord } from "../../api/v13";
import { fmtTs } from "../../api/v13";
import { fmtNum, fmtPct } from "../../api/state";

interface Props {
  history: EventRecord[];
  evaluation: EventEvaluation | null;
}

export default function ForecastHistory({ history, evaluation }: Props) {
  const ov = evaluation?.overall;
  return (
    <div>
      <h3>Forecast evaluation (resolved events)</h3>
      {ov && ov.scored_events > 0 ? (
        <>
          <p className="hint">
            Scored events: {fmtNum(ov.scored_events, 0)} · accuracy {fmtPct(ov.accuracy ?? 0)} ·
            Brier {ov.brier_score?.toFixed(3)} vs climatology {ov.climatology_brier_score?.toFixed(3)} ·
            calibration error {(ov.calibration_error ?? 0).toFixed(3)} · insufficient-evidence forecasts:{" "}
            {fmtNum(ov.insufficient_evidence_events, 0)}
          </p>
          <div className="intel-table-wrap">
            <table className="intel-table" aria-label="Event probability reliability">
              <thead>
                <tr><th>Confidence bin</th><th>Count</th><th>Mean confidence</th><th>Accuracy</th></tr>
              </thead>
              <tbody>
                {ov.reliability_bins.map((b) => (
                  <tr key={b.confidence_bin}>
                    <td>{b.confidence_bin}</td>
                    <td>{fmtNum(b.count, 0)}</td>
                    <td>{b.mean_confidence.toFixed(3)}</td>
                    <td>{b.accuracy.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="hint">
            If Brier is worse than climatology, the issued probabilities were worse than constant
            base rates on this synthetic data — reported as measured, not hidden.
          </p>
        </>
      ) : (
        <p className="hint">No scored resolved forecasts yet for this selection.</p>
      )}

      <h3>Forecast history</h3>
      {!history.length ? (
        <p className="hint">No resolved forecasts yet. Run the V1.3 event backtest to populate history.</p>
      ) : (
        <div className="intel-table-wrap">
          <table className="intel-table" aria-label="Resolved forecast history">
            <thead>
              <tr>
                <th>Event</th><th>Asset</th><th>Type</th><th>Forecast at</th><th>Horizon</th>
                <th>Predicted (argmax)</th><th>Actual</th><th>Actual %</th><th>Correct?</th><th>Model</th>
              </tr>
            </thead>
            <tbody>
              {history.map((e) => {
                const probs = e.forecast.direction_probabilities;
                const predicted = probs
                  ? Object.entries(probs).sort((a, b) => b[1] - a[1])[0][0]
                  : "insufficient";
                return (
                  <tr key={e.event_id}>
                    <td>{e.event_id}</td>
                    <td>{e.asset_id}</td>
                    <td>{e.event_type.replace(/_/g, " ")}</td>
                    <td>{fmtTs(e.created_at)}</td>
                    <td>{e.forecast.horizon}</td>
                    <td>{predicted}</td>
                    <td>{e.resolution.actual_outcome ?? "—"}</td>
                    <td>
                      {e.resolution.actual_return_percent != null
                        ? `${e.resolution.actual_return_percent.toFixed(2)}%`
                        : "—"}
                    </td>
                    <td>
                      {e.resolution.forecast_correct == null
                        ? "—"
                        : e.resolution.forecast_correct
                          ? "✓"
                          : "✗"}
                    </td>
                    <td>{e.model_version ?? "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
