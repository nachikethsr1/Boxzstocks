# REST API Reference — V1.5 `/api/v15/*`

Base: `python3 -m data.rest_api` on :8787 (dev dashboard proxies `/api`).
All responses JSON; failures are `{"error": "..."}` with HTTP 400/404/500.
GETs are read-only. POSTs run **simulations/research only** — there is no
trading endpoint of any kind.

## GET

| Route | Purpose |
| --- | --- |
| `/api/v15/overview` | dashboard summary: instruments, providers, recent backtests/experiments, quality warnings, model evals |
| `/api/v15/system` | system status, table counts, provider licensing, boundaries, security checklist |
| `/api/v15/providers` | provider capability registry |
| `/api/v15/instruments` | instrument registry with stored availability |
| `/api/v15/instruments/<id>` | one instrument profile |
| `/api/v15/instruments/<id>/availability` | per-timeframe bar counts/ranges |
| `/api/v15/candles?symbol=&timeframe=5m&limit=1000&start_ts=&end_ts=` | stored candles (limit ≤5000) |
| `/api/v15/features?symbol=&timeframe=&names=rsi_14,macd&limit=` | causal feature series + catalog docs |
| `/api/v15/quality?symbol=&timeframe=` | data-quality report (also stored) |
| `/api/v15/strategies` / `/api/v15/strategies/<id>` | strategy library + metadata |
| `/api/v15/backtests?strategy_id=&symbol=&limit=` | stored backtest summaries |
| `/api/v15/backtests/<id>` | full stored backtest (result + metrics + config) |
| `/api/v15/backtests/<id>/risk` | risk report for a backtest |
| `/api/v15/backtests/<id>/portfolio` | simulated virtual portfolio summary |
| `/api/v15/backtests/compare?ids=<id>,<id>` | side-by-side comparison (check dataset hashes) |
| `/api/v15/experiments?limit=` · `/api/v15/experiments/<id>` | append-only experiment runs |
| `/api/v15/model-evaluations?limit=` | ML comparison records |
| `/api/v15/reports/<id>` | persisted analyst report |

## POST (simulation/research actions)

| Route | Body |
| --- | --- |
| `/api/v15/backtests/run` | `{symbol, timeframe, strategy_id, params, config}` → deterministic backtest (idempotent) |
| `/api/v15/robustness/run` | `{symbol, timeframe, strategy_id, params, config}` → sensitivity + cost stress + walk-forward folds (stored as 3 experiments) |
| `/api/v15/ml/run` | `{symbol, timeframe, horizon}` → model comparison (stored) |
| `/api/v15/analyst/ask` | `{question, timeframe}` → evidence-based answer + persisted report |
| `/api/v15/imports/csv` | `{path, timeframe, symbol?}` → local CSV import job (user-licensed files only) |

Symbol resolution accepts stored IDs (`SYNTH_NVDA`) or bare tickers (`NVDA`)
when a stored mapping exists; unknown symbols return a structured error
listing availability. Previous surfaces (`/api/*`, `/api/v13/*`,
`/api/v14/*`) are unchanged.
