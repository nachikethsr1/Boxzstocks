import type { SymbolView } from "../api/types";
import { fmtNum, fmtPct, pnlClass } from "../api/state";

interface Props {
  symbols: SymbolView[];
  selected: string;
  onSelect: (symbol: string) => void;
}

export default function Watchlist({ symbols, selected, onSelect }: Props) {
  return (
    <section className="card watchlist">
      <h2>Watchlist — fictional symbols</h2>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Symbol</th>
              <th className="num">Last</th>
              <th className="num">Chg%</th>
              <th className="num">RSI14</th>
              <th>Signal</th>
            </tr>
          </thead>
          <tbody>
            {symbols.map((s) => (
              <tr
                key={s.symbol}
                className={s.symbol === selected ? "selected" : ""}
                onClick={() => onSelect(s.symbol)}
              >
                <td className="sym">{s.symbol}</td>
                <td className="num">{fmtNum(s.last, 2)}</td>
                <td className={`num ${pnlClass(s.change_pct)}`}>{fmtPct(s.change_pct)}</td>
                <td className="num">{fmtNum(s.rsi14, 0)}</td>
                <td>
                  <span className={`chip chip-${s.decision.toLowerCase()}`}>{s.decision}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="hint">Click a row to chart it. Signal = C++ strategy decision at last tick.</p>
    </section>
  );
}
