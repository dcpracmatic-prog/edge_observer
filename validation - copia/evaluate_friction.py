"""
Validate that SWAR friction discriminates healthy vs degraded agents.
"""

from __future__ import annotations
import numpy as np
from sklearn.metrics import roc_auc_score, average_precision_score
from src.primitive_observer import BareMetalEngine
from validation.friction_dataset import build_labeled_dataset


def evaluate_discrimination(n_per_class: int = 300) -> dict:
    engine = BareMetalEngine()
    dataset = build_labeled_dataset(n_per_class)

    scores = []
    labels = []  # 1 = degraded

    for event, label in dataset:
        friction = engine.evaluate_friction(event.status_mask, event.payload_hash)
        scores.append(friction)
        labels.append(1 if label == "degraded" else 0)

    scores = np.asarray(scores, dtype=np.float64)
    labels = np.asarray(labels, dtype=np.int32)

    auc = float(roc_auc_score(labels, scores))
    ap = float(average_precision_score(labels, scores))

    healthy = scores[labels == 0]
    degraded = scores[labels == 1]
    delta = float(degraded.mean() - healthy.mean())

    print("=" * 60)
    print("SWAR Friction Discrimination Validation")
    print("=" * 60)
    print(f"Samples per class : {n_per_class}")
    print(f"AUC-ROC           : {auc:.4f}")
    print(f"Average Precision : {ap:.4f}")
    print(f"Mean healthy      : {healthy.mean():.4f} ± {healthy.std():.4f}")
    print(f"Mean degraded     : {degraded.mean():.4f} ± {degraded.std():.4f}")
    print(f"Separation (Δ)    : {delta:.4f}")
    print("-" * 60)

    ok_auc = auc >= 0.85
    ok_delta = delta >= 0.25
    if ok_auc and ok_delta:
        print("RESULT: ACCEPTABLE — metric can be used as guardrail signal.")
    else:
        print("RESULT: WEAK — redesign kernel or enrich features before production.")
        if not ok_auc:
            print("  • AUC-ROC below 0.85")
        if not ok_delta:
            print("  • Mean separation below 0.25")

    return {"auc": auc, "ap": ap, "delta": delta, "acceptable": ok_auc and ok_delta}


if __name__ == "__main__":
    evaluate_discrimination()
