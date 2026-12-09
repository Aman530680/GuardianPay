"""
Retraining script: pulls training_labels from MySQL, retrains, compares with
production model, registers as 'staging' in MLflow and MySQL model_versions.

Usage:
  python -m ml.src.training.retrain
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

import joblib
import mlflow
import numpy as np
import pandas as pd
import pymysql
import xgboost as xgb
from imblearn.over_sampling import SMOTE
from sklearn.metrics import average_precision_score
from sklearn.model_selection import train_test_split

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from ml.src.features.feature_engineering import FEATURE_NAMES, build_feature_vector, RawTransaction
from ml.src.training.train import (
    build_features_from_df,
    cost_based_threshold,
    recall_at_fpr,
)

MLFLOW_URI = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
MODEL_DIR.mkdir(exist_ok=True)

DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "localhost"),
    "port": int(os.getenv("MYSQL_PORT", 3306)),
    "user": os.getenv("MYSQL_USER", "fraud_user"),
    "password": os.getenv("MYSQL_PASSWORD", "fraud_pass"),
    "database": os.getenv("MYSQL_DATABASE", "fraud_detection"),
    "charset": "utf8mb4",
}


def fetch_training_data() -> pd.DataFrame:
    conn = pymysql.connect(**DB_CONFIG)
    query = """
        SELECT
            t.amount, t.currency, t.country, t.payment_method,
            t.card_country, t.created_at,
            tl.label
        FROM training_labels tl
        JOIN transactions t ON t.id = tl.transaction_id
        WHERE tl.source IN ('analyst', 'simulator')
    """
    df = pd.read_sql(query, conn)
    conn.close()

    df["label"] = (df["label"] == "fraud").astype(int)
    df["hour_of_day"] = pd.to_datetime(df["created_at"]).dt.hour
    df["day_of_week"] = pd.to_datetime(df["created_at"]).dt.dayofweek
    df["txn_count_1h"] = 5
    df["txn_count_24h"] = 20
    df["avg_amount_30d"] = df["amount"].mean()
    df["distinct_countries_24h"] = 1
    df["time_since_last_txn_seconds"] = 3600.0
    return df


def get_production_pr_auc() -> float:
    conn = pymysql.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute(
        "SELECT pr_auc FROM model_versions WHERE stage='production' ORDER BY created_at DESC LIMIT 1"
    )
    row = cur.fetchone()
    conn.close()
    return float(row[0]) if row and row[0] else 0.0


def register_model_version(
    run_id: str,
    version: str,
    pr_auc: float,
    recall_1fpr: float,
    threshold: float,
    artifact_path: str,
    metrics: dict,
) -> None:
    conn = pymysql.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO model_versions
          (id, version, mlflow_run_id, artifact_path, stage, traffic_pct,
           pr_auc, recall_at_1fpr, threshold, metrics, created_at, updated_at)
        VALUES (%s,%s,%s,%s,'staging',0,%s,%s,%s,%s,NOW(),NOW())
        ON DUPLICATE KEY UPDATE
          mlflow_run_id=VALUES(mlflow_run_id),
          pr_auc=VALUES(pr_auc),
          recall_at_1fpr=VALUES(recall_at_1fpr),
          threshold=VALUES(threshold),
          metrics=VALUES(metrics),
          updated_at=NOW()
        """,
        (
            str(uuid.uuid4()), version, run_id, artifact_path,
            pr_auc, recall_1fpr, threshold, json.dumps(metrics),
        ),
    )
    conn.commit()
    conn.close()


def retrain():
    mlflow.set_tracking_uri(MLFLOW_URI)
    mlflow.set_experiment("fraud-detection-retrain")

    print("[+] Fetching training labels from MySQL...")
    df = fetch_training_data()
    if len(df) < 100:
        print(f"[!] Only {len(df)} labeled samples — skipping retrain (need ≥100)")
        return

    print(f"    Samples: {len(df):,}  Fraud rate: {df['label'].mean():.4%}")

    X = build_features_from_df(df)
    y = df["label"].values.astype(int)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=42
    )

    if (y_train == 1).sum() >= 6:
        smote = SMOTE(random_state=42, k_neighbors=min(5, (y_train == 1).sum() - 1))
        X_train, y_train = smote.fit_resample(X_train, y_train)

    run_name = f"retrain-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}"
    with mlflow.start_run(run_name=run_name) as run:
        model = xgb.XGBClassifier(
            n_estimators=300,
            max_depth=5,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            n_jobs=-1,
            tree_method="hist",
        )
        model.fit(X_train, y_train, eval_set=[(X_test, y_test)], verbose=False)

        y_score = model.predict_proba(X_test)[:, 1]
        pr_auc = average_precision_score(y_test, y_score)
        recall_1fpr = recall_at_fpr(y_test, y_score)
        threshold = cost_based_threshold(y_test, y_score)

        metrics = {
            "pr_auc": pr_auc,
            "recall_at_1fpr": recall_1fpr,
            "threshold": threshold,
            "n_train": len(X_train),
            "n_test": len(X_test),
        }
        mlflow.log_metrics(metrics)

        prod_pr_auc = get_production_pr_auc()
        print(f"    New PR-AUC: {pr_auc:.4f}  |  Production PR-AUC: {prod_pr_auc:.4f}")

        if pr_auc < prod_pr_auc * 0.95:
            print("[!] New model is >5% worse than production — not registering")
            return

        version = f"v{datetime.utcnow().strftime('%Y%m%d%H%M%S')}"
        model_path = MODEL_DIR / f"model_{run.info.run_id}.joblib"
        joblib.dump(model, model_path)
        mlflow.xgboost.log_model(model, artifact_path="xgboost_model")

        register_model_version(
            run_id=run.info.run_id,
            version=version,
            pr_auc=pr_auc,
            recall_1fpr=recall_1fpr,
            threshold=threshold,
            artifact_path=str(model_path),
            metrics=metrics,
        )
        print(f"[✓] Registered model version '{version}' as staging")


if __name__ == "__main__":
    retrain()
