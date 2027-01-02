import type { TradeView } from "../api/types";
import { fmtNum, fmtUsd, pnlClass } from "../api/state";

interface Props {
  trades: TradeView[];
}

export default function TradesTable({ trades }: Props) {
  const recent = [...trades].slice(-50).reverse();
  return (
    <section className="card">
      <h2>Simulated trade history ({trades.length} fills)</h2>
      {recent.length === 0 ? (
        <p className="hint">
          No trades in this run — the strategy found no signals that passed its mode gates and risk checks.
        </p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th className="num">Seq</th>
                <th>Symbol</th>
                <th>Side</th>
                <th className="num">Qty</th>
                <th className="num">Fill price</th>
                <th className="num">Notional</th>
                <th className="num">Fee</th>
                <th className="num">Realized P&amp;L</th>
              </tr>
            </thead>
            <tbody>
              {recent.map((t, i) => (
                <tr key={`${t.seq}-${t.symbol}-${i}`}>
                  <td className="num">{t.seq}</td>
                  <td className="sym">{t.symbol}</td>
                  <td>
                    <span className={`chip chip-${t.side.toLowerCase()}`}>{t.side}</span>
                  </td>
                  <td className="num">{fmtNum(t.quantity, 4)}</td>
                  <td className="num">{fmtNum(t.price, 2)}</td>
                  <td className="num">{fmtUsd(t.notional)}</td>
                  <td className="num">{fmtUsd(t.fee)}</td>
                  <td className={`num ${pnlClass(t.realized_pnl)}`}>
                    {t.side === "SELL" ? fmtUsd(t.realized_pnl) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="hint">Fills cross the spread with slippage and fees applied — flat markets lose money to costs by construction.</p>
    </section>
  );
}
