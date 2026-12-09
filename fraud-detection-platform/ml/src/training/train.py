"""
Training pipeline for fraud detection model.

Dataset options:
  1. Kaggle creditcard.csv  →  place at ml/data/creditcard.csv
     Download: kaggle datasets download -d mlg-ulb/creditcard-fraud-detection
  2. Simulator-generated data from MySQL training_labels table

Usage:
  cd fraud-detection-platform
  python -m ml.src.training.train --data ml/data/creditcard.csv
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import joblib
import mlflow
import mlflow.xgboost
import numpy as np
import pandas as pd
import shap
import xgboost as xgb
from imblearn.over_sampling import SMOTE
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.preprocessing import StandardScaler

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from ml.src.features.feature_engineering import FEATURE_NAMES, build_feature_vector, RawTransaction

MLFLOW_URI = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
EXPERIMENT_NAME = "fraud-detection"
MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
MODEL_DIR.mkdir(exist_ok=True)


def load_creditcard_csv(path: str) -> pd.DataFrame:
    """
    Loads Kaggle creditcard.csv and maps columns to our feature schema.
    creditcard.csv columns: Time, V1-V28, Amount, Class
    We synthesize the extra features from available data.
    """
    df = pd.read_csv(path)
    df = df.rename(columns={"Class": "label", "Amount": "amount"})

    # Derive time-based features from 'Time' (seconds from first transaction)
    df["hour_of_day"] = (df["Time"] / 3600 % 24).astype(int)
    df["day_of_week"] = (df["Time"] / 86400 % 7).astype(int)

    # Synthesize online features (not available in static dataset)
    rng = np.random.default_rng(42)
    n = len(df)
    df["txn_count_1h"] = rng.integers(1, 20, n)
    df["txn_count_24h"] = rng.integers(1, 100, n)
    df["avg_amount_30d"] = df["amount"].rolling(30, min_periods=1).mean()
    df["distinct_countries_24h"] = rng.integers(1, 5, n)
    df["time_since_last_txn_seconds"] = rng.uniform(60, 86400, n)
    df["payment_method"] = rng.choice(["card", "bank_transfer", "wallet", "crypto"], n, p=[0.7, 0.15, 0.1, 0.05])
    df["country"] = "US"
    df["card_country"] = rng.choice(["US", "GB", "DE", "FR", None], n, p=[0.7, 0.1, 0.1, 0.05, 0.05])
    df["currency"] = "USD"

    return df


def build_features_from_df(df: pd.DataFrame) -> np.ndarray:
    rows = []
    for _, row in df.iterrows():
        txn = RawTransaction(
            amount=float(row["amount"]),
            currency=str(row.get("currency", "USD")),
            country=str(row.get("country", "US")),
            payment_method=str(row.get("payment_method", "card")),
            card_country=row.get("card_country"),
            hour_of_day=int(row.get("hour_of_day", 12)),
            day_of_week=int(row.get("day_of_week", 0)),
            txn_count_1h=int(row.get("txn_count_1h", 0)),
            txn_count_24h=int(row.get("txn_count_24h", 0)),
            avg_amount_30d=float(row.get("avg_amount_30d", 0)),
            distinct_countries_24h=int(row.get("distinct_countries_24h", 1)),
            time_since_last_txn_seconds=float(row.get("time_since_last_txn_seconds", 86400)),
        )
        rows.append(build_feature_vector(txn))
    return np.array(rows, dtype=np.float32)


def recall_at_fpr(y_true: np.ndarray, y_score: np.ndarray, target_fpr: float = 0.01) -> float:
    """Recall at 1% FPR — key business metric."""
    from sklearn.metrics import roc_curve
    fpr, tpr, _ = roc_curve(y_true, y_score)
    idx = np.searchsorted(fpr, target_fpr)
    return float(tpr[min(idx, len(tpr) - 1)])


def cost_based_threshold(
    y_true: np.ndarray,
    y_score: np.ndarray,
    cost_fn: float = 1.0,   # cost of false negative (missed fraud)
    cost_fp: float = 0.1,   # cost of false positive (blocking legit txn)
) -> float:
    """Select threshold that minimises expected cost."""
    precisions, recalls, thresholds = precision_recall_curve(y_true, y_score)
    best_cost = float("inf")
    best_thresh = 0.5
    for p, r, t in zip(precisions[:-1], recalls[:-1], thresholds):
        fn_rate = 1 - r
        fp_rate = (1 - p) * p / (p + 1e-9)
        cost = cost_fn * fn_rate + cost_fp * fp_rate
        if cost < best_cost:
            best_cost = cost
            best_thresh = float(t)
    return best_thresh


def train(data_path: str, run_name: str | None = None) -> str:
    mlflow.set_tracking_uri(MLFLOW_URI)
    mlflow.set_experiment(EXPERIMENT_NAME)

    print(f"[+] Loading data from {data_path}")
    df = load_creditcard_csv(data_path)
    print(f"    Rows: {len(df):,}  Fraud rate: {df['label'].mean():.4%}")

    X = build_features_from_df(df)
    y = df["label"].values.astype(int)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=42
    )

    # SMOTE for class imbalance on training set only
    print("[+] Applying SMOTE...")
    smote = SMOTE(random_state=42, k_neighbors=5)
    X_train_res, y_train_res = smote.fit_resample(X_train, y_train)

    scale_pos_weight = (y_train == 0).sum() / max((y_train == 1).sum(), 1)

    params = {
        "n_estimators": 500,
        "max_depth": 6,
        "learning_rate": 0.05,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "scale_pos_weight": scale_pos_weight,
        "eval_metric": "aucpr",
        "use_label_encoder": False,
        "random_state": 42,
        "n_jobs": -1,
        "tree_method": "hist",
    }

    run_name = run_name or f"xgboost-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}"

    with mlflow.start_run(run_name=run_name) as run:
        mlflow.log_params(params)
        mlflow.log_param("smote", True)
        mlflow.log_param("train_size", len(X_train_res))
        mlflow.log_param("test_size", len(X_test))
        mlflow.log_param("features", FEATURE_NAMES)

        print("[+] Training XGBoost...")
        model = xgb.XGBClassifier(**params)
        model.fit(
            X_train_res,
            y_train_res,
            eval_set=[(X_test, y_test)],
            verbose=50,
        )

        y_score = model.predict_proba(X_test)[:, 1]

        pr_auc = average_precision_score(y_test, y_score)
        roc_auc = roc_auc_score(y_test, y_score)
        recall_1fpr = recall_at_fpr(y_test, y_score, target_fpr=0.01)
        threshold = cost_based_threshold(y_test, y_score)

        y_pred = (y_score >= threshold).astype(int)
        cm = confusion_matrix(y_test, y_pred)
        tn, fp, fn, tp = cm.ravel()

        metrics = {
            "pr_auc": pr_auc,
            "roc_auc": roc_auc,
            "recall_at_1pct_fpr": recall_1fpr,
            "threshold": threshold,
            "true_positives": int(tp),
            "false_positives": int(fp),
            "true_negatives": int(tn),
            "false_negatives": int(fn),
            "precision": tp / max(tp + fp, 1),
            "recall": tp / max(tp + fn, 1),
        }
        mlflow.log_metrics(metrics)

        print(f"\n[✓] Metrics:")
        for k, v in metrics.items():
            print(f"    {k}: {v:.4f}" if isinstance(v, float) else f"    {k}: {v}")

        # SHAP feature importance
        print("[+] Computing SHAP values (sample of 500)...")
        explainer = shap.TreeExplainer(model)
        shap_sample = X_test[:500]
        shap_values = explainer.shap_values(shap_sample)
        mean_abs_shap = np.abs(shap_values).mean(axis=0)
        shap_importance = {
            FEATURE_NAMES[i]: float(mean_abs_shap[i])
            for i in range(len(FEATURE_NAMES))
        }
        shap_sorted = dict(sorted(shap_importance.items(), key=lambda x: -x[1]))
        mlflow.log_dict(shap_sorted, "shap_importance.json")
        print(f"    Top-5 SHAP features: {list(shap_sorted.keys())[:5]}")

        # Save artifacts
        model_path = MODEL_DIR / f"model_{run.info.run_id}.joblib"
        joblib.dump(model, model_path)
        mlflow.log_artifact(str(model_path), artifact_path="model")
        mlflow.xgboost.log_model(model, artifact_path="xgboost_model")

        # Save metadata for scoring service
        meta = {
            "run_id": run.info.run_id,
            "threshold": threshold,
            "features": FEATURE_NAMES,
            "pr_auc": pr_auc,
            "recall_at_1fpr": recall_1fpr,
            "model_path": str(model_path),
        }
        meta_path = MODEL_DIR / f"meta_{run.info.run_id}.json"
        meta_path.write_text(json.dumps(meta, indent=2))
        mlflow.log_artifact(str(meta_path), artifact_path="model")

        print(f"\n[✓] Run ID: {run.info.run_id}")
        print(f"    Model saved: {model_path}")
        return run.info.run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="ml/data/creditcard.csv")
    parser.add_argument("--run-name", default=None)
    args = parser.parse_args()
    train(args.data, args.run_name)
