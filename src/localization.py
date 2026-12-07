"""
src/localization.py
───────────────────
Quantitative Grad-CAM localization metrics (Pointing Game hit rate + Binarized IoU)
computed across models on the patient-disjoint test set.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

import numpy as np
import torch
import yaml
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.data import (
    build_dataframe,
    get_patient_split,
    BrainTumorDataset,
    get_transforms,
)
from src.gradcam import get_cam, generate_heatmap
from src.models import load_model, SUPPORTED_MODELS

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s")

CLASS_NAMES = ["meningioma", "glioma", "pituitary"]


def pointing_game(heatmap: np.ndarray, mask: np.ndarray) -> int:
    """Returns 1 if CAM peak pixel is inside mask, else 0. -1 if mask empty."""
    if mask.sum() == 0:
        return -1
    peak_idx = np.unravel_index(np.argmax(heatmap), heatmap.shape)
    return int(mask[peak_idx] > 0)


def binarized_iou(heatmap: np.ndarray, mask: np.ndarray, percentile: float = 80.0) -> float:
    """IoU between binarized CAM (at percentile) and binary tumor mask."""
    if mask.sum() == 0:
        return -1.0
    thresh = np.percentile(heatmap, percentile)
    cam_bin = (heatmap >= thresh).astype(np.uint8)
    mask_bin = (mask > 0).astype(np.uint8)

    inter = np.logical_and(cam_bin, mask_bin).sum()
    union = np.logical_or(cam_bin, mask_bin).sum()
    return float(inter / union) if union > 0 else 0.0


def evaluate_model_localization(
    model_name: str,
    model_path: str,
    cfg: dict,
    seed: int = 42,
    percentile: float = 80.0,
) -> dict:
    """Run Pointing Game and IoU evaluation on patient-disjoint test set."""
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    log.info(f"Running localization for {model_name} on {device}...")

    paths = cfg["paths"]
    ds_cfg = cfg["dataset"]

    df = build_dataframe(paths["data_dir"])
    _, _, test_df = get_patient_split(
        df,
        test_size=ds_cfg.get("test_size", 0.2),
        val_size=ds_cfg.get("val_size", 0.1),
        seed=seed,
    )

    test_ds = BrainTumorDataset(
        test_df,
        image_transform=get_transforms(train=False),
        target_size=ds_cfg.get("image_size", 224),
        return_mask=True,
    )

    model = load_model(model_name, model_path, device, num_classes=ds_cfg.get("num_classes", 3))
    cam = get_cam(model, model_name, device)

    pg_scores, iou_scores = [], []
    per_class_pg = {c: [] for c in CLASS_NAMES}
    per_class_iou = {c: [] for c in CLASS_NAMES}

    for idx in tqdm(range(len(test_ds)), desc=f"Loc-{model_name}"):
        img_tensor, label, mask_tensor = test_ds[idx]
        img_input = img_tensor.unsqueeze(0).to(device)
        mask_np = mask_tensor.squeeze(0).numpy()

        with torch.no_grad():
            logits = model(img_input)
            pred_label = int(logits.argmax(dim=1).item())

        heatmap, _, _ = generate_heatmap(cam, img_input, target_class=pred_label)
        pg = pointing_game(heatmap, mask_np)
        iou = binarized_iou(heatmap, mask_np, percentile=percentile)

        if pg >= 0:
            pg_scores.append(pg)
            per_class_pg[CLASS_NAMES[label]].append(pg)
        if iou >= 0:
            iou_scores.append(iou)
            per_class_iou[CLASS_NAMES[label]].append(iou)

    res = {
        "model": model_name,
        "pointing_game_hit_rate": round(float(np.mean(pg_scores)), 4) if pg_scores else None,
        "binarized_iou": round(float(np.mean(iou_scores)), 4) if iou_scores else None,
        "iou_threshold_percentile": percentile,
        "n_slices": len(pg_scores),
        "per_class_pointing_game": {
            c: round(float(np.mean(v)), 4) if v else None for c, v in per_class_pg.items()
        },
        "per_class_iou": {
            c: round(float(np.mean(v)), 4) if v else None for c, v in per_class_iou.items()
        },
    }
    log.info(f"{model_name} Localization: PG={res['pointing_game_hit_rate']} | IoU={res['binarized_iou']}")
    return res


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--models", nargs="+", default=["all"])
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()

    with open(args.config) as f:
        cfg = yaml.safe_load(f)

    models_to_eval = SUPPORTED_MODELS if "all" in args.models else args.models
    results_dir = Path(cfg["paths"]["results_dir"])

    loc_results = {}
    for m in models_to_eval:
        model_path = results_dir / f"model_{m}_patient_seed{args.seed}.pth"
        if not model_path.exists():
            log.warning(f"Skipping {m}: model file not found at {model_path}")
            continue
        loc_results[m] = evaluate_model_localization(m, str(model_path), cfg, seed=args.seed)

    # Save to metrics.json
    metrics_path = Path(cfg["paths"]["metrics_path"])
    all_metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else {"runs": []}
    if "localization" not in all_metrics:
        all_metrics["localization"] = {}
    all_metrics["localization"].update(loc_results)
    metrics_path.write_text(json.dumps(all_metrics, indent=2))
    log.info(f"Localization results saved -> {metrics_path}")


if __name__ == "__main__":
    main()
