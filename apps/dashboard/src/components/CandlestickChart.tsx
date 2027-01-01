import { useEffect, useMemo, useRef, useState } from "react";
import type { Candle } from "../api/marketData";
import { timeframeSeconds } from "../api/marketData";
import { ema, rsi, sma } from "../lib/indicators";

interface Props {
  candles: Candle[];
  symbol: string;
  timeframe: string;
  showSMA: boolean;
  showEMA: boolean;
  showRSI: boolean;
  /** AI prediction annotation (NOT observed data) — drawn dashed amber. */
  prediction?: { expectedReturn: number; label: string } | null;
  /** Increment to reset zoom/pan to the latest window. */
  resetToken: number;
  replayActive?: boolean;
  height?: number;
}

interface ViewState {
  start: number;
  count: number;
}

const DEFAULT_WINDOW = 120;

export default function CandlestickChart({
  candles,
  symbol,
  timeframe,
  showSMA,
  showEMA,
  showRSI,
  prediction,
  resetToken,
  replayActive = false,
  height = 340,
}: Props) {
  const [view, setView] = useState<ViewState | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRef = useRef<{ x: number; start: number } | null>(null);

  // Reset the window whenever the dataset identity changes.
  useEffect(() => {
    setView(null);
  }, [symbol, timeframe, resetToken]);

  const total = candles.length;
  const effectiveView: ViewState = useMemo(() => {
    if (view) {
      const count = Math.max(5, Math.min(view.count, Math.max(total, 5)));
      const start = Math.max(0, Math.min(view.start, Math.max(0, total - count)));
      return { start, count };
    }
    const count = Math.min(DEFAULT_WINDOW, Math.max(total, 1));
    return { start: Math.max(0, total - count), count };
  }, [view, total]);

  const visible = candles.slice(effectiveView.start, effectiveView.start + effectiveView.count);
  const closes = useMemo(() => candles.map((c) => c.close), [candles]);
  const sma10 = useMemo(() => sma(closes, 10), [closes]);
  const sma30 = useMemo(() => sma(closes, 30), [closes]);
  const ema12 = useMemo(() => ema(closes, 12), [closes]);
  const ema26 = useMemo(() => ema(closes, 26), [closes]);
  const rsi14 = useMemo(() => rsi(closes), [closes]);

  // Wheel zoom (non-passive listener so the page doesn't scroll).
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      setView((v) => {
        const cur = v ?? effectiveView;
        const factor = e.deltaY > 0 ? 1.2 : 0.8;
        const count = Math.round(Math.max(10, Math.min(total || 10, cur.count * factor)));
        const end = cur.start + cur.count;
        const start = Math.max(0, Math.min(end - count, Math.max(0, total - count)));
        return { start, count };
      });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [effectiveView, total]);

  if (total < 2) {
    return (
      <div className="chart-empty">
        Not enough candles for {symbol} ({timeframe}) yet — {total} bar(s). Missing bars are never fabricated.
      </div>
    );
  }

  const W = 820;
  const H = 300;
  const padL = 6;
  const padR = 58;
  const plotW = W - padL - padR;
  const volH = 44;
  const rsiH = showRSI ? 54 : 0;
  const gapVol = 8;
  const gapRsi = showRSI ? 8 : 0;
  const priceH = H - volH - rsiH - gapVol - gapRsi - 14;
  const priceTop = 8;
  const volTop = priceTop + priceH + gapVol;
  const rsiTop = volTop + volH + gapRsi;

  const slotW = plotW / Math.max(visible.length, 1);
  const bodyW = Math.max(1, Math.min(14, slotW * 0.65));
  const x = (i: number) => padL + slotW * i + slotW / 2;

  let hi = -Infinity;
  let lo = Infinity;
  let volMax = 0;
  for (const c of visible) {
    hi = Math.max(hi, c.high);
    lo = Math.min(lo, c.low);
    volMax = Math.max(volMax, c.volume);
  }
  let predPrice: number | null = null;
  if (prediction && visible.length) {
    const lastClose = visible[visible.length - 1].close;
    predPrice = lastClose * Math.exp(prediction.expectedReturn);
    hi = Math.max(hi, predPrice);
    lo = Math.min(lo, predPrice);
  }
  const span = hi - lo || hi * 0.01 || 1;
  const yLo = lo - span * 0.08;
  const yHi = hi + span * 0.08;
  const y = (v: number) => priceTop + (1 - (v - yLo) / (yHi - yLo)) * priceH;
  const yVol = (v: number) => volTop + volH - (volMax > 0 ? (v / volMax) * volH : 0);
  const yRsi = (v: number) => rsiTop + (1 - v / 100) * rsiH;

  const linePath = (series: (number | null)[], mapY: (v: number) => number) => {
    let d = "";
    let started = false;
    visible.forEach((_, i) => {
      const idx = effectiveView.start + i;
      const v = series[idx];
      if (v === null || v === undefined || !Number.isFinite(v)) return;
      d += `${started ? "L" : "M"}${x(i).toFixed(1)},${mapY(v).toFixed(1)}`;
      started = true;
    });
    return d;
  };

  const tfSeconds = timeframeSeconds(timeframe);
  const gaps: number[] = [];
  for (let i = 1; i < visible.length; i++) {
    if (visible[i].ts - visible[i - 1].ts > tfSeconds) gaps.push(i);
  }

  const lastIndex = effectiveView.start + visible.length - 1;
  const lastClose = closes[lastIndex];

  const clampStart = (start: number) =>
    Math.max(0, Math.min(start, Math.max(0, total - effectiveView.count)));

  const onPointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    (e.target as Element).setPointerCapture?.(e.pointerId);
    dragRef.current = { x: e.clientX, start: effectiveView.start };
  };
  const onPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!dragRef.current) return;
    const dxBars = Math.round(((dragRef.current.x - e.clientX) / Math.max(slotW, 1)) * (W / (e.currentTarget.clientWidth || W)));
    setView({ start: clampStart(dragRef.current.start + dxBars), count: effectiveView.count });
  };
  const onPointerUp = () => {
    dragRef.current = null;
  };

  const zoomBy = (factor: number) => {
    const cur = effectiveView;
    const count = Math.round(Math.max(10, Math.min(total || 10, cur.count * factor)));
    setView({ start: clampStart(cur.start + cur.count - count), count });
  };

  return (
    <div>
      <div className="chart-controls">
        <button className="btn small" onClick={() => zoomBy(0.7)} title="Zoom in">＋ Zoom</button>
        <button className="btn small" onClick={() => zoomBy(1.4)} title="Zoom out">－ Zoom</button>
        <button className="btn small" onClick={() => setView(null)} title="Reset view to latest bars">Reset view</button>
        <span className="hint chart-hint">
          drag to pan · scroll to zoom · showing {visible.length}/{total} bars
          {replayActive ? " · replay reveal (observed prefix)" : ""}
        </span>
      </div>
      <svg
        ref={svgRef}
        className="price-chart candlestick-chart"
        viewBox={`0 0 ${W} ${H}`}
        style={{ height, cursor: "grab" }}
        role="img"
        aria-label={`Candlestick chart for ${symbol} (${timeframe})`}
        preserveAspectRatio="none"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerLeave={onPointerUp}
        onDoubleClick={() => setView(null)}
      >
        {/* price grid */}
        {[0.25, 0.5, 0.75].map((f) => {
          const v = yLo + (yHi - yLo) * f;
          return (
            <g key={f}>
              <line x1={padL} x2={W - padR} y1={y(v)} y2={y(v)} stroke="#1b2230" strokeWidth="1" />
              <text x={W - padR + 6} y={y(v) + 4} fill="#7d8798" fontSize="11">{v.toFixed(2)}</text>
            </g>
          );
        })}

        {/* prediction projection (AI estimate, visually distinct) */}
        {prediction && predPrice !== null && visible.length > 0 && (
          <g>
            <line
              x1={x(visible.length - 1)} x2={x(visible.length - 1) + slotW * 6}
              y1={y(lastClose)} y2={y(predPrice)}
              stroke="#f5b544" strokeWidth="1.6" strokeDasharray="5 3" fill="none"
            />
            <circle cx={x(visible.length - 1) + slotW * 6} cy={y(predPrice)} r="3" fill="#f5b544" />
            <text x={x(visible.length - 1) + slotW * 6 + 6} y={y(predPrice) + 4} fill="#f5b544" fontSize="11">
              AI est. {prediction.label}
            </text>
          </g>
        )}

        {/* indicator overlays */}
        {showSMA && (
          <>
            <path d={linePath(sma10, y)} fill="none" stroke="#f5b544" strokeWidth="1.3" vectorEffect="non-scaling-stroke" />
            <path d={linePath(sma30, y)} fill="none" stroke="#8b94a3" strokeWidth="1.1" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
          </>
        )}
        {showEMA && (
          <>
            <path d={linePath(ema12, y)} fill="none" stroke="#4da3ff" strokeWidth="1.3" vectorEffect="non-scaling-stroke" />
            <path d={linePath(ema26, y)} fill="none" stroke="#c084fc" strokeWidth="1.3" vectorEffect="non-scaling-stroke" />
          </>
        )}

        {/* candles + volume */}
        {visible.map((c, i) => {
          const up = c.close >= c.open;
          const color = up ? "#34d399" : "#f87171";
          const top = y(Math.max(c.open, c.close));
          const bottom = y(Math.min(c.open, c.close));
          return (
            <g key={`${c.ts}-${i}`}>
              <line x1={x(i)} x2={x(i)} y1={y(c.high)} y2={y(c.low)} stroke={color} strokeWidth="1" />
              <rect
                x={x(i) - bodyW / 2}
                y={top}
                width={bodyW}
                height={Math.max(1, bottom - top)}
                fill={color}
                opacity={0.9}
              />
              <rect x={x(i) - bodyW / 2} y={yVol(c.volume)} width={bodyW} height={Math.max(1, volTop + volH - yVol(c.volume))} fill={color} opacity={0.45} />
            </g>
          );
        })}

        {/* gap markers: missing bars are shown as gaps, never filled */}
        {gaps.map((i) => (
          <g key={`gap-${i}`}>
            <line x1={x(i) - slotW / 2} x2={x(i) - slotW / 2} y1={priceTop} y2={volTop + volH} stroke="#f87171" strokeWidth="1" strokeDasharray="2 3" opacity={0.7} />
            <text x={x(i) - slotW / 2 + 3} y={priceTop + 12} fill="#f87171" fontSize="10">gap</text>
          </g>
        ))}

        {/* last price tag */}
        <text x={W - padR + 6} y={y(lastClose) + 4} fill="#dbe4f0" fontSize="12" fontWeight="600">
          {lastClose.toFixed(2)}
        </text>

        {/* volume axis */}
        <text x={padL} y={volTop - 2} fill="#5d6879" fontSize="10">volume</text>
        <text x={W - padR + 6} y={volTop + volH} fill="#5d6879" fontSize="10">{volMax.toLocaleString()}</text>

        {/* RSI subplot */}
        {showRSI && (
          <g>
            {[30, 70].map((level) => (
              <g key={level}>
                <line x1={padL} x2={W - padR} y1={yRsi(level)} y2={yRsi(level)} stroke="#2a3446" strokeWidth="1" strokeDasharray="3 3" />
                <text x={W - padR + 6} y={yRsi(level) + 3} fill="#7d8798" fontSize="10">{level}</text>
              </g>
            ))}
            <path d={linePath(rsi14, yRsi)} fill="none" stroke="#c084fc" strokeWidth="1.4" vectorEffect="non-scaling-stroke" />
            <text x={padL} y={rsiTop + rsiH + 12} fill="#5d6879" fontSize="10">RSI14</text>
          </g>
        )}
      </svg>
      <p className="hint chart-legend">
        <span className="legend-candle-up">▮</span> observed {timeframe} bars ({symbol})
        {showSMA && <> · <span style={{ color: "#f5b544" }}>— SMA10</span> <span style={{ color: "#8b94a3" }}>╌ SMA30</span></>}
        {showEMA && <> · <span style={{ color: "#4da3ff" }}>— EMA12</span> <span style={{ color: "#c084fc" }}>— EMA26</span></>}
        {showRSI && <> · RSI14 subplot</>}
        {prediction && <> · <span style={{ color: "#f5b544" }}>╌ AI prediction estimate (not observed data)</span></>}
      </p>
    </div>
  );
}
