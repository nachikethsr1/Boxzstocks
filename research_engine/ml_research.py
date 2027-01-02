"""ML research comparison (V1.5 §13).

Chronological 60/20/20 evaluation with purge = horizon (no shuffling, no
leakage) comparing: persistence, ridge regression, logistic direction
classifier (numpy), and a small MLP (PyTorch CPU when available, skipped
with an explicit reason otherwise — never silently). All models predict
the log-return ``horizon`` bars ahead from causal features; classification
models also report Brier score and calibration bins.

The V1.2 Transformer regime collapse is *investigated, not hidden*: this
module includes a class-balance diagnostic, and the evaluation doc records
that the collapsed head's outputs are never reused as ground truth.
"""

from __future__ import annotations

import math

import numpy as np

from research_engine.features import FEATURE_CATALOG

# Features excluded from the default model matrix even though they are
# causal: the two raw 1-bar returns (the prediction target family) and the
# UTC-day VWAP (session semantics differ per instrument/timeframe).
_DEFAULT_EXCLUDED_FEATURES = ("log_return", "simple_return", "vwap_session")


def class_balance_report(labels: list[str]) -> dict:
    """Diagnostic used to detect one-class collapse in classifiers."""
    counts: dict[str, int] = {}
    for x in labels:
        counts[x] = counts.get(x, 0) + 1
    total = sum(counts.values()) or 1
    return {
        "counts": counts,
        "fractions": {k: v / total for k, v in counts.items()},
        "collapsed_to_single_class": len(counts) <= 1,
        "note": "A classifier predicting one class for every sample has macro-F1 ≈ 1/n_classes-ish "
                "behaviour and zero discrimination — exactly the V1.2 regime-head failure mode.",
    }


def _fit_ridge(X: np.ndarray, y: np.ndarray, lam: float = 1.0) -> tuple[np.ndarray, float]:
    xm = X.mean(axis=0)
    ym = y.mean()
    Xc = X - xm
    A = Xc.T @ Xc + lam * np.eye(X.shape[1])
    w = np.linalg.solve(A, Xc.T @ (y - ym))
    return w, float(ym - xm @ w)


def _fit_logistic(X: np.ndarray, y: np.ndarray, lr: float = 0.1, epochs: int = 300,
                  l2: float = 1e-3, seed: int = 7) -> tuple[np.ndarray, float]:
    rng = np.random.default_rng(seed)
    mu, sd = X.mean(axis=0), X.std(axis=0)
    sd = np.where(sd > 0, sd, 1.0)
    Xs = (X - mu) / sd
    w = rng.standard_normal(X.shape[1]) * 0.01
    b = 0.0
    yy = y.astype(float)
    for _ in range(epochs):
        z = Xs @ w + b
        p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        g = p - yy
        w -= lr * (Xs.T @ g / len(yy) + l2 * w)
        b -= lr * g.mean()
    return w, float(b)


def _predict_logistic(X, w, b, mu, sd):
    Xs = (X - mu) / sd
    return 1.0 / (1.0 + np.exp(-np.clip(Xs @ w + b, -30, 30)))


def _calibration_bins(y: np.ndarray, p: np.ndarray, n_bins: int = 10) -> list[dict]:
    bins = []
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    for i in range(n_bins):
        m = (p >= edges[i]) & (p <= edges[i + 1] if i == n_bins - 1 else p < edges[i + 1])
        if m.sum() == 0:
            bins.append({"bin": i, "count": 0, "mean_predicted": None, "observed_frequency": None})
        else:
            bins.append({"bin": i, "count": int(m.sum()),
                         "mean_predicted": float(p[m].mean()),
                         "observed_frequency": float(y[m].mean())})
    return bins


def compare_models(candles: list[dict], feature_payload: dict, horizon: int = 12,
                   feature_names: list[str] | None = None, seed: int = 42) -> dict:
    """Chronological comparison on one instrument. Returns per-model metrics
    on the untouched final test split + baseline-relative deltas."""
    rows = sorted(candles, key=lambda c: int(c["ts"]))
    n = len(rows)
    close = np.array([float(r["close"]) for r in rows])
    feats = feature_payload.get("features", {})
    # V1.9 D8a: the default feature set is a WHITELIST of the causal feature
    # catalog — never "whatever keys the payload happens to carry". A label,
    # regime id, or future-derived column smuggled into the payload can no
    # longer silently become a predictive feature. Explicit feature_names
    # remain the caller's responsibility but are intersected with the
    # payload (unknown names are dropped, never invented).
    if feature_names:
        names = [nm for nm in feature_names if nm in feats]
        if not names:
            return {"status": "insufficient_data",
                    "reason": "none of the requested feature_names are present in the payload",
                    "feature_names": list(feature_names)}
    else:
        names = [k for k in FEATURE_CATALOG
                 if k in feats and k not in _DEFAULT_EXCLUDED_FEATURES]
    X = []
    y = []
    keep_idx = []
    for i in range(n - horizon):
        target = math.log(close[i + horizon] / close[i])
        row = [feats[name][i] for name in names]
        if any(v is None for v in row):
            continue
        X.append(row)
        y.append(target)
        keep_idx.append(i)
    if len(X) < 300:
        return {"status": "insufficient_data",
                "reason": f"need ≥300 usable feature rows, got {len(X)}",
                "feature_names": names}
    X = np.array(X, dtype=float)
    y = np.array(y, dtype=float)
    # standardisation stats from TRAIN ONLY (no leakage)
    split1 = int(0.60 * len(X))
    split2 = int(0.80 * len(X))
    # V1.9 D8b: purge must cover BOTH the label horizon AND the features'
    # lookback. A sample at row i "contains" bars [i - lookback, i + horizon]
    # (features reach back `lookback`, the target reaches forward `horizon`
    # bars). Disjointness between train samples and later-split feature
    # windows requires the row gap between splits to exceed
    # horizon + max_lookback; purging only `horizon` rows (the previous
    # behaviour) left train-label bars inside validation/test feature
    # windows whenever lookback > horizon (e.g. momentum_50 with horizon=12).
    max_lookback = 0
    for nm in names:
        lb = FEATURE_CATALOG.get(nm, {}).get("lookback", 0)
        if isinstance(lb, int):
            max_lookback = max(max_lookback, lb)
    purge_rows = int(horizon) + int(max_lookback)
    tr = slice(0, split1 - purge_rows)
    va = slice(split1 + purge_rows, split2 - purge_rows)
    te = slice(split2 + purge_rows, None)
    if tr.stop <= 0 or va.stop - va.start <= 0 or len(X) - te.start <= 0:
        return {"status": "insufficient_data",
                "reason": (f"purge of {purge_rows} rows (horizon {horizon} + max feature "
                           f"lookback {max_lookback}) leaves an empty split on {len(X)} usable rows"),
                "feature_names": names, "purge_rows": purge_rows,
                "max_lookback_bars": max_lookback}
    mu = X[tr].mean(axis=0)
    sd = X[tr].std(axis=0)
    sd = np.where(sd > 0, sd, 1.0)
    Xtr = (X[tr] - mu) / sd
    Xva = (X[va] - mu) / sd
    Xte = (X[te] - mu) / sd
    ytr, yva, yte = y[tr], y[va], y[te]

    results: dict[str, dict] = {}

    def reg_metrics(pred):
        mae = float(np.mean(np.abs(pred - yte)))
        rmse = float(np.sqrt(np.mean((pred - yte) ** 2)))
        diracc = float(np.mean((pred > 0) == (yte > 0)))
        return {"mae": mae, "rmse": rmse, "directional_accuracy": diracc}

    # Persistence: predict 0 (no-change) — the honest null for return level.
    results["persistence_zero"] = {**reg_metrics(np.zeros_like(yte)), "kind": "baseline"}

    # Ridge regression
    w, b = _fit_ridge(Xtr, ytr, lam=1.0)
    results["ridge"] = {**reg_metrics(Xte @ w + b), "kind": "linear_regression",
                        "parameter_count": int(X.shape[1] + 1)}

    # Logistic direction classifier (_fit_logistic standardises internally
    # using train-fold statistics only)
    wl, bl = _fit_logistic(X[tr], (ytr > 0).astype(float), seed=seed)
    p_te = _predict_logistic(X[te], wl, bl, X[tr].mean(axis=0),
                             np.where(X[tr].std(axis=0) > 0, X[tr].std(axis=0), 1.0))
    ybin = (yte > 0).astype(float)
    brier = float(np.mean((p_te - ybin) ** 2))
    clim = float(np.mean((ytr > 0).astype(float)))
    clim_brier = float(np.mean((clim - ybin) ** 2))
    results["logistic_direction"] = {
        "kind": "classifier",
        "mae": None, "rmse": None,
        "directional_accuracy": float(np.mean((p_te >= 0.5) == (ybin > 0.5))),
        "brier": brier,
        "climatology_brier": clim_brier,
        "beats_climatology_brier": bool(brier < clim_brier),
        "calibration_bins": _calibration_bins(ybin, p_te),
        "parameter_count": int(X.shape[1] + 1),
    }

    # Small MLP via PyTorch (optional dependency, explicit skip reason)
    try:
        import torch

        torch.manual_seed(seed)
        d = X.shape[1]
        model = torch.nn.Sequential(
            torch.nn.Linear(d, 32), torch.nn.ReLU(),
            torch.nn.Linear(32, 1),
        )
        opt = torch.optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-4)
        xt = torch.tensor(Xtr, dtype=torch.float32)
        yt = torch.tensor(ytr, dtype=torch.float32).reshape(-1, 1)
        idx_all = torch.arange(len(xt))
        for _ in range(60):
            perm = idx_all[torch.randperm(len(xt))]
            for s in range(0, len(xt), 256):
                bidx = perm[s:s + 256]
                opt.zero_grad()
                loss = torch.nn.functional.mse_loss(model(xt[bidx]), yt[bidx])
                loss.backward()
                opt.step()
        with torch.no_grad():
            pred = model(torch.tensor(Xte, dtype=torch.float32)).numpy().ravel()
        n_params = sum(p.numel() for p in model.parameters())
        results["mlp_small"] = {**reg_metrics(pred), "kind": "mlp",
                               "parameter_count": int(n_params),
                               "architecture": f"Linear({d}→32)→ReLU→Linear(32→1)"}
    except Exception as exc:  # noqa: BLE001
        results["mlp_small"] = {"kind": "mlp", "status": "skipped",
                                "reason": f"PyTorch unavailable or failed in this environment: {exc}"}

    base = results["persistence_zero"]
    notes = []
    for name, r in results.items():
        if r.get("mae") is not None and base["mae"] is not None:
            r["mae_vs_persistence"] = r["mae"] - base["mae"]
    ridge = results.get("ridge", {})
    if ridge.get("directional_accuracy") is not None and ridge["directional_accuracy"] <= base["directional_accuracy"]:
        notes.append("Ridge directional accuracy does not exceed the persistence baseline on the untouched test split — "
                     "no superiority is claimed.")
    return {
        "status": "ok",
        "task": f"predict log-return {horizon} bars ahead from causal features",
        "horizon": horizon,
        "feature_names": names,
        "n_rows_total": int(len(X)),
        "split_counts": {"train": int(len(ytr)), "validation": int(len(yva)), "test": int(len(yte))},
        "method": "chronological 60/20/20 with purge=horizon+max_feature_lookback rows at both boundaries "
                  "(label/feature-window disjointness, V1.9 D8); features whitelisted to the causal catalog; "
                  "standardisation fit on train only; final test split never used for selection",
        "purge_rows": purge_rows,
        "max_lookback_bars": max_lookback,
        "results": results,
        "notes": notes,
        "limitations": [
            "Synthetic data: model rankings here do not transfer to real markets.",
            "Single instrument/period; no claim of general superiority for any family.",
            "The V1.2 Transformer is compared in intelligence/ (it did not beat baselines there); "
            "it is not re-run here because its regime head collapsed and reusing it would be misleading.",
        ],
    }
