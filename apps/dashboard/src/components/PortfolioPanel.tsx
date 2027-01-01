import type { SimulationState } from "../api/types";
import { fmtNum, fmtPct, fmtUsd, pnlClass } from "../api/state";

interface Props {
  state: SimulationState;
}

export default function PortfolioPanel({ state }: Props) {
  const { positions, risk, stats } = state;
  return (
    <section className="card">
      <h2>Portfolio &amp; risk</h2>
      <dl className="kv">
        <div>
          <dt>Realized P&amp;L</dt>
          <dd className={pnlClass(state.realized_pnl)}>{fmtUsd(state.realized_pnl)}</dd>
        </div>
        <div>
          <dt>Unrealized P&amp;L</dt>
          <dd className={pnlClass(state.unrealized_pnl)}>{fmtUsd(state.unrealized_pnl)}</dd>
        </div>
        <div>
          <dt>Total fees paid</dt>
          <dd>{fmtUsd(state.total_fees)}</dd>
        </div>
        <div>
          <dt>Session loss</dt>
          <dd className={risk.session_loss_fraction > 0 ? "neg" : ""}>
            {(risk.session_loss_fraction * 100).toFixed(2)}% / {(risk.session_max_loss_fraction * 100).toFixed(0)}% limit
          </dd>
        </div>
        <div>
          <dt>Orders filled / rejected</dt>
          <dd>
            {stats.orders_filled} / {stats.orders_rejected}
            {stats.rejected_by_risk ? ` (${stats.rejected_by_risk} by risk)` : ""}
          </dd>
        </div>
        <div>
          <dt>Profit factor (closed)</dt>
          <dd>{stats.closed_sales ? fmtNum(stats.profit_factor, 2) : "—"}</dd>
        </div>
        <div>
          <dt>PRIME adaptation ×</dt>
          <dd>
            {fmtNum(risk.adaptation_factor, 2)} ({risk.closed_trade_samples} closed, win rate{" "}
            {(risk.closed_win_rate * 100).toFixed(0)}%)
          </dd>
        </div>
        <div>
          <dt>Risk halt</dt>
          <dd className={risk.halted ? "neg" : "pos"}>
            {risk.halted ? `HALTED — ${risk.halt_reason}` : "armed"}
          </dd>
        </div>
      </dl>

      <h3>Open simulated positions</h3>
      {positions.length === 0 ? (
        <p className="hint">Flat — no open positions. The engine only trades on confirmed signals.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Symbol</th>
                <th className="num">Qty</th>
                <th className="num">Avg cost</th>
                <th className="num">Last</th>
                <th className="num">Value</th>
                <th className="num">Unrealized</th>
              </tr>
            </thead>
            <tbody>
              {positions.map((p) => (
                <tr key={p.symbol}>
                  <td className="sym">{p.symbol}</td>
                  <td className="num">{fmtNum(p.quantity, 4)}</td>
                  <td className="num">{fmtNum(p.avg_cost, 2)}</td>
                  <td className="num">{fmtNum(p.last_price, 2)}</td>
                  <td className="num">{fmtUsd(p.market_value)}</td>
                  <td className={`num ${pnlClass(p.unrealized_pnl)}`}>{fmtUsd(p.unrealized_pnl)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="hint">
        Session P&amp;L vs initial cash:{" "}
        <span className={pnlClass(state.equity - state.initial_cash)}>
          {fmtPct(((state.equity - state.initial_cash) / state.initial_cash) * 100)}
        </span>{" "}
        — simulated on fictional data.
      </p>
    </section>
  );
}
