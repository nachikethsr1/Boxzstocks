"""Regime classification reporting: confusion matrix + per-class P/R/F1.

Labels are the documented synthetic heuristics from
``datasets.sequence_dataset.regime_label`` — they are labelling rules over
fictional future windows, NOT verified real-world market regimes.
"""

from __future__ import annotations

import numpy as np


def confusion_matrix(y_true: np.ndarray, y_pred: np.ndarray, n_classes: int) -> list[list[int]]:
    """Rows = actual class, columns = predicted class."""
    cm = [[0] * n_classes for _ in range(n_classes)]
    for t, p in zip(np.asarray(y_true).tolist(), np.asarray(y_pred).tolist()):
        cm[int(t)][int(p)] += 1
    return cm


def classification_metrics(
    y_true: np.ndarray, y_pred: np.ndarray, labels: tuple[str, ...]
) -> dict:
    n_classes = len(labels)
    cm = confusion_matrix(y_true, y_pred, n_classes)
    per_class: dict[str, dict] = {}
    precisions, recalls, f1s = [], [], []
    for k in range(n_classes):
        tp = cm[k][k]
        fp = sum(cm[r][k] for r in range(n_classes)) - tp
        fn = sum(cm[k]) - tp
        support = sum(cm[k])
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        per_class[labels[k]] = {
            "precision": float(precision),
            "recall": float(recall),
            "f1": float(f1),
            "support": int(support),
            "predicted": int(tp + fp),
        }
        precisions.append(precision)
        recalls.append(recall)
        f1s.append(f1)
    total = sum(sum(row) for row in cm)
    correct = sum(cm[k][k] for k in range(n_classes))
    return {
        "labels": list(labels),
        "confusion_matrix": cm,
        "per_class": per_class,
        "macro_precision": float(np.mean(precisions)) if precisions else 0.0,
        "macro_recall": float(np.mean(recalls)) if recalls else 0.0,
        "macro_f1": float(np.mean(f1s)) if f1s else 0.0,
        "accuracy": float(correct / total) if total else 0.0,
        "n": int(total),
        "note": (
            "Synthetic heuristic labels on fictional data; per-class scores "
            "describe agreement with those labelling rules, not verified "
            "real-world regimes."
        ),
    }
