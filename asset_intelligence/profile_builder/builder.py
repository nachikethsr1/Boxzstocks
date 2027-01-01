"""Assemble the five profile documents for one asset.

Documents: profile.json (identity + provenance + knowledge summary),
statistics.json, patterns.json, research.json (chronological baseline
experiments), limitations.json. Every number is calculated from the asset's
own dataset at build time; unknown values stay null rather than invented.
"""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np

from asset_intelligence.historical_analyzer.analyzer import compute_statistics
from asset_intelligence.pattern_discovery.discovery import discover_patterns

ANALYSIS_VERSION = "1.3"
PROFILE_SCHEMA_VERSION = "1.0"
SYNTHETIC_NOTICE = (
    "All statistics, patterns and experiments in this profile were calculated "
    "from SYNTHETIC educational data. They describe the simulation generator, "
    "not any real company or index."
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _period(candles: list[dict], lo: int, hi: int) -> dict:
    seg = candles[lo:hi]
    if not seg:
        return {"start_ts": None, "end_ts": None, "bars": 0}
    return {"start_ts": int(seg[0]["ts"]), "end_ts": int(seg[-1]["ts"]), "bars": len(seg)}


def run_research_experiments(candles: list[dict], dataset_hash: str, bars_per_session: int = 78) -> dict:
    """Chronological baseline experiments (60/20/20 split) on this asset.

    Experiments: persistence forecast error, moving-average drift forecast,
    and a simple momentum-following rule — each scored on the untouched
    test segment with the same horizons. Results describe the synthetic
    generator only; negative results are recorded as findings.
    """
    closes = np.array([float(c["close"]) for c in candles], dtype=np.float64)
    n = len(candles)
    train_end = int(n * 0.6)
    val_end = int(n * 0.8)
    horizons = (12, 48, 240)  # ~1h, ~4h, ~24h in 5m bars (trading time)

    def _forecast_metrics(direction_fn) -> dict:
        per_h = {}
        for h in horizons:
            errs, hits, total = [], 0, 0
            for t in range(val_end, n - h):
                pred = direction_fn(t, h)
                actual = float(np.log(closes[t + h] / closes[t]))
                errs.append(abs(pred - actual))
                if (pred > 0) == (actual > 0) and pred != 0 and actual != 0:
                    hits += 1
                total += 1
            per_h[str(h)] = {
                "mae": float(np.mean(errs)) if errs else None,
                "directional_accuracy": float(hits / total) if total else None,
                "observations": total,
            }
        overall_mae = float(np.mean([v["mae"] for v in per_h.values() if v["mae"] is not None])) if per_h else None
        return {"per_horizon": per_h, "mean_mae": overall_mae}

    def persistence(t, h):
        return 0.0

    def moving_average(t, h):
        window = 48
        if t < window:
            return 0.0
        drift = float(np.mean(np.diff(np.log(closes[t - window + 1 : t + 1]))))
        return drift * h

    def momentum_rule(t, h):
        window = 48
        if t < window:
            return 0.0
        past = float(np.log(closes[t] / closes[t - window]))
        sigma = float(np.diff(np.log(closes[t - window + 1 : t + 1])).std())
        scale = sigma * np.sqrt(h) if sigma > 0 else 1.0
        return float(np.clip(past, -scale, scale)) * (h / window)

    experiments = []
    for exp_id, name, fn, desc in (
        ("EXP_001", "persistence_baseline", persistence, "Predict zero future return (flat price)."),
        ("EXP_002", "moving_average_drift_baseline", moving_average, "48-bar mean log-return drift extrapolated over the horizon."),
        ("EXP_003", "momentum_following_rule", momentum_rule, "45-bar… 48-bar past return, vol-clipped, scaled as the forecast."),
    ):
        metrics = _forecast_metrics(fn)
        experiments.append({
            "experiment_id": exp_id,
            "strategy_name": name,
            "hypothesis": desc,
            "dataset_hash": dataset_hash,
            "feature_configuration": "causal trailing log-returns only (<= forecast bar)",
            "training_period": _period(candles, 0, train_end),
            "validation_period": _period(candles, train_end, val_end),
            "test_period": _period(candles, val_end, n),
            "baseline_comparison": "scored against the other experiments in this profile on the identical test segment",
            "number_of_observations": metrics["per_horizon"].get("12", {}).get("observations"),
            "results": metrics,
            "uncertainty": "point metrics only; standard errors not estimated in V1.3 — treat small differences as noise",
            "limitations": [
                "Measured on synthetic data — no real-market implication.",
                "Overlapping horizons across adjacent bars; observations are not independent.",
            ],
            "experiment_timestamp": _utc_now(),
            "status": "completed_descriptive",
        })

    transformer_note = {
        "experiment_id": "EXP_004",
        "strategy_name": "stockmind_transformer_v12_reference",
        "hypothesis": "The V1.2 Transformer was evaluated under walk-forward protocol on its own fictional universe (see docs/INTELLIGENCE.md); it is not retrained per asset in V1.3.",
        "dataset_hash": None,
        "feature_configuration": "FEATURE_SCHEMA_VERSION 1 (12 causal features)",
        "training_period": None,
        "validation_period": None,
        "test_period": None,
        "baseline_comparison": "V1.2 report: Transformer MAE 0.06769 vs linear 0.06579 / persistence 0.06593 (did not beat baselines)",
        "number_of_observations": None,
        "results": {"note": "reference only — not measured on this asset's synthetic dataset"},
        "uncertainty": "see V1.2 intelligence report",
        "limitations": ["Not evaluated on this asset in V1.3; no per-asset Transformer claim is made."],
        "experiment_timestamp": _utc_now(),
        "status": "reference_only",
    }
    experiments.append(transformer_note)
    return {
        "asset_id": candles[0]["symbol"] if candles else None,
        "experiments": experiments,
        "notice": "Historical experiments on synthetic data. Never a guaranteed future result.",
    }


def build_profile_documents(
    asset_entry: dict,
    candles_5m: list[dict],
    manifest: dict,
    previous_version: int = 0,
    bars_per_session: int = 78,
) -> dict:
    """Build all five profile documents for one asset. Returns dict of docs."""
    asset_id = asset_entry["asset_id"]
    now = _utc_now()
    dataset_hash = manifest.get("dataset_hash")
    stats_by_tf = compute_statistics(candles_5m, bars_per_session=bars_per_session)
    stats_doc = {
        "asset_id": asset_id,
        "statistics_version": 1,
        "timeframes": stats_by_tf,
        "calculation_metadata": {
            "dataset_hash": dataset_hash,
            "calculated_at": now,
            "sample_count": len(candles_5m),
            "feature_schema_version": "1.0",
            "analysis_version": ANALYSIS_VERSION,
            "notice": SYNTHETIC_NOTICE,
        },
    }
    patterns = discover_patterns(candles_5m)
    patterns_doc = {
        "asset_id": asset_id,
        "patterns": patterns,
        "notice": (
            "Patterns are research candidates tested on a chronological holdout. "
            "Appearance in history is not evidence of future reliability."
        ),
    }
    research_doc = run_research_experiments(candles_5m, dataset_hash, bars_per_session)

    stats5 = stats_by_tf.get("5m", {})
    regime_dist = stats5.get("regime_distribution", {})
    top_regime = None
    if regime_dist:
        top_regime = max(regime_dist.items(), key=lambda kv: kv[1].get("fraction") or 0)
    characteristics = []
    if stats5.get("return_std") is not None:
        characteristics.append(
            f"5m log-return std {stats5['return_std']:.5f} across {stats5.get('sample_count')} bars (synthetic)."
        )
    if stats5.get("max_drawdown") is not None:
        characteristics.append(f"Worst peak-to-trough close drawdown {stats5['max_drawdown']:.2%} on the synthetic path.")
    if top_regime:
        characteristics.append(
            f"Most frequent synthetic-heuristic regime: {top_regime[0]} ({(top_regime[1].get('fraction') or 0):.1%} of sampled windows)."
        )
    behaviours = []
    trend = stats5.get("trend_statistics", {})
    if trend.get("fraction_positive_returns") is not None:
        behaviours.append(f"Positive-return bars: {trend['fraction_positive_returns']:.1%} (synthetic generator).")
    mom = stats5.get("momentum_statistics", {})
    if mom.get("autocorrelation_1lag") is not None:
        behaviours.append(f"1-bar return autocorrelation {mom['autocorrelation_1lag']:.3f}.")
    findings = [
        f"{p['name']}: status={p['status']}, holdout mean forward return "
        f"{(p['evaluation'].get('holdout_forward_return_mean') or 0):.5f} over {p['observations']['holdout_occurrences']} occurrences."
        for p in patterns
    ]
    detected = sorted(regime_dist.keys()) if regime_dist else []

    limitations = [
        {
            "category": "synthetic_data",
            "severity": "fundamental",
            "description": SYNTHETIC_NOTICE,
        },
        {
            "category": "missing_data",
            "severity": "info",
            "description": (
                f"Session gaps (overnight/weekends) are absent rows by design; "
                f"coverage is over generated sessions only ({len(candles_5m)} bars). No bars were fabricated."
            ),
        },
        {
            "category": "pattern_reliability",
            "severity": "warning",
            "description": "Patterns with status insufficient_evidence have too few holdout occurrences; no claim is made for them.",
        },
        {
            "category": "model_weakness",
            "severity": "warning",
            "description": "The V1.2 Transformer did not beat simple baselines in walk-forward evaluation (docs/INTELLIGENCE.md); per-asset Transformer skill is not claimed.",
        },
        {
            "category": "unsupported_horizons",
            "severity": "info",
            "description": "Profile statistics cover 5m/15m/1h/1d(session)/1w(session-derived) descriptively; forecasting horizons are defined in trading bars (see event_intelligence).",
        },
    ]
    insufficient = [p["name"] for p in patterns if p["status"] == "insufficient_evidence"]
    if insufficient:
        limitations.append({
            "category": "insufficient_sample_sizes",
            "severity": "warning",
            "description": f"Insufficient holdout evidence for patterns: {', '.join(insufficient)}.",
        })

    profile_doc = {
        "schema_version": PROFILE_SCHEMA_VERSION,
        "profile_id": asset_id,
        "identity": {
            "display_name": asset_entry.get("display_name"),
            "symbol": asset_entry.get("symbol"),
            "asset_type": asset_entry.get("asset_type"),
            "exchange": asset_entry.get("exchange"),
            "country": asset_entry.get("country"),
            "currency": asset_entry.get("currency"),
        },
        "provenance": {
            "data_origin": "synthetic",
            "data_quality": "simulated",
            "dataset_id": manifest.get("asset_id"),
            "dataset_hash": dataset_hash,
            "generated_at": manifest.get("generated_at"),
            "generator_version": manifest.get("generator_version", "1.3"),
        },
        "profile_metadata": {
            "profile_version": int(previous_version) + 1,
            "analysis_version": ANALYSIS_VERSION,
            "created_at": now,
            "updated_at": now,
            "status": "complete",
        },
        "historical_range": {
            "start": int(candles_5m[0]["ts"]) if candles_5m else None,
            "end": int(candles_5m[-1]["ts"]) if candles_5m else None,
            "candle_count": len(candles_5m),
            "available_timeframes": sorted(stats_by_tf.keys()),
        },
        "knowledge_summary": {
            "historical_characteristics": characteristics,
            "observed_behaviours": behaviours,
            "detected_regimes": detected,
            "research_findings": findings,
        },
        "notice": SYNTHETIC_NOTICE,
    }
    limitations_doc = {
        "asset_id": asset_id,
        "limitations": limitations,
        "insufficient_evidence": bool(insufficient),
        "notice": SYNTHETIC_NOTICE,
    }
    return {
        "profile": profile_doc,
        "statistics": stats_doc,
        "patterns": patterns_doc,
        "research": research_doc,
        "limitations": limitations_doc,
    }
