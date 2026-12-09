"""
SHAP explanation: returns top-5 feature contributions for a single prediction.
Called by the scoring service after model inference.
"""
from __future__ import annotations

import numpy as np
import shap

from ml.src.features.feature_engineering import FEATURE_NAMES


def get_top5_reasons(
    model,
    feature_vector: list[float],
    n: int = 5,
) -> list[dict]:
    """
    Returns top-N SHAP contributions as a list of dicts:
    [{"feature": "amount", "value": 150.0, "contribution": 0.32}, ...]
    """
    explainer = shap.TreeExplainer(model)
    X = np.array([feature_vector], dtype=np.float32)
    shap_values = explainer.shap_values(X)[0]  # shape: (n_features,)

    contributions = [
        {
            "feature": FEATURE_NAMES[i],
            "value": float(feature_vector[i]),
            "contribution": float(shap_values[i]),
        }
        for i in range(len(FEATURE_NAMES))
    ]
    # Sort by absolute contribution descending
    contributions.sort(key=lambda x: abs(x["contribution"]), reverse=True)
    return contributions[:n]
