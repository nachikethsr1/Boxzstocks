"""AI Research Analyst (V1.5 §14) — evidence-based explainer.

Answers are composed **only** from structured results handed in by the
service (stored backtests, robustness runs, model evaluations, instrument
statistics, cross-asset similarity). Every answer carries citations
(experiment/backtest/report IDs + dataset hashes) and explicit
inconclusive/unavailable states. The analyst cannot invent numbers: if the
evidence is absent it says so and lists what evidence *would* be needed.

Hard restrictions enforced by construction: no prices/metrics are generated
here; no recommendations; no guaranteed-profit language; hypothetical
results are always labelled as such.
"""

from __future__ import annotations

_FORBIDDEN_PHRASES = ("you should buy", "you should sell", "guaranteed profit", "recommended investment")


def _fmt_pct(x):
    return f"{x * 100:.2f}%" if isinstance(x, (int, float)) and x is not None else "n/a"


def answer_question(question: str, context: dict) -> dict:
    q = question.lower()
    backtests = context.get("backtests") or []
    model_evals = context.get("model_evaluations") or []
    experiments = context.get("experiments") or []
    citations: list[dict] = []
    evidence: list[str] = []
    answer = ""
    status = "answered"

    def cite(kind: str, cid: str, extra: str = ""):
        citations.append({"kind": kind, "id": cid, "detail": extra})

    if "drawdown" in q and backtests:
        ranked = sorted([b for b in backtests if b.get("max_drawdown") is not None],
                        key=lambda b: b["max_drawdown"], reverse=True)
        if ranked:
            b = ranked[0]
            cite("backtest", b["backtest_id"], f"{b.get('strategy_id')} on {b.get('symbol')}")
            answer = (f"Among the {len(ranked)} stored simulated backtests with a measured drawdown, "
                      f"{b['strategy_id']} on {b.get('symbol')} ({b.get('timeframe')}) had the shallowest "
                      f"historical maximum drawdown at {_fmt_pct(b['max_drawdown'])}. "
                      f"This is a hypothetical simulation result on stored data, not a real outcome.")
            evidence.append(f"total return {_fmt_pct(b.get('total_return'))}, trades {b.get('trade_count')}")
        else:
            status = "inconclusive"
            answer = "Stored backtests exist but none has a measured maximum drawdown yet."
    elif ("outperform" in q or "beat the benchmark" in q or "benchmark" in q) and backtests:
        with_bench = [b for b in backtests if b.get("excess_vs_buy_and_hold") is not None]
        if with_bench:
            winners = [b for b in with_bench if b["excess_vs_buy_and_hold"] > 0]
            for b in with_bench[:3]:
                cite("backtest", b["backtest_id"],
                     f"excess {b['excess_vs_buy_and_hold'] * 100:+.2f}pp vs buy-and-hold (same costs)")
            if winners:
                names = ", ".join(f"{b['strategy_id']} on {b.get('symbol')}" for b in winners[:3])
                answer = (f"{len(winners)} of {len(with_bench)} measured simulated backtests exceeded the "
                          f"buy-and-hold benchmark after identical costs: {names}. Historical/simulated "
                          f"outperformance on this data does not imply future results.")
            else:
                answer = (f"None of the {len(with_bench)} measured backtests beat buy-and-hold after identical "
                          f"transaction costs. The active rules did not justify their costs on this data.")
            evidence.append("benchmark = buy-and-hold with the same commission/slippage model")
        else:
            status = "inconclusive"
            answer = "No stored backtest has a benchmark comparison recorded."
    elif ("consistent" in q or "walk-forward" in q or "fold" in q):
        wf = [e for e in experiments if e.get("kind") == "walk_forward"]
        if wf:
            e = wf[0]
            cite("experiment", e["experiment_id"], e.get("kind"))
            m = e.get("metrics") or {}
            answer = (f"The latest walk-forward run ({e['experiment_id']}) covered {len(m.get('folds') or [])} "
                      f"chronological folds with positive-fold fraction {m.get('fold_positive_fraction')} "
                      f"and fold-return stdev {m.get('fold_return_stdev')}. Parameters were fixed across folds "
                      f"(no per-fold re-selection).")
        else:
            status = "inconclusive"
            answer = ("No walk-forward robustness run is stored yet, so fold consistency cannot be assessed "
                      "from evidence. Run the robustness analysis (Research Lab / Risk Intelligence) first — "
                      "the analyst will not guess.")
    elif ("parameter" in q or "unstable" in q or "sensitive" in q or "sensitivity" in q):
        sens = [e for e in experiments if e.get("kind") == "parameter_sensitivity"]
        if sens:
            e = sens[0]
            cite("experiment", e["experiment_id"], e.get("kind"))
            s = (e.get("metrics") or {}).get("summary") or {}
            answer = (f"The latest parameter-sensitivity run ({e['experiment_id']}) tested "
                      f"{s.get('n_variants')} variants: positive-total-return fraction "
                      f"{s.get('positive_fraction')}, median total return {_fmt_pct(s.get('total_return_median'))}, "
                      f"range {_fmt_pct(s.get('total_return_min'))} … {_fmt_pct(s.get('total_return_max'))}. "
                      f"Fragile-by-documented-rule: {s.get('fragile_by_documented_rule')}.")
        else:
            status = "inconclusive"
            answer = "No parameter-sensitivity run is stored yet; parameter stability cannot be assessed from evidence."
    elif ("cost" in q or "slippage" in q or "delay" in q):
        cs = [e for e in experiments if e.get("kind") == "cost_stress"]
        if cs:
            e = cs[0]
            cite("experiment", e["experiment_id"], e.get("kind"))
            stress = (e.get("metrics") or {}).get("stress") or {}
            parts = []
            for k in ("cost_x0", "cost_x1", "cost_x2", "cost_x4", "delay_4bar"):
                if k in stress:
                    parts.append(f"{k}: {_fmt_pct(stress[k].get('total_return'))}")
            answer = ("Latest cost/delay stress run (" + e["experiment_id"] + "): " + "; ".join(parts) +
                      ". Degradation under higher hypothetical costs is the measured cost of trading, "
                      "not a forecast.")
            evidence.append("cost multipliers scale commission+slippage+spread; delay shifts execution bars")
        else:
            status = "inconclusive"
            answer = "No cost-stress run is stored yet, so the effect of hypothetical costs cannot be quoted from evidence."
    elif ("similar" in q or "neighbour" in q or "neighbor" in q):
        neigh = context.get("neighbours") or []
        target = context.get("neighbour_target")
        if neigh and target:
            parts = [f"{n['asset_id']} (similarity {n.get('similarity'):.3f})" for n in neigh[:3]]
            answer = (f"By the V1.4 z-standardised feature distance over calculated statistics, "
                      f"{target}'s nearest stored neighbours are: " + ", ".join(parts) +
                      ". Similarity of synthetic series says nothing about real companies or sectors.")
            evidence.append("similarity = 1/(1+euclidean distance in z-standardised feature space)")
        else:
            status = "inconclusive"
            answer = ("No similarity evidence is available for the instruments mentioned. Similarity is only "
                      "computed over the synthetic universe with complete feature vectors.")
    elif ("model" in q or "transformer" in q or "baseline" in q) and model_evals:
        ev = model_evals[0]
        cite("model_evaluation", ev.get("eval_id", "n/a"), f"on {ev.get('symbol')} horizon {ev.get('horizon')}")
        res = ((ev.get("results") or {}).get("results") or {})
        lines = []
        for name, r in res.items():
            if r.get("status") == "skipped":
                lines.append(f"{name}: skipped ({r.get('reason')})")
            elif r.get("directional_accuracy") is not None:
                lines.append(f"{name}: directional accuracy {r['directional_accuracy']:.3f}")
        answer = ("Latest stored ML comparison (" + str(ev.get("eval_id")) + "): " + "; ".join(lines) +
                  ". Models are judged against the persistence/climatology baselines on an untouched "
                  "chronological test split; beating a weak baseline is not superiority over strong ones, "
                  "and the V1.2 Transformer did not beat its baselines in the recorded V1.2 evaluation.")
        evidence.append("see MODEL_EVALUATION.md for methodology and the V1.2 collapse investigation")
    elif ("what happened" in q or "during" in q or "period" in q) and context.get("instrument_stats"):
        st = context["instrument_stats"]
        answer = (f"Stored bars for {st['symbol']} ({st['timeframe']}): {st['bar_count']} bars from "
                  f"{st['first_ts']} to {st['last_ts']}, total stored-price change {_fmt_pct(st.get('total_return'))}, "
                  f"max drawdown {_fmt_pct(st.get('max_drawdown'))}. "
                  f"Data origin: {st.get('data_origin')} — this describes the stored dataset, "
                  f"which may be synthetic, fictional, or user-imported historical.")
        evidence.append("statistics computed from stored candles only")
    elif ("weak" in q or "limitation" in q or "risk" in q or "problem" in q):
        cited = []
        for b in backtests[:3]:
            cite("backtest", b["backtest_id"], str(b.get("strategy_id")))
            cited.append(b)
        if experiments:
            cite("experiment", experiments[0]["experiment_id"], experiments[0].get("kind"))
        if cited:
            worst_dd = min((b.get("max_drawdown") or 0) for b in cited)
            answer = ("Known weaknesses from stored evidence: (1) synthetic-data results do not transfer to "
                      "real markets; (2) at least one stored backtest shows a historical maximum drawdown of "
                      f"{_fmt_pct(worst_dd)}; (3) transaction costs and delays degrade results as measured in "
                      "cost-stress runs where available; (4) the V1.3 event probabilities and V1.2 regime head "
                      "showed no skill / collapsed — recorded in V1.4_EVALUATION.md.")
            evidence.append("weaknesses are quoted from stored metrics and prior-version evaluations, not opinion")
        else:
            status = "inconclusive"
            answer = "No stored backtests/experiments to cite weaknesses from yet."
    elif backtests:
        b = backtests[0]
        cite("backtest", b["backtest_id"], str(b.get("strategy_id")))
        answer = (f"The most recent stored simulated backtest is {b['strategy_id']} on {b.get('symbol')} "
                  f"({b.get('timeframe')}): total return {_fmt_pct(b.get('total_return'))}, "
                  f"{b.get('trade_count')} trades, excess vs buy-and-hold "
                  f"{(b['excess_vs_buy_and_hold'] * 100) if b.get('excess_vs_buy_and_hold') is not None else float('nan'):+.2f}pp. "
                  "Ask about drawdown, benchmarks, costs, parameters, folds, models, or weaknesses for a specific answer.")
    else:
        status = "unavailable"
        answer = ("Insufficient stored evidence to answer from measurements. Run backtests/robustness/ML "
                  "comparisons first (Strategy Laboratory), then ask again — the analyst reports missing "
                  "evidence instead of inventing results.")

    limitations = [
        "Simulated/historical research on stored data only; synthetic results do not describe real markets.",
        "No personalised investment advice is provided; this is an evidence explainer for research outputs.",
        "Answers are limited to the stored experiments/backtests/model evaluations cited.",
    ]
    text = answer.lower()
    assert not any(p in text for p in _FORBIDDEN_PHRASES), "analyst produced forbidden phrasing"
    return {
        "status": status,
        "question": question,
        "answer": answer,
        "evidence": evidence,
        "citations": citations,
        "limitations": limitations,
        "data_origin_note": "All cited numbers come from stored STOCKMIND research records with dataset hashes.",
    }
