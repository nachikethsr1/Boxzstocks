/** Client-side indicator series — definitions mirror the C++ engine and
 * the Python data service (Wilder RSI, prefix SMA, seeded EMA). */

export function sma(values: number[], window: number): (number | null)[] {
  const out: (number | null)[] = [];
  let sum = 0;
  for (let i = 0; i < values.length; i++) {
    sum += values[i];
    if (i >= window) sum -= values[i - window];
    out.push(i >= window - 1 ? sum / window : null);
  }
  return out;
}

export function ema(values: number[], span: number): (number | null)[] {
  if (values.length === 0) return [];
  const alpha = 2 / (span + 1);
  const out: (number | null)[] = [];
  let acc = values[0];
  for (let i = 0; i < values.length; i++) {
    acc = i === 0 ? values[i] : alpha * values[i] + (1 - alpha) * acc;
    out.push(acc);
  }
  return out;
}

function rsiValue(avgGain: number, avgLoss: number): number {
  if (avgLoss === 0) return avgGain > 0 ? 100 : 50;
  return 100 - 100 / (1 + avgGain / avgLoss);
}

export function rsi(values: number[], period = 14): (number | null)[] {
  const out: (number | null)[] = values.map(() => null);
  if (values.length < 2) return out;
  let avgGain = 0;
  let avgLoss = 0;
  for (let i = 1; i < values.length; i++) {
    const change = values[i] - values[i - 1];
    const gain = change > 0 ? change : 0;
    const loss = change < 0 ? -change : 0;
    if (i <= period) {
      avgGain += gain / period;
      avgLoss += loss / period;
      if (i === period) out[i] = rsiValue(avgGain, avgLoss);
    } else {
      avgGain = (avgGain * (period - 1) + gain) / period;
      avgLoss = (avgLoss * (period - 1) + loss) / period;
      out[i] = rsiValue(avgGain, avgLoss);
    }
  }
  return out;
}
