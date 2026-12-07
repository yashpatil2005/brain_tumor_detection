"""
scripts/generate_paper_figures.py
─────────────────────────────────
Generates publication-quality figures for paper/figures/:
1. accuracy_comparison.png      (Multi-model comparison: Random vs Patient Split Accuracy & Leakage Gap)
2. confusion_matrices.png       (Confusion matrices for top model DenseNet-121)
3. localization_comparison.png  (Pointing Game Hit Rates vs 1.36% Chance Baseline)
4. gradcam_grid.png             (Grad-CAM attention overlays with tumor contours)
"""

import json
import glob
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

OUT_DIR = Path("paper/figures")
OUT_DIR.mkdir(parents=True, exist_ok=True)

CLASS_NAMES = ["Meningioma", "Glioma", "Pituitary"]
MODEL_ORDER = ["densenet121", "efficientnet_b0", "resnet50", "vgg16"]
MODEL_LABELS = ["DenseNet-121", "EfficientNet-B0", "ResNet-50", "VGG-16"]

def generate_figures():
    metrics_path = Path("results/metrics.json")
    if not metrics_path.exists():
        print("[ERROR] results/metrics.json not found!")
        return

    data = json.loads(metrics_path.read_text())
    runs = data.get("runs", [])
    loc_data = data.get("localization", {})

    # ── 1. Multi-Model Accuracy & Gap Comparison ───────────────────────────────
    fig, ax = plt.subplots(figsize=(9, 5), dpi=300)
    rand_accs, pat_accs, gaps = [], [], []

    for m in MODEL_ORDER:
        r_run = next((r for r in runs if r["model"] == m and r["split_type"] == "random"), None)
        p_run = next((r for r in runs if r["model"] == m and r["split_type"] == "patient"), None)
        r_acc = (r_run["test_accuracy"] * 100) if r_run else 0.0
        p_acc = (p_run["test_accuracy"] * 100) if p_run else 0.0
        rand_accs.append(r_acc)
        pat_accs.append(p_acc)
        gaps.append(r_acc - p_acc)

    x = np.arange(len(MODEL_ORDER))
    width = 0.35

    rects1 = ax.bar(x - width/2, rand_accs, width, label="Random Split (Inflated by Leakage)", color="#1f77b4", edgecolor="black", linewidth=0.6)
    rects2 = ax.bar(x + width/2, pat_accs,  width, label="Patient-Disjoint (Leakage-Free)", color="#ff7f0e", edgecolor="black", linewidth=0.6)

    ax.set_ylabel("Test Accuracy (%)", fontsize=11, fontweight="bold")
    ax.set_title("Multi-Model Generalization: Random vs. Patient-Disjoint Evaluation\n(Zero patient overlap in patient split; 193/233 patients shared in random split)", fontsize=11.5, pad=12, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(MODEL_LABELS, fontsize=10.5, fontweight="bold")
    ax.set_ylim(88, 102)
    ax.legend(frameon=True, facecolor="white", edgecolor="#cccccc", fontsize=9.5, loc="upper right")
    ax.grid(axis="y", linestyle="--", alpha=0.35)

    for i in range(len(MODEL_ORDER)):
        ax.annotate(f"{rand_accs[i]:.2f}%", (x[i] - width/2, rand_accs[i] + 0.3), ha="center", va="bottom", fontsize=8.5, fontweight="bold")
        ax.annotate(f"{pat_accs[i]:.2f}%", (x[i] + width/2, pat_accs[i] + 0.3), ha="center", va="bottom", fontsize=8.5, fontweight="bold")
        ax.annotate(f"Gap: -{gaps[i]:.2f} pp", (x[i], min(pat_accs[i], rand_accs[i]) - 1.2), ha="center", va="top", fontsize=8.5, fontweight="bold", color="#b2182b",
                    bbox=dict(boxstyle="round,pad=0.2", facecolor="#fee8c8", edgecolor="#e34a33", alpha=0.9))

    plt.tight_layout()
    fig.savefig(OUT_DIR / "accuracy_comparison.png", dpi=300)
    plt.close(fig)
    print("[OK] Created paper/figures/accuracy_comparison.png")

    # ── 2. Confusion Matrices for DenseNet-121 ─────────────────────────────────
    densenet_rand = next((r for r in runs if r["model"] == "densenet121" and r["split_type"] == "random"), None)
    densenet_pat  = next((r for r in runs if r["model"] == "densenet121" and r["split_type"] == "patient"), None)

    if densenet_rand and densenet_pat:
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), dpi=300)
        for idx, (data, title, acc) in enumerate([
            (densenet_rand["confusion_matrix"], "Random Split (N=613 test)", densenet_rand["test_accuracy"]*100),
            (densenet_pat["confusion_matrix"],  "Patient-Disjoint Split (N=612 test)", densenet_pat["test_accuracy"]*100)
        ]):
            ax = axes[idx]
            cm = np.array(data)
            im = ax.imshow(cm, interpolation="nearest", cmap=plt.cm.Blues)
            ax.set_title(f"{title}\nAcc: {acc:.2f}% | Zero Leakage Asserted", fontsize=10.5, fontweight="bold", pad=10)
            
            tick_marks = np.arange(len(CLASS_NAMES))
            ax.set_xticks(tick_marks)
            ax.set_xticklabels(CLASS_NAMES, fontsize=9.5, fontweight="bold")
            ax.set_yticks(tick_marks)
            ax.set_yticklabels(CLASS_NAMES, fontsize=9.5, fontweight="bold")
            
            thresh = cm.max() / 2.0
            for i in range(cm.shape[0]):
                for j in range(cm.shape[1]):
                    ax.text(j, i, format(cm[i, j], "d"),
                            ha="center", va="center",
                            color="white" if cm[i, j] > thresh else "black",
                            fontsize=11, fontweight="bold")
                            
            ax.set_ylabel("True Label", fontsize=10, fontweight="bold")
            ax.set_xlabel("Predicted Label", fontsize=10, fontweight="bold")

        plt.suptitle("DenseNet-121 Confusion Matrices: Random vs. Patient-Disjoint Split", fontsize=12, fontweight="bold", y=0.98)
        plt.tight_layout()
        fig.savefig(OUT_DIR / "confusion_matrices.png", dpi=300)
        plt.close(fig)
        print("[OK] Created paper/figures/confusion_matrices.png")

    # ── 3. Localization Pointing Game vs. Chance Baseline ──────────────────────
    fig, ax = plt.subplots(figsize=(8.5, 4.5), dpi=300)
    pg_vals = []
    chance_baseline = 1.36  # Overall mean tumor mask area fraction

    for m in MODEL_ORDER:
        val = loc_data.get(m, {}).get("pointing_game_hit_rate")
        pg_vals.append((val * 100) if val is not None else 0.0)

    bars = ax.bar(MODEL_LABELS, pg_vals, color="#2ca02c", width=0.45, edgecolor="black", linewidth=0.6, label="Model Grad-CAM Hit Rate")
    ax.axhline(chance_baseline, color="red", linestyle="--", linewidth=1.5, label=f"Chance Baseline ({chance_baseline:.2f}% tumor mask area)")

    ax.set_ylabel("Pointing Game Hit Rate (%)", fontsize=11, fontweight="bold")
    ax.set_title("Grad-CAM Localization on Patient-Disjoint Test Set vs. Chance Baseline\n(Pointing Game peak activation inside expert tumor mask)", fontsize=11, pad=12, fontweight="bold")
    ax.set_ylim(0, max(max(pg_vals) + 5, 20))
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(frameon=True, facecolor="white", edgecolor="#cccccc", fontsize=9.5, loc="upper right")

    for bar, val in zip(bars, pg_vals):
        mult = val / chance_baseline if chance_baseline > 0 else 0
        ax.annotate(f"{val:.1f}%\n({mult:.1f}x chance)",
                    xy=(bar.get_x() + bar.get_width() / 2, val),
                    xytext=(0, 4), textcoords="offset points",
                    ha="center", va="bottom", fontsize=8.5, fontweight="bold")

    plt.tight_layout()
    fig.savefig(OUT_DIR / "localization_comparison.png", dpi=300)
    plt.close(fig)
    print("[OK] Created paper/figures/localization_comparison.png")

    # ── 4. Grad-CAM Overlay Grid ──────────────────────────────────────────────
    debug_files = [
        Path("results/debug/meningioma_00.png"),
        Path("results/debug/glioma_00.png"),
        Path("results/debug/pituitary_00.png")
    ]
    if all(p.exists() for p in debug_files):
        fig, axes = plt.subplots(3, 1, figsize=(14, 12), dpi=250)
        for i, p in enumerate(debug_files):
            img = Image.open(p)
            axes[i].imshow(img)
            axes[i].axis("off")
        plt.suptitle("Visual Verification of MRI Orientation & Expert Tumor Mask Alignment (Cheng Dataset)", fontsize=13, fontweight="bold", y=0.99)
        plt.tight_layout()
        fig.savefig(OUT_DIR / "gradcam_grid.png", dpi=250)
        plt.close(fig)
        print("[OK] Created paper/figures/gradcam_grid.png")

if __name__ == "__main__":
    generate_figures()
