import { fmtDate } from "../../api/v14";

/** Hand-rolled SVG charts in the reference style (dark grid, green/red). */

export interface LineSeries {
  label: string;
  color: string;
  points: { ts: number; value: number }[];
}

const SERIES_COLORS = ["#5aa9e6", "#4cc38a", "#e8a13a", "#e5534b", "#9a7ee6", "#8ea0b3", "#e56aa0"];

export function LineChart({
  series,
  height = 220,
  yLabel,
  zeroLine = true,
}: {
  series: LineSeries[];
  height?: number;
  yLabel?: string;
  zeroLine?: boolean;
}) {
  const width = 640;
  const padL = 46;
  const padB = 26;
  const padT = 12;
  const plotW = width - padL - 12;
  const plotH = height - padT - padB;
  const all = series.flatMap((s) => s.points.map((p) => p.value)).filter(Number.isFinite);
  const allTs = series.flatMap((s) => s.points.map((p) => p.ts));
  if (!all.length) return <p className="hint">No plottable points (insufficient data).</p>;
  let minV = Math.min(...all);
  let maxV = Math.max(...all);
  if (zeroLine) {
    minV = Math.min(minV, 0);
    maxV = Math.max(maxV, 0);
  }
  if (minV === maxV) { minV -= 1; maxV += 1; }
  const tMin = Math.min(...allTs);
  const tMax = Math.max(...allTs);
  const x = (ts: number) => padL + ((ts - tMin) / Math.max(tMax - tMin, 1)) * plotW;
  const y = (v: number) => padT + (1 - (v - minV) / (maxV - minV)) * plotH;
  const gridVals = [minV, (minV + maxV) / 2, maxV];
  return (
    <svg className="v14-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={yLabel ?? "line chart"}>
      {gridVals.map((v, i) => (
        <g key={i}>
          <line x1={padL} x2={width - 12} y1={y(v)} y2={y(v)} className="grid-line" />
          <text x={padL - 6} y={y(v) + 3} textAnchor="end" className="svg-label">{v.toFixed(2)}</text>
        </g>
      ))}
      {zeroLine && minV < 0 && (
        <line x1={padL} x2={width - 12} y1={y(0)} y2={y(0)} className="zero-line" />
      )}
      {series.map((s, si) => {
        const color = s.color || SERIES_COLORS[si % SERIES_COLORS.length];
        const pts = s.points
          .filter((p) => Number.isFinite(p.value))
          .map((p) => `${x(p.ts)},${y(p.value)}`)
          .join(" ");
        return <polyline key={s.label} points={pts} fill="none" stroke={color} strokeWidth={1.6} />;
      })}
      <text x={padL + plotW / 2} y={height - 6} textAnchor="middle" className="svg-label">
        {fmtDate(tMin)} → {fmtDate(tMax)}{yLabel ? ` · ${yLabel}` : ""}
      </text>
    </svg>
  );
}

/** Correlation heatmap: green positive / red negative cells with values (reference style). */
export function CorrelationHeatmap({
  assets,
  matrix,
  counts,
  onSelect,
}: {
  assets: string[];
  matrix: (number | null)[][];
  counts: number[][];
  onSelect?: (a: string, b: string) => void;
}) {
  const cell = (v: number | null) => {
    if (v === null || !Number.isFinite(v)) return { bg: "#1b2431", fg: "#5b6b7d", text: "n/a" };
    const a = Math.min(Math.abs(v), 1);
    if (v >= 0) {
      return { bg: `rgba(76,195,138,${0.12 + 0.75 * a})`, fg: a > 0.55 ? "#06281a" : "#bfe9d4", text: v.toFixed(2) };
    }
    return { bg: `rgba(229,83,75,${0.12 + 0.75 * a})`, fg: a > 0.55 ? "#2a0a08" : "#f3c4c0", text: v.toFixed(2) };
  };
  return (
    <div className="v14-heatmap-wrap">
      <table className="v14-heatmap" aria-label="Correlation matrix heatmap">
        <thead>
          <tr>
            <th />
            {assets.map((a) => <th key={a}>{a.replace("SYNTH_", "")}</th>)}
          </tr>
        </thead>
        <tbody>
          {assets.map((rowAsset, i) => (
            <tr key={rowAsset}>
              <th>{rowAsset.replace("SYNTH_", "")}</th>
              {assets.map((colAsset, j) => {
                const v = matrix[i]?.[j];
                const c = cell(v ?? null);
                return (
                  <td
                    key={colAsset}
                    style={{ background: c.bg, color: c.fg }}
                    title={`${rowAsset} × ${colAsset}: ${c.text} (paired n=${counts[i]?.[j] ?? "—"})`}
                    onClick={() => onSelect?.(rowAsset, colAsset)}
                    className={onSelect ? "clickable" : undefined}
                  >
                    {c.text}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Horizontal bar list (regime distribution / contributions), reference style bars. */
export function BarList({ rows, max }: { rows: { label: string; value: number; display: string; color?: string }[]; max?: number }) {
  const m = max ?? Math.max(0.0001, ...rows.map((r) => Math.abs(r.value)));
  return (
    <div>
      {rows.map((r) => (
        <div key={r.label} className="regime-row">
          <span className="regime-name">{r.label}</span>
          <span className="regime-bar">
            <span
              className="regime-fill"
              style={{ width: `${Math.round((Math.abs(r.value) / m) * 100)}%`, background: r.color ?? "#4cc38a" }}
            />
          </span>
          <span>{r.display}</span>
        </div>
      ))}
    </div>
  );
}

/** Regime timeline as colored segments along time. */
const REGIME_COLORS: Record<string, string> = {
  broad_trending_up: "#3aa655",
  broad_trending_down: "#c0392b",
  high_volatility: "#b7791f",
  low_volatility: "#4f7cac",
  mixed_divergent: "#5b6b7d",
};

export function RegimeTimeline({ points }: { points: { ts: number; regime: string }[] }) {
  if (!points.length) return <p className="hint">No regime timeline available.</p>;
  const width = 640;
  const height = 54;
  const tMin = points[0].ts;
  const tMax = points[points.length - 1].ts;
  const x = (ts: number) => ((ts - tMin) / Math.max(tMax - tMin, 1)) * (width - 8) + 4;
  return (
    <svg className="v14-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Market regime timeline">
      {points.map((p, i) => {
        const x0 = x(p.ts);
        const x1 = i + 1 < points.length ? x(points[i + 1].ts) : width - 4;
        return (
          <rect key={i} x={x0} y={14} width={Math.max(1, x1 - x0)} height={18} fill={REGIME_COLORS[p.regime] ?? "#444"}>
            <title>{`${fmtDate(p.ts)} — ${p.regime}`}</title>
          </rect>
        );
      })}
      <text x={4} y={48} className="svg-label">{fmtDate(tMin)}</text>
      <text x={width - 4} y={48} textAnchor="end" className="svg-label">{fmtDate(tMax)}</text>
    </svg>
  );
}

/** Simple horizontal dendrogram from Ward merges (leaf order from final merges). */
export function Dendrogram({
  assets,
  merges,
}: {
  assets: string[];
  merges: { new_cluster_id: number; merged: [number, number]; height: number }[];
}) {
  if (!assets.length || !merges.length) return <p className="hint">Insufficient data for a dendrogram.</p>;
  type Node = { label: string; x: number } | { children: [Node, Node]; height: number; x: number };
  const leaves: Record<number, Node> = {};
  assets.forEach((a, i) => { leaves[i] = { label: a.replace("SYNTH_", ""), x: i }; });
  const byId: Record<number, Node> = { ...leaves };
  for (const m of merges) {
    const [a, b] = m.merged;
    const na = byId[a];
    const nb = byId[b];
    if (!na || !nb) continue;
    const midX = (na.x + nb.x) / 2;
    byId[m.new_cluster_id] = { children: [na, nb], height: m.height, x: midX };
  }
  const root = byId[merges[merges.length - 1].new_cluster_id];
  const maxH = Math.max(...merges.map((m) => m.height), 0.001);
  const width = 640;
  const height = 180;
  const padL = 16;
  const leafY = height - 22;
  const x = (v: number) => padL + v * ((width - padL * 2) / Math.max(assets.length - 1, 1));
  const y = (h: number) => leafY - (h / maxH) * (leafY - 14);
  const lines: React.ReactNode[] = [];
  const walk = (node: Node, key: string) => {
    if ("label" in node) {
      lines.push(<text key={key} x={x(node.x)} y={leafY + 14} textAnchor="middle" className="svg-label">{node.label}</text>);
      return;
    }
    const [l, r] = node.children;
    const yNode = y(node.height);
    lines.push(
      <g key={key} stroke="#4f7cac" strokeWidth={1.4}>
        <line x1={x(l.x)} x2={x(l.x)} y1={yNode} y2={"label" in l ? leafY : y((l as { height: number }).height)} />
        <line x1={x(r.x)} x2={x(r.x)} y1={yNode} y2={"label" in r ? leafY : y((r as { height: number }).height)} />
        <line x1={x(l.x)} x2={x(r.x)} y1={yNode} y2={yNode} />
      </g>,
    );
    walk(l, `${key}-l`);
    walk(r, `${key}-r`);
  };
  walk(root, "root");
  return (
    <svg className="v14-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Ward dendrogram">
      {lines}
    </svg>
  );
}
