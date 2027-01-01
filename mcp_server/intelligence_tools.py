"""Intelligence MCP tools (V1.2): model info, predictions, evaluation,
version comparison, uncertainty and regime reports — all structured JSON
over the shared model registry / evaluation backend.

Heavy imports (torch) are lazy so the market-data tools stay available
even where only the lightweight data stack is installed. Expected
failures (unknown model, missing checkpoint, empty registry) return
``{"error": ...}`` payloads.
"""

from __future__ import annotations

import os

from intelligence.registry import ModelRegistry


class IntelligenceTools:
    def __init__(self, registry: ModelRegistry) -> None:
        self.registry = registry
        self._predictor_cache: dict[str, object] = {}
        self._evaluation_cache: dict[str, dict] = {}

    # -- helpers -----------------------------------------------------------

    def _guard(self, fn):
        try:
            return fn()
        except (ValueError, FileNotFoundError, KeyError) as exc:
            return {"error": str(exc)}

    def _entry(self, model_id: str | None) -> dict:
        entry = self.registry.get(model_id) if model_id else self.registry.latest()
        if entry is None:
            if model_id:
                raise ValueError(f"unknown model id {model_id!r}; call get_model_info to list versions")
            raise ValueError("model registry is empty; train and register a model first")
        return entry

    def _predictor(self, entry: dict):
        model_id = entry.get("model_id")
        if model_id in self._predictor_cache:
            return self._predictor_cache[model_id]
        from intelligence.inference.predict import load_torch_predictor

        path = self.registry.resolve_checkpoint(entry)
        if not os.path.isfile(path):
            raise FileNotFoundError(
                f"checkpoint for {model_id} not found at {path} "
                "(registry metadata exists, but the artifact was not saved or was pruned)"
            )
        predictor, _payload = load_torch_predictor(path)
        self._predictor_cache[model_id] = predictor
        return predictor

    def _computed_evaluation(self, entry: dict) -> dict:
        """Uncertainty + regime reports computed on the entry's dataset test split."""
        model_id = entry.get("model_id")
        if model_id in self._evaluation_cache:
            return self._evaluation_cache[model_id]
        import torch

        from intelligence.architecture.model import REGIME_CLASSES
        from intelligence.datasets.fictional import generate_universe
        from intelligence.datasets.sequence_dataset import build_symbol_splits
        from intelligence.evaluation.calibration import uncertainty_report
        from intelligence.evaluation.regime_metrics import classification_metrics
        from intelligence.evaluation.reports import collect_model_outputs

        predictor = self._predictor(entry)
        config = predictor.config
        n_bars = int(entry.get("training_config", {}).get("n_bars_per_symbol", 1500))
        bars = generate_universe(seed=int(entry.get("seed", 42)), n_bars=n_bars)
        splits = build_symbol_splits(bars, seq_len=config.seq_len, horizons=config.horizons)
        out = collect_model_outputs(predictor.model, splits["test"], torch.device("cpu"))
        labels = REGIME_CLASSES[: config.num_regimes]
        result = {
            "uncertainty": uncertainty_report(
                out["y_returns"], out["mu"], out["logvar"], config.horizons
            ),
            "regime": classification_metrics(out["y_regime"], out["regime_pred"], labels),
            "computed_on": f"fictional test split of {entry.get('dataset_id')}",
        }
        self._evaluation_cache[model_id] = result
        return result

    def _stored_or_computed(self, entry: dict, key: str) -> dict:
        stored = entry.get("evaluation", {}).get(key)
        if isinstance(stored, dict) and stored:
            return {**stored, "source": "stored evaluation at registration time"}
        computed = self._computed_evaluation(entry)
        return {**computed[key], "source": computed.get("computed_on", "recomputed")}

    # -- tools ---------------------------------------------------------------

    def get_model_info(self, model_id: str | None = None) -> dict:
        """Latest (or specified) model version metadata + available versions."""
        def _run():
            entry = self._entry(model_id)
            slim = self.registry.slim(entry)
            return {
                "model": slim,
                "available_versions": [e.get("model_id") for e in self.registry.list_models()],
                "checkpoint_available": os.path.isfile(self.registry.resolve_checkpoint(entry)),
            }
        return self._guard(_run)

    def get_prediction_report(
        self, symbol: str | None = None, model_id: str | None = None
    ) -> dict:
        """Current model predictions (fictional bars) for one/all symbols."""
        def _run():
            from intelligence.datasets.fictional import generate_universe

            entry = self._entry(model_id)
            predictor = self._predictor(entry)
            n_bars = int(entry.get("training_config", {}).get("n_bars_per_symbol", 1500))
            bars = generate_universe(seed=int(entry.get("seed", 42)), n_bars=n_bars)
            symbols = [symbol] if symbol else sorted(bars.keys())
            predictions = [predictor.predict(sym, bars[sym]) for sym in symbols if sym in bars]
            if symbol and not predictions:
                raise ValueError(f"unknown symbol {symbol!r} for this dataset")
            return {
                "model_id": entry.get("model_id"),
                "model_version": entry.get("model_version"),
                "parameters": entry.get("parameters"),
                "dataset_id": entry.get("dataset_id"),
                "backend": predictor.backend_name,
                "predictions": predictions,
                "note": "Estimates on fictional data under uncertainty — not certainties.",
            }
        return self._guard(_run)

    def get_evaluation_metrics(
        self, model_id: str | None = None, section: str = "all"
    ) -> dict:
        """Stored validation/test metrics (walk-forward aggregates when present)."""
        def _run():
            if section not in ("all", "validation", "test"):
                raise ValueError("section must be all|validation|test")
            entry = self._entry(model_id)
            payload: dict = {"model_id": entry.get("model_id"), "model_version": entry.get("model_version")}
            if section in ("all", "validation"):
                payload["validation_metrics"] = entry.get("validation_metrics", {})
            if section in ("all", "test"):
                payload["test_metrics"] = entry.get("test_metrics", {})
            evaluation = entry.get("evaluation", {})
            if evaluation.get("baselines_aggregate"):
                payload["baselines_aggregate"] = evaluation["baselines_aggregate"]
            return payload
        return self._guard(_run)

    def compare_model_versions(self, model_ids: list[str] | None = None) -> dict:
        """Side-by-side comparison of registered model versions."""
        return self._guard(lambda: self.registry.compare(model_ids))

    def get_uncertainty_report(self, model_id: str | None = None) -> dict:
        """Gaussian calibration: coverage vs nominal, widths, error-vs-sigma."""
        def _run():
            entry = self._entry(model_id)
            report = self._stored_or_computed(entry, "uncertainty")
            return {"model_id": entry.get("model_id"), **report}
        return self._guard(_run)

    def get_regime_analysis(self, model_id: str | None = None) -> dict:
        """Confusion matrix + per-class precision/recall/F1 (synthetic labels)."""
        def _run():
            entry = self._entry(model_id)
            report = self._stored_or_computed(entry, "regime")
            return {"model_id": entry.get("model_id"), **report}
        return self._guard(_run)
