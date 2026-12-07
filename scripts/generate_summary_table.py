"""
scripts/generate_summary_table.py
─────────────────────────────────
Aggregates run records from results/runs/ or results/metrics.json into:
  - results/summary_table.csv
  - publication bar charts in results/
"""

import json
from pathlib import Path
import pandas as pd
import numpy as np
import sys

# Ensure src is importable
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.models import SUPPORTED_MODELS

def generate_summary():
    metrics_path = Path("results/metrics.json")
    if not metrics_path.exists():
        print("results/metrics.json not found!")
        return

    data = json.loads(metrics_path.read_text())
    runs = data.get("runs", [])
    if not runs:
        print("No runs found in metrics.json")
        return

    df_runs = pd.DataFrame(runs)

    rows = []
    # Filter strictly to SUPPORTED_MODELS (4 models: densenet121, efficientnet_b0, resnet50, vgg16)
    for m in SUPPORTED_MODELS:
        sub = df_runs[df_runs["model"] == m]
        if sub.empty:
            continue
        rand = sub[sub["split_type"] == "random"]
        pat  = sub[sub["split_type"] == "patient"]

        rand_acc = rand["test_accuracy"].mean() * 100 if len(rand) > 0 else np.nan
        rand_acc_std = rand["test_accuracy"].std() * 100 if len(rand) > 1 else 0.0

        pat_acc = pat["test_accuracy"].mean() * 100 if len(pat) > 0 else np.nan
        pat_acc_std = pat["test_accuracy"].std() * 100 if len(pat) > 1 else 0.0

        gap = rand_acc - pat_acc if not np.isnan(rand_acc) and not np.isnan(pat_acc) else np.nan
        pat_f1 = pat["test_macro_f1"].mean() if len(pat) > 0 else np.nan

        # Localization if present
        loc = data.get("localization", {}).get(m, {})
        pg = loc.get("pointing_game_hit_rate", np.nan)
        iou = loc.get("binarized_iou", np.nan)

        rows.append({
            "model": m,
            "random_acc_mean": round(rand_acc, 2),
            "random_acc_std": round(rand_acc_std, 2) if rand_acc_std > 0 else 0.0,
            "patient_acc_mean": round(pat_acc, 2),
            "patient_acc_std": round(pat_acc_std, 2) if pat_acc_std > 0 else 0.0,
            "leakage_gap_pp": round(gap, 2),
            "patient_macro_f1": round(pat_f1, 4),
            "pointing_game_hit_rate": pg,
            "binarized_iou": iou,
        })

    summary_df = pd.DataFrame(rows)
    out_csv = Path("results/summary_table.csv")
    summary_df.to_csv(out_csv, index=False)
    print(f"Summary table saved -> {out_csv}")
    print("\n" + summary_df.to_string(index=False))

if __name__ == "__main__":
    generate_summary()
