"""
scripts/diagnose_localization.py
────────────────────────────────
Diagnoses Grad-CAM localization issues:
1. Tests VGG16 with inplace=False on all ReLUs.
2. Checks Pointing Game hit rate with all 4 models.
3. Tests if transposing or flipping the heatmap increases hit rate (to detect any orientation mismatch).
4. Saves diagnostic overlay figures showing (Image, Mask, Grad-CAM, Overlay).
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from src.data import build_dataframe, get_patient_split, BrainTumorDataset, get_transforms
from src.models import build, get_target_layer
from src.gradcam import get_cam, generate_heatmap
from src.localization import pointing_game, binarized_iou

device = torch.device("cpu")
print("Loading data...")
df = build_dataframe("data/raw")
_, _, test_df = get_patient_split(df, test_size=0.2, val_size=0.1, seed=42)

test_ds = BrainTumorDataset(test_df, image_transform=get_transforms(train=False), target_size=224, return_mask=True)

models_to_test = ["densenet121", "efficientnet_b0", "resnet50", "vgg16"]

for model_name in models_to_test:
    ckpt_path = Path(f"results/model_{model_name}_patient_seed42.pth")
    if not ckpt_path.exists():
        print(f"Skipping {model_name}, no checkpoint at {ckpt_path}")
        continue

    model = build(model_name, n_classes=3)
    if model_name == "vgg16":
        # Disable in-place ReLUs
        for m in model.modules():
            if isinstance(m, nn.ReLU):
                m.inplace = False

    ckpt = torch.load(ckpt_path, map_location=device)
    state = ckpt.get("model_state_dict", ckpt)
    model.load_state_dict(state)
    model.eval()

    cam = get_cam(model, model_name, device)

    # Test on first 50 slices
    hits_normal = 0
    hits_transposed = 0
    hits_flipped_ud = 0
    hits_flipped_lr = 0
    chance_hits = 0
    total = 0

    ious = []

    for i in range(min(50, len(test_ds))):
        img_t, label, mask_t = test_ds[i]
        mask_np = mask_t.squeeze(0).numpy()
        if mask_np.sum() == 0:
            continue

        total += 1
        img_input = img_t.unsqueeze(0).to(device)

        with torch.no_grad():
            pred = int(model(img_input).argmax(dim=1).item())

        heatmap, _, _ = generate_heatmap(cam, img_input, target_class=pred)

        # Standard
        hit = pointing_game(heatmap, mask_np)
        if hit == 1: hits_normal += 1

        # Transposed heatmap (y <-> x)
        hit_t = pointing_game(heatmap.T, mask_np)
        if hit_t == 1: hits_transposed += 1

        # Flipped UD
        hit_ud = pointing_game(np.flipud(heatmap), mask_np)
        if hit_ud == 1: hits_flipped_ud += 1

        # Flipped LR
        hit_lr = pointing_game(np.fliplr(heatmap), mask_np)
        if hit_lr == 1: hits_flipped_lr += 1

        ious.append(binarized_iou(heatmap, mask_np, percentile=80))

    print(f"\n[{model_name.upper()}] (Tested on {total} slices):")
    print(f"  Standard Pointing Game Hit Rate : {hits_normal / total * 100:.1f}%")
    print(f"  Transposed Heatmap Hit Rate     : {hits_transposed / total * 100:.1f}%")
    print(f"  Flipped Up-Down Hit Rate        : {hits_flipped_ud / total * 100:.1f}%")
    print(f"  Flipped Left-Right Hit Rate     : {hits_flipped_lr / total * 100:.1f}%")
    print(f"  Average IoU                     : {np.mean(ious):.4f}")
