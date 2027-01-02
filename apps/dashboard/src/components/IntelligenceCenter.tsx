import { useEffect, useState } from "react";
import type {
  IntelligenceReport,
  ModelAggregate,
  WalkForwardFold,
} from "../api/intelligence";
import { fetchIntelligenceReport } from "../api/intelligence";
import { fmtNum, fmtPct } from "../api/state";

/**
 * Intelligence Center (V1.2): walk-forward evaluation results for the
 * Transformer vs persistence / moving-average / linear-regression
 * baselines, uncertainty calibration, and regime classification.
 *
 * Everything shown is measured on fictional synthetic data by
 * `python3 -m intelligence.evaluation.run_experiment`; when no report
 * exists the panel says so instead of fabricating numbers.
 */

const MODEL_ORDER = ["transformer", "persistence", "moving_average", "linear_regression"];
const MODEL_LABELS: Record<string, string> = {
  transformer: "Transformer",
  persistence: "Persistence (0)",
  moving_average: "Moving average",
  linear_regression: "Linear regression",
};
const METRICS = [
  { key: "directional_accuracy", label: "Directional acc.", fmt: fmtPct },
  { key: "mae", label: "MAE", fmt: (v: number) => v.toFixed(5) },
  { key: "rmse", label: "RMSE", fmt: (v: number) => v.toFixed(5) },
  { key: "bias", label: "Bias", fmt: (v: number) => v.toFixed(5) },
] as const;

function bestModel(report: IntelligenceReport, metric: string, lowerBetter: boolean): string | null {
  let best: string | null = null;
  let bestVal = lowerBetter ? Infinity : -Infinity;
  for (const name of MODEL_ORDER) {
    const agg = report.walk_forward.aggregate[name];
    const v = agg?.overall?.[metric]?.mean;
    if (typeof v !== "number") continue;
    if (lowerBetter ? v < bestVal : v > bestVal) {
      bestVal = v;
      best = name;
    }
  }
  return best;
}

function ModelTable({
  aggregate,
  report,
}: {
  aggregate: Record<string, ModelAggregate>;
  report: IntelligenceReport;
}) {
  return (
    <div className="intel-table-wrap">
      <table className="intel-table" aria-label="Walk-forward aggregate metrics by model">
        <thead>
          <tr>
            <th>Model</th>
            {METRICS.map((m) => (
              <th key={m.key}>{m.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {MODEL_ORDER.filter((n) => aggregate[n]).map((name) => {
            const agg = aggregate[name];
            const rowBest = METRICS.map(
              (m) => bestModel(report, m.key, m.key !== "directional_accuracy") === name
            );
            return (
              <tr key={name} className={name === "transformer" ? "row-transformer" : undefined}>
                <td>{MODEL_LABELS[name] ?? name}</td>
                {METRICS.map((m, i) => {
                  const v = agg.overall[m.key];
                  return (
                    <td key={m.key} className={rowBest[i] ? "cell-best" : undefined}>
                      {v ? `${m.fmt(v.mean)} ± ${m.fmt(v.std)}` : "—"}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="hint">
        Values are mean ± std across walk-forward folds. Bold cells mark the best measured
        model per metric — the Transformer is <strong>not</strong> presumed better; whichever
        model wins is highlighted honestly.
      </p>
    </div>
  );
}

function FoldChart({ folds }: { folds: WalkForwardFold[] }) {
  const width = 640;
  const rowH = 26;
  const labelW = 86;
  const plotW = width - labelW - 10;
  const maxEnd = Math.max(...folds.flatMap((f) => [f.test[1], f.validation[1]]), 1);
  const x = (v: number) => labelW + (v / maxEnd) * plotW;
  return (
    <svg className="intel-svg" viewBox={`0 0 ${width} ${folds.length * rowH + 34}`} role="img" aria-label="Walk-forward fold segments">
      {folds.map((fold, i) => {
        const y = i * rowH + 8;
        const seg = (range: [number, number], cls: string) => (
          <rect
            key={cls}
            x={x(range[0])}
            y={y + 4}
            width={Math.max(1, x(range[1]) - x(range[0]))}
            height={rowH - 12}
            className={`wf-${cls}`}
          />
        );
        return (
          <g key={fold.fold}>
            <text x={4} y={y + rowH / 2 + 3} className="svg-label">Fold {fold.fold}</text>
            {seg(fold.train, "train")}
            {seg(fold.validation, "val")}
            {seg(fold.test, "test")}
          </g>
        );
      })}
      <g className="wf-legend">
        <rect x={labelW} y={folds.length * rowH + 10} width={12} height={8} className="wf-train" />
        <text x={labelW + 16} y={folds.length * rowH + 17}>train</text>
        <rect x={labelW + 60} y={folds.length * rowH + 10} width={12} height={8} className="wf-val" />
        <text x={labelW + 76} y={folds.length * rowH + 17}>validation</text>
        <rect x={labelW + 130} y={folds.length * rowH + 10} width={12} height={8} className="wf-test" />
        <text x={labelW + 146} y={folds.length * rowH + 17}>test (future)</text>
        <text x={labelW + 230} y={folds.length * rowH + 17}>gaps = purge (leak-safe)</text>
      </g>
    </svg>
  );
}

function CalibrationChart({ report }: { report: IntelligenceReport }) {
  const rows = report.uncertainty.mean_coverage_by_level ?? [];
  if (!rows.length) return <p className="hint">No calibration data.</p>;
  const width = 560;
  const height = 220;
  const padL = 44;
  const padB = 28;
  const padT = 14;
  const plotW = width - padL - 12;
  const plotH = height - padT - padB;
  const x = (level: number) => padL + level * plotW;
  const y = (cov: number) => padT + (1 - cov) * plotH;
  const line = rows.map((r) => `${x(r.level)},${y(r.coverage)}`).join(" ");
  return (
    <svg className="intel-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Nominal vs empirical interval coverage">
      {[0, 0.5, 0.8, 0.9, 0.95, 1].map((v) => (
        <g key={v}>
          <line x1={padL} x2={width - 12} y1={y(v)} y2={y(v)} className="grid-line" />
          <text x={padL - 6} y={y(v) + 3} textAnchor="end" className="svg-label">{Math.round(v * 100)}%</text>
        </g>
      ))}
      <line x1={x(0)} x2={x(0.95)} y1={y(0)} y2={y(0.95)} className="ideal-line" />
      <polyline points={line} className="coverage-line" fill="none" />
      {rows.map((r) => (
        <circle key={r.level} cx={x(r.level)} cy={y(r.coverage)} r={3.5} className="coverage-dot" />
      ))}
      <text x={padL + plotW / 2} y={height - 6} textAnchor="middle" className="svg-label">
        Nominal interval level → measured coverage (dashed perfect)
      </text>
    </svg>
  );
}

function ErrorChart({ report }: { report: IntelligenceReport }) {
  const first = Object.values(report.uncertainty.per_horizon)[0];
  const bins = first?.error_vs_uncertainty?.bins ?? [];
  if (!bins.length) return <p className="hint">No error-vs-uncertainty data.</p>;
  const width = 560;
  const padL = 48;
  const padB = 30;
  const padT = 14;
  const plotW = width - padL - 12;
  const height = 220;
  const plotH = height - padT - padB;
  const maxRmse = Math.max(...bins.map((b) => b.rmse), 1e-9);
  const maxSigma = Math.max(...bins.map((b) => b.sigma_max), 1e-9);
  const x = (v: number) => padL + (v / maxSigma) * plotW;
  const y = (v: number) => padT + (1 - v / maxRmse) * plotH;
  const points = bins.map((b) => `${x(b.sigma_max)},${y(b.rmse)}`).join(" ");
  return (
    <svg className="intel-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Forecast RMSE by predicted uncertainty bin">
      <line x1={padL} x2={width - 12} y1={y(0)} y2={y(0)} className="grid-line" />
      <line x1={padL} x2={padL} y1={padT} y2={y(0)} className="grid-line" />
      <polyline points={points} className="error-line" fill="none" />
      {bins.map((b, i) => (
        <circle key={i} cx={x(b.sigma_max)} cy={y(b.rmse)} r={3.5} className="error-dot">
          <title>{`sigma ${b.sigma_min.toFixed(4)}–${b.sigma_max.toFixed(4)} · RMSE ${b.rmse.toFixed(4)} · n=${b.count}`}</title>
        </circle>
      ))}
      <text x={padL - 6} y={y(maxRmse) + 3} textAnchor="end" className="svg-label">{maxRmse.toExponential(1)}</text>
      <text x={padL + plotW / 2} y={height - 6} textAnchor="middle" className="svg-label">
        Predicted σ (bin upper edge) → RMSE; rising line = uncertainty is informative
      </text>
    </svg>
  );
}

function RegimeTable({ report }: { report: IntelligenceReport }) {
  const { labels, per_class, macro_f1, macro_precision, macro_recall, accuracy } = report.regime;
  return (
    <div className="intel-two-col">
      <div>
        <h3>Per-class performance</h3>
        <table className="intel-table" aria-label="Regime per-class metrics">
          <thead>
            <tr><th>Class</th><th>Precision</th><th>Recall</th><th>F1</th><th>Support</th></tr>
          </thead>
          <tbody>
            {labels.map((label) => {
              const c = per_class[label];
              return (
                <tr key={label}>
                  <td>{label}</td>
                  <td>{c ? c.precision.toFixed(3) : "—"}</td>
                  <td>{c ? c.recall.toFixed(3) : "—"}</td>
                  <td>{c ? c.f1.toFixed(3) : "—"}</td>
                  <td>{c ? fmtNum(c.support, 0) : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="hint">
          Macro F1 {macro_f1.toFixed(3)} · P {macro_precision.toFixed(3)} · R {macro_recall.toFixed(3)} · accuracy{" "}
          {fmtPct(accuracy)}
        </p>
      </div>
      <div>
        <h3>Confusion matrix (rows = truth)</h3>
        <table className="intel-table intel-matrix" aria-label="Regime confusion matrix">
          <thead>
            <tr>
              <th />
              {labels.map((l) => (<th key={l}>{l.replace(/_/g, " ")}</th>))}
            </tr>
          </thead>
          <tbody>
            {report.regime.confusion_matrix.map((row, i) => (
              <tr key={labels[i] ?? i}>
                <th>{(labels[i] ?? "").replace(/_/g, " ")}</th>
                {row.map((v, j) => (
                  <td key={j} className={i === j ? "cell-best" : undefined}>{fmtNum(v, 0)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="hint">
          Labels are a documented synthetic heuristic on fictional data, not verified
          real-world regimes. See docs/INTELLIGENCE.md.
        </p>
      </div>
    </div>
  );
}

export default function IntelligenceCenter() {
  const [report, setReport] = useState<IntelligenceReport | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetchIntelligenceReport().then((r) => {
      if (!cancelled) {
        setReport(r);
        setLoaded(true);
      }
    });
    return () => { cancelled = true; };
  }, []);

  if (!loaded) return <section className="card"><h2>Intelligence Center</h2><p className="hint">Loading walk-forward report…</p></section>;
  if (!report) {
    return (
      <section className="card">
        <h2>Intelligence Center</h2>
        <p className="hint">
          No walk-forward evaluation report yet. Run{" "}
          <code>python3 -m intelligence.evaluation.run_experiment</code> to generate one — results
          never appear until actually measured.
        </p>
      </section>
    );
  }

  const model = report.model;
  const unc = report.uncertainty;
  return (
    <section className="card intel-center">
      <h2>Intelligence Center — model evaluation</h2>
      <p className="hint">
        {report.disclaimer} Registered model: {model.model_id ?? model.registered_version ?? "—"} ·{" "}
        {fmtNum(model.parameters, 0)} parameters · feature schema v{report.feature_schema_version} ·
        dataset <code>{report.dataset.dataset_id}</code> (hash {report.dataset.dataset_hash.slice(0, 12)}…) ·
        seed {report.seed}
      </p>

      <h3>Baseline competition (walk-forward aggregate)</h3>
      <ModelTable aggregate={report.walk_forward.aggregate} report={report} />

      <h3>Walk-forward folds (train → validation → purge → test)</h3>
      <FoldChart folds={report.walk_forward.folds} />
      <p className="hint">
        {report.walk_forward.n_folds} expanding folds, purge {report.walk_forward.purge_windows}{" "}
        windows between splits — no future leakage by construction.
      </p>
      <div className="intel-table-wrap">
        <table className="intel-table" aria-label="Per-fold split sizes">
          <thead>
            <tr><th>Fold</th><th>Train windows</th><th>Validation</th><th>Test</th><th>Transformer MAE</th><th>Persistence MAE</th></tr>
          </thead>
          <tbody>
            {report.walk_forward.folds.map((f) => (
              <tr key={f.fold}>
                <td>Fold {f.fold}</td>
                <td>{fmtNum(f.n_train, 0)}</td>
                <td>{fmtNum(f.n_val, 0)}</td>
                <td>{fmtNum(f.n_test, 0)}</td>
                <td>{f.models.transformer?.overall.mae?.toFixed(5) ?? "—"}</td>
                <td>{f.models.persistence?.overall.mae?.toFixed(5) ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>Forecast errors by horizon (aggregate MAE ± std)</h3>
      <div className="intel-table-wrap">
        <table className="intel-table" aria-label="Per-horizon MAE by model">
          <thead>
            <tr>
              <th>Model</th>
              {["5", "20", "60"].map((h) => <th key={h}>h={h} MAE</th>)}
            </tr>
          </thead>
          <tbody>
            {MODEL_ORDER.filter((n) => report.walk_forward.aggregate[n]).map((name) => (
              <tr key={name} className={name === "transformer" ? "row-transformer" : undefined}>
                <td>{MODEL_LABELS[name] ?? name}</td>
                {["5", "20", "60"].map((h) => {
                  const v = report.walk_forward.aggregate[name]?.per_horizon?.[h]?.mae;
                  return <td key={h}>{v ? `${v.mean.toFixed(5)} ± ${v.std.toFixed(5)}` : "—"}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>Uncertainty calibration</h3>
      <p className="hint">
        Mean calibration error across levels: {unc.calibration_error.toFixed(3)}. Perfect = measured
        coverage matches the nominal interval (dashed line). Error rises with predicted σ when the
        uncertainty head is informative.
      </p>
      <div className="intel-two-col">
        <CalibrationChart report={report} />
        <ErrorChart report={report} />
      </div>
      <div className="intel-table-wrap">
        <table className="intel-table" aria-label="Coverage by interval level">
          <thead><tr><th>Interval</th><th>Measured coverage</th><th>Mean width</th></tr></thead>
          <tbody>
            {(unc.mean_coverage_by_level ?? []).map((r) => (
              <tr key={r.level}>
                <td>{Math.round(r.level * 100)}%</td>
                <td>{fmtPct(r.coverage)}</td>
                <td>{r.width.toFixed(5)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>Regime performance (final fold)</h3>
      <RegimeTable report={report} />

      <h3>Model version history</h3>
      <p className="hint">
        Current registered version: <strong>{model.model_id ?? "—"}</strong> (
        {model.registered_version ?? "unregistered run"}). Full history and side-by-side
        comparison are available through the registry-backed MCP tools{" "}
        <code>get_model_info</code> and <code>compare_model_versions</code>; each registered
        version stores its dataset hash, seed, training duration and validation/test metrics.
      </p>
    </section>
  );
}
