interface Props {
  symbol: string;
  series: number[];
  height?: number;
}

function sma(values: number[], window: number): (number | null)[] {
  const out: (number | null)[] = [];
  let sum = 0;
  for (let i = 0; i < values.length; i++) {
    sum += values[i];
    if (i >= window) sum -= values[i - window];
    out.push(i >= window - 1 ? sum / window : null);
  }
  return out;
}

function pathFor(values: (number | null)[], x: (i: number) => number, y: (v: number) => number): string {
  let d = "";
  let started = false;
  values.forEach((v, i) => {
    if (v === null || !Number.isFinite(v)) return;
    d += `${started ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
    started = true;
  });
  return d;
}

/** Lightweight SVG line chart (no chart dependency): price + SMA10 + SMA30. */
export default function PriceChart({ symbol, series, height = 260 }: Props) {
  const W = 820;
  const H = 280;
  const padL = 8;
  const padR = 64;
  const padT = 12;
  const padB = 22;
  const data = series.filter((v) => Number.isFinite(v) && v > 0);

  if (data.length < 2) {
    return (
      <div className="chart-empty">
        Not enough price history for {symbol} yet ({data.length} ticks).
      </div>
    );
  }

  const min = Math.min(...data);
  const max = Math.max(...data);
  const span = max - min || max * 0.01 || 1;
  const lo = min - span * 0.06;
  const hi = max + span * 0.06;
  const x = (i: number) => padL + (i / (data.length - 1)) * (W - padL - padR);
  const y = (v: number) => padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB);

  const pricePath = pathFor(data, x, y);
  const areaPath = `${pricePath}L${x(data.length - 1).toFixed(1)},${(H - padB).toFixed(1)}L${x(0).toFixed(1)},${(H - padB).toFixed(1)}Z`;
  const lastValue = data[data.length - 1];

  const gridValues = [0.25, 0.5, 0.75].map((f) => lo + (hi - lo) * f);

  return (
    <svg
      className="price-chart"
      viewBox={`0 0 ${W} ${H}`}
      style={{ height }}
      role="img"
      aria-label={`Price chart for ${symbol}`}
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id="priceFill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#4da3ff" stopOpacity="0.28" />
          <stop offset="100%" stopColor="#4da3ff" stopOpacity="0.02" />
        </linearGradient>
      </defs>
      {gridValues.map((v, i) => (
        <g key={i}>
          <line x1={padL} x2={W - padR} y1={y(v)} y2={y(v)} stroke="#1b2230" strokeWidth="1" />
          <text x={W - padR + 8} y={y(v) + 4} fill="#7d8798" fontSize="11">
            {v.toFixed(2)}
          </text>
        </g>
      ))}
      <path d={areaPath} fill="url(#priceFill)" stroke="none" />
      <path
        d={pathFor(sma(data, 30), x, y)}
        fill="none"
        stroke="#8b94a3"
        strokeWidth="1.2"
        strokeDasharray="4 3"
        vectorEffect="non-scaling-stroke"
      />
      <path
        d={pathFor(sma(data, 10), x, y)}
        fill="none"
        stroke="#f5b544"
        strokeWidth="1.4"
        vectorEffect="non-scaling-stroke"
      />
      <path
        d={pricePath}
        fill="none"
        stroke="#4da3ff"
        strokeWidth="2"
        vectorEffect="non-scaling-stroke"
      />
      <circle cx={x(data.length - 1)} cy={y(lastValue)} r="3.5" fill="#4da3ff" />
      <text x={W - padR + 8} y={y(lastValue) + 4} fill="#dbe4f0" fontSize="12" fontWeight="600">
        {lastValue.toFixed(2)}
      </text>
      <text x={padL} y={H - 6} fill="#5d6879" fontSize="11">
        fictional feed · {data.length} ticks · SMA10 (amber) · SMA30 (grey dashed)
      </text>
    </svg>
  );
}
