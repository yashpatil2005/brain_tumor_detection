"""
scripts/export_sample_images.py
───────────────────────────────
Extracts sample PNG slices from data/raw/ and saves them into samples/
so you have test images ready to drag-and-drop into the web app!
"""

import os, sys
from pathlib import Path
from PIL import Image
import numpy as np

sys.path.insert(0, ".")
from src.data import build_dataframe, load_mat_file, _normalise

OUT_DIR = Path("samples")
OUT_DIR.mkdir(parents=True, exist_ok=True)

df = build_dataframe("data/raw")
class_names = ["meningioma", "glioma", "pituitary"]

for label_idx, cls_name in enumerate(class_names):
    sub = df[df["label"] == label_idx]
    if len(sub) > 0:
        row = sub.iloc[0]
        data = load_mat_file(row["filepath"])
        img = _normalise(data["image"]).astype(np.uint8)
        pil_img = Image.fromarray(img).convert("RGB")
        out_path = OUT_DIR / f"sample_{cls_name}.png"
        pil_img.save(out_path)
        print(f"[OK] Saved {out_path} (True class: {cls_name})")
