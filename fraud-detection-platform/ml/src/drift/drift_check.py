"""
Drift detection using Evidently.
Compares recent production data against training reference data.

Usage:
  python -m ml.src.drift.drift_check --reference ml/data/reference.csv --current ml/data/current.csv
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pymysql
from evidently import ColumnMapping
from evidently.metric_preset import DataDriftPreset
from evidently.report import Report

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from ml.src.features.feature_engineering import FEATURE_NAMES

DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "localhost"),
    "port": int(os.getenv("MYSQL_PORT", 3306)),
    "user": os.getenv("MYSQL_USER", "fraud_user"),
    "password": os.getenv("MYSQL_PASSWORD", "fraud_pass"),
    "database": os.getenv("MYSQL_DATABASE", "fraud_detection"),
    "charset": "utf8mb4",
}


def fetch_recent_transactions(days: int = 7) -> pd.DataFrame:
    conn = pymysql.connect(**DB_CONFIG)
    query = f"""
        SELECT t.amount, t.country, t.payment_method, t.card_country,
               HOUR(t.created_at) as hour_of_day,
               DAYOFWEEK(t.created_at) - 1 as day_of_week,
               fd.fraud_score
        FROM transactions t
        LEFT JOIN fraud_decisions fd ON fd.transaction_id = t.id
        WHERE t.created_at >= DATE_SUB(NOW(), INTERVAL {days} DAY)
        LIMIT 10000
    """
    df = pd.read_sql(query, conn)
    conn.close()
    return df


def run_drift_check(
    reference_df: pd.DataFrame,
    current_df: pd.DataFrame,
    model_version: str,
) -> dict:
    # Use only numeric columns present in both
    cols = [c for c in FEATURE_NAMES if c in reference_df.columns and c in current_df.columns]
    if not cols:
        cols = list(set(reference_df.columns) & set(current_df.columns) - {"fraud_score"})

    report = Report(metrics=[DataDriftPreset()])
    report.run(
        reference_data=reference_df[cols],
        current_data=current_df[cols],
    )

    result = report.as_dict()
    drift_metrics = result["metrics"][0]["result"]
    dataset_drift = drift_metrics.get("dataset_drift", False)
    drift_score = drift_metrics.get("drift_share", 0.0)

    feature_drift = {}
    for feat_result in drift_metrics.get("drift_by_columns", {}).values():
        feature_drift[feat_result.get("column_name", "unknown")] = {
            "drift_detected": feat_result.get("drift_detected", False),
            "stattest": feat_result.get("stattest_name", ""),
            "p_value": feat_result.get("p_value", None),
        }

    return {
        "dataset_drift": dataset_drift,
        "drift_score": drift_score,
        "feature_drift": feature_drift,
        "n_samples": len(current_df),
    }


def save_drift_report(model_version: str, drift_result: dict) -> None:
    conn = pymysql.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO drift_reports
          (id, model_version, report_date, dataset_drift, drift_score, feature_drift, n_samples, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
        """,
        (
            str(uuid.uuid4()),
            model_version,
            date.today().isoformat(),
            int(drift_result["dataset_drift"]),
            float(drift_result["drift_score"]),
            json.dumps(drift_result["feature_drift"]),
            drift_result["n_samples"],
        ),
    )
    conn.commit()
    conn.close()
    print(f"[✓] Drift report saved for model version '{model_version}'")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", default="ml/data/reference.csv")
    parser.add_argument("--current", default=None, help="CSV or 'db' to fetch from MySQL")
    parser.add_argument("--model-version", default="production")
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()

    print(f"[+] Loading reference data from {args.reference}")
    reference_df = pd.read_csv(args.reference)

    if args.current == "db" or args.current is None:
        print(f"[+] Fetching last {args.days} days from MySQL...")
        current_df = fetch_recent_transactions(args.days)
    else:
        current_df = pd.read_csv(args.current)

    print(f"    Reference: {len(reference_df):,} rows  |  Current: {len(current_df):,} rows")

    result = run_drift_check(reference_df, current_df, args.model_version)
    print(f"    Dataset drift: {result['dataset_drift']}  |  Drift score: {result['drift_score']:.4f}")

    save_drift_report(args.model_version, result)


if __name__ == "__main__":
    main()
