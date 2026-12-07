"""
scripts/debug_masks.py
──────────────────────
For 5 slices per class, save a 3-panel figure:
  (a) image   (b) mask   (c) image with mask outline overlaid
Saves to results/debug/ so you can visually confirm:
  - The brain looks upright (pituitary tumors near center-bottom)
  - The mask outline sits on the visible tumor
  - Image and mask are aligned (no transpose/flip mismatch)
"""

import sys, os
from pathlib import Path

# Allow running from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from src.data import build_dataframe, load_mat_file, _normalise

CLASS_NAMES = {0: "meningioma", 1: "glioma", 2: "pituitary"}
N_PER_CLASS = 5
OUT_DIR = Path("results/debug")
OUT_DIR.mkdir(parents=True, exist_ok=True)

DATA_DIR = "data/raw"

print(f"Loading dataset from {DATA_DIR} ...")
df = build_dataframe(DATA_DIR)

for label_idx, cls_name in CLASS_NAMES.items():
    sub = df[df["label"] == label_idx]
    # Pick slices that have masks
    sub_mask = sub[sub["has_mask"]]
    if len(sub_mask) < N_PER_CLASS:
        sub_mask = sub  # fallback
    samples = sub_mask.head(N_PER_CLASS)

    for i, (_, row) in enumerate(samples.iterrows()):
        data = load_mat_file(row["filepath"])
        img = data["image"]        # raw float, HxW
        mask = data["tumor_mask"]  # uint8, HxW

        # Normalise image for display
        img_disp = _normalise(img).astype(np.uint8)

        fig, axes = plt.subplots(1, 3, figsize=(15, 5))
        fig.suptitle(
            f"{cls_name.upper()} | file={Path(row['filepath']).name} | "
            f"img shape={img.shape} | mask shape={mask.shape} | "
            f"mask nonzero={mask.sum()}",
            fontsize=11,
        )

        # (a) Image
        axes[0].imshow(img_disp, cmap="gray")
        axes[0].set_title("(a) Image")
        axes[0].axis("off")

        # (b) Mask
        axes[1].imshow(mask, cmap="gray")
        axes[1].set_title("(b) Tumor Mask")
        axes[1].axis("off")

        # (c) Image + mask contour overlay
        axes[2].imshow(img_disp, cmap="gray")
        if mask.sum() > 0:
            # Find contours of the mask
            import cv2
            contours, _ = cv2.findContours(
                mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            # Draw contours on a colour overlay
            overlay = np.stack([img_disp, img_disp, img_disp], axis=2).copy()
            cv2.drawContours(overlay, contours, -1, (255, 0, 0), 2)
            axes[2].imshow(overlay)
        axes[2].set_title("(c) Image + Mask Outline (RED)")
        axes[2].axis("off")

        fname = OUT_DIR / f"{cls_name}_{i:02d}.png"
        plt.tight_layout()
        fig.savefig(fname, dpi=150)
        plt.close(fig)
        print(f"  Saved {fname}")

print(f"\nDone — {N_PER_CLASS * len(CLASS_NAMES)} debug figures in {OUT_DIR}/")
print("Open results/debug/ and check:")
print("  1. Does the brain look upright?")
print("  2. Does the RED outline sit on the visible tumor?")
print("  3. Pituitary tumors should be near the center-bottom of the image.")
