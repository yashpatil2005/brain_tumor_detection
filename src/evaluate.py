"""
src/evaluate.py
───────────────
Full evaluation suite: accuracy, macro F1, per-class recall,
confusion matrix, one-vs-rest ROC-AUC.
Saves everything to results/metrics.json and PNG plots.

CLI usage:
  python src/evaluate.py --split random  --seed 42 --model results/model_random_seed42.pth
  python src/evaluate.py --split patient --seed 42 --model results/model_patient_seed42.pth
"""

import argparse
import json
import logging
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")   # non-interactive backend (works on Colab + headless)
import matplotlib.pyplot as plt
import numpy as np
import torch
import yaml
from sklearn.metrics import (
    accuracy_score, classification_report, confusion_matrix,
    f1_score, recall_score, roc_auc_score, roc_curve,
)
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.data import build_dataframe, get_random_split, get_patient_split, get_loaders
from src.model import load_model

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s",
                    datefmt="%H:%M:%S")

CLASS_NAMES = ["meningioma", "glioma", "pituitary"]


# ── Inference ─────────────────────────────────────────────────────────────────

@torch.no_grad()
def run_inference(model, loader, device) -> tuple:
    """
    Run model over the entire loader.
    Returns (all_labels, all_preds, all_probs) as numpy arrays.
    """
    model.eval()
    all_labels, all_preds, all_probs = [], [], []

    for batch in tqdm(loader, desc="Evaluating"):
        images, labels = batch[0].to(device), batch[1]
        logits = model(images)
        probs = torch.softmax(logits, dim=1).cpu().numpy()
        preds = logits.argmax(dim=1).cpu().numpy()

        all_labels.extend(labels.numpy())
        all_preds.extend(preds)
        all_probs.extend(probs)

    return (
        np.array(all_labels),
        np.array(all_preds),
        np.array(all_probs),
    )


# ── Metric computation ────────────────────────────────────────────────────────

def compute_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_prob: np.ndarray,
    split_type: str,
    seed: int,
) -> dict:
    """Compute and return all metrics as a serialisable dict."""
    acc = accuracy_score(y_true, y_pred)
    macro_f1 = f1_score(y_true, y_pred, average="macro", zero_division=0)
    per_class_recall = recall_score(y_true, y_pred, average=None, zero_division=0).tolist()

    # One-vs-rest ROC-AUC (requires probability scores)
    try:
        roc_auc = roc_auc_score(y_true, y_prob, multi_class="ovr", average="macro")
    except Exception as e:
        log.warning(f"ROC-AUC could not be computed: {e}")
        roc_auc = None

    cm = confusion_matrix(y_true, y_pred).tolist()
    report = classification_report(y_true, y_pred, target_names=CLASS_NAMES,
                                   zero_division=0, output_dict=True)

    return {
        "split_type": split_type,
        "seed": seed,
        "accuracy": round(float(acc), 4),
        "macro_f1": round(float(macro_f1), 4),
        "per_class_recall": {
            CLASS_NAMES[i]: round(float(r), 4) for i, r in enumerate(per_class_recall)
        },
        "roc_auc_ovr_macro": round(float(roc_auc), 4) if roc_auc is not None else None,
        "confusion_matrix": cm,
        "classification_report": report,
    }


# ── Plots ─────────────────────────────────────────────────────────────────────

def plot_confusion_matrix(cm: list, split_type: str, out_dir: Path):
    """Save a colour-coded confusion matrix as PNG."""
    import seaborn as sns
    fig, ax = plt.subplots(figsize=(5, 4))
    sns.heatmap(
        np.array(cm), annot=True, fmt="d", cmap="Blues",
        xticklabels=CLASS_NAMES, yticklabels=CLASS_NAMES, ax=ax
    )
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title(f"Confusion Matrix — {split_type} split")
    plt.tight_layout()
    out = out_dir / f"confusion_matrix_{split_type}.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    log.info(f"Saved confusion matrix → {out}")


def plot_roc_curves(
    y_true: np.ndarray, y_prob: np.ndarray, split_type: str, out_dir: Path
):
    """Save one-vs-rest ROC curves for all 3 classes."""
    fig, ax = plt.subplots(figsize=(6, 5))
    colours = ["steelblue", "darkorange", "green"]

    for cls_idx, (cls_name, colour) in enumerate(zip(CLASS_NAMES, colours)):
        binary_true = (y_true == cls_idx).astype(int)
        fpr, tpr, _ = roc_curve(binary_true, y_prob[:, cls_idx])
        auc = roc_auc_score(binary_true, y_prob[:, cls_idx])
        ax.plot(fpr, tpr, color=colour, lw=2,
                label=f"{cls_name} (AUC={auc:.3f})")

    ax.plot([0, 1], [0, 1], "k--", lw=1)
    ax.set_xlabel("False Positive Rate")
    ax.set_ylabel("True Positive Rate")
    ax.set_title(f"One-vs-Rest ROC — {split_type} split")
    ax.legend(loc="lower right")
    plt.tight_layout()
    out = out_dir / f"roc_curves_{split_type}.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    log.info(f"Saved ROC curves → {out}")


# ── Aggregate / merge metrics ─────────────────────────────────────────────────

def load_or_init_metrics(metrics_path: str) -> dict:
    """Load existing metrics.json or return an empty shell."""
    p = Path(metrics_path)
    if p.exists():
        return json.loads(p.read_text())
    return {"runs": []}


def save_metrics(metrics: dict, metrics_path: str):
    """Write metrics dict to JSON (pretty-printed)."""
    Path(metrics_path).parent.mkdir(parents=True, exist_ok=True)
    Path(metrics_path).write_text(json.dumps(metrics, indent=2))
    log.info(f"Metrics saved → {metrics_path}")


# ── Main entry point ──────────────────────────────────────────────────────────

def evaluate(
    cfg: dict,
    split_type: str,
    seed: int,
    model_path: str,
):
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    log.info(f"Evaluating | split={split_type} seed={seed} device={device}")

    paths = cfg["paths"]
    ds_cfg = cfg["dataset"]
    results_dir = Path(paths["results_dir"])
    results_dir.mkdir(parents=True, exist_ok=True)

    # ── Load data (same split as training) ────────────────────────────────────
    df = build_dataframe(paths["data_dir"])
    if split_type == "random":
        train_df, test_df = get_random_split(df, test_size=ds_cfg["test_size"], seed=seed)
        n_shared = len(set(train_df["pid"].unique()) & set(test_df["pid"].unique()))
    else:
        train_df, test_df = get_patient_split(df, test_size=ds_cfg["test_size"], seed=seed)
        n_shared = 0

    _, test_loader = get_loaders(
        test_df, test_df,   # train_df unused; pass test_df as placeholder
        batch_size=cfg["training"]["batch_size"],
        num_workers=cfg["training"].get("num_workers", 2),
        target_size=ds_cfg["image_size"],
    )

    # ── Load model ────────────────────────────────────────────────────────────
    model = load_model(
        model_path, device,
        num_classes=ds_cfg["num_classes"],
        dropout=cfg["model"]["dropout"],
    )

    # ── Inference ─────────────────────────────────────────────────────────────
    y_true, y_pred, y_prob = run_inference(model, test_loader, device)

    # ── Metrics ───────────────────────────────────────────────────────────────
    metrics = compute_metrics(y_true, y_pred, y_prob, split_type, seed)
    metrics["n_train"] = len(train_df)
    metrics["n_test"] = len(test_df)
    metrics["n_pids_shared"] = n_shared
    log.info(
        f"  accuracy={metrics['accuracy']}  macro_f1={metrics['macro_f1']}  "
        f"roc_auc={metrics['roc_auc_ovr_macro']}  shared_pids={n_shared}"
    )

    # ── Plots ─────────────────────────────────────────────────────────────────
    plot_confusion_matrix(metrics["confusion_matrix"], split_type, results_dir)
    try:
        plot_roc_curves(y_true, y_prob, split_type, results_dir)
    except Exception as e:
        log.warning(f"Could not plot ROC: {e}")

    # ── Merge into metrics.json ───────────────────────────────────────────────
    all_metrics = load_or_init_metrics(paths["metrics_path"])
    # Remove any previous run with same split+seed to avoid duplicates
    all_metrics["runs"] = [
        r for r in all_metrics.get("runs", [])
        if not (r["split_type"] == split_type and r["seed"] == seed)
    ]
    all_metrics["runs"].append(metrics)
    save_metrics(all_metrics, paths["metrics_path"])

    return metrics


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Evaluate trained model")
    p.add_argument("--split", choices=["random", "patient"], required=True)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--model", required=True, help="Path to model .pth file")
    p.add_argument("--config", default="config.yaml")
    args = p.parse_args()

    with open(args.config) as f:
        cfg = yaml.safe_load(f)

    evaluate(cfg, split_type=args.split, seed=args.seed, model_path=args.model)
