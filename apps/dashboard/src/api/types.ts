/** Mirrors data/schemas/state.schema.json (engine snapshot v1). */

export interface PositionView {
  symbol: string;
  quantity: number;
  avg_cost: number;
  last_price: number;
  market_value: number;
  unrealized_pnl: number;
}

export interface TradeView {
  seq: number;
  ts: number;
  symbol: string;
  side: "BUY" | "SELL";
  quantity: number;
  price: number;
  fee: number;
  notional: number;
  realized_pnl: number;
}

export interface SymbolView {
  symbol: string;
  last: number;
  bid: number;
  ask: number;
  change_pct: number;
  ticks: number;
  sma_fast: number;
  sma_slow: number;
  ema_fast: number;
  ema_slow: number;
  rsi14: number;
  volatility: number;
  momentum: number;
  volume_ratio: number;
  last_volume: number;
  decision: "BUY" | "SELL" | "HOLD";
  decision_reason: string;
  score: number;
}

export interface PredictionView {
  symbol: string;
  expected_returns: number[];
  volatility: number;
  regime: string;
  signal: string;
  confidence: number;
  uncertainty: number;
}

export interface SimulationState {
  schema_version: number;
  generated_by: string;
  mode: "LOW" | "BALANCED" | "HIGH" | "PRIME";
  prediction_provider: string;
  model?: { name: string; parameters: number };
  initial_cash: number;
  ticks_processed: number;
  cash: number;
  equity: number;
  realized_pnl: number;
  unrealized_pnl: number;
  total_fees: number;
  positions: PositionView[];
  trades: TradeView[];
  symbols: SymbolView[];
  series: Record<string, number[]>;
  risk: {
    halted: boolean;
    halt_reason: string;
    session_loss_fraction: number;
    session_max_loss_fraction: number;
    max_position_value_fraction: number;
    max_positions: number;
    adaptation_factor: number;
    closed_trade_samples: number;
    closed_win_rate: number;
  };
  stats: {
    orders_attempted: number;
    orders_filled: number;
    orders_rejected: number;
    rejected_by_risk: number;
    closed_sales: number;
    gross_profit: number;
    gross_loss: number;
    profit_factor: number;
  };
  predictions: PredictionView[];
}

export type LoadResult =
  | { status: "ok"; state: SimulationState }
  | { status: "missing"; message: string }
  | { status: "invalid"; message: string };
