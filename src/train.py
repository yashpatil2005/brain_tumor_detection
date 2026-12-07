"""
src/train.py
────────────
Multi-model training pipeline supporting:
  - Models: efficientnet_b0, vgg16, resnet50, densenet121, mobilenet_v3_large
  - Protocols: random split, patient-disjoint split
  - Seeds: 42, 43, 44 (or custom)
  - Validation-based model checkpointing (best model chosen on VAL split, never test)
  - Epoch checkpoints & auto-resume for Colab
  - Quick/smoke mode for local testing
"""

import argparse
import json
import logging
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import yaml
from torch.cuda.amp import GradScaler, autocast
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.data import (
    build_dataframe,
    get_random_split,
    get_patient_split,
    BrainTumorDataset,
    get_transforms,
)
from src.models import build as build_model, SUPPORTED_MODELS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


def seed_everything(seed: int):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def train_one_epoch(model, loader, optimizer, criterion, device, scaler, max_batches=None):
    model.train()
    total_loss, correct, total = 0.0, 0, 0
    for i, batch in enumerate(tqdm(loader, desc="  train", leave=False)):
        if max_batches and i >= max_batches:
            break
        images, labels = batch[0].to(device), batch[1].to(device)
        optimizer.zero_grad()
        with autocast(enabled=device.type == "cuda"):
            logits = model(images)
            loss = criterion(logits, labels)
        scaler.scale(loss).backward()
        scaler.step(optimizer)
        scaler.update()

        total_loss += loss.item() * images.size(0)
        preds = logits.argmax(dim=1)
        correct += (preds == labels).sum().item()
        total += images.size(0)
    return {"loss": total_loss / max(total, 1), "acc": correct / max(total, 1)}


@torch.no_grad()
def eval_one_epoch(model, loader, criterion, device, max_batches=None):
    model.eval()
    total_loss, correct, total = 0.0, 0, 0
    for i, batch in enumerate(tqdm(loader, desc="  eval ", leave=False)):
        if max_batches and i >= max_batches:
            break
        images, labels = batch[0].to(device), batch[1].to(device)
        with autocast(enabled=device.type == "cuda"):
            logits = model(images)
            loss = criterion(logits, labels)
        total_loss += loss.item() * images.size(0)
        correct += (logits.argmax(1) == labels).sum().item()
        total += images.size(0)
    return {"loss": total_loss / max(total, 1), "acc": correct / max(total, 1)}


def train_single_run(
    model_name: str,
    split_type: str,
    seed: int,
    cfg: dict,
    quick: bool = False,
    drive_ckpt_dir: str = None,
    resume_path: str = None,
) -> dict:
    """
    Train a single (model_name, split_type, seed) run.
    Selects best model checkpoint using VALIDATION score.
    """
    seed_everything(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    log.info(f"=== Starting: {model_name} | {split_type} | seed={seed} | device={device} ===")

    paths = cfg["paths"]
    ds_cfg = cfg["dataset"]
    tr_cfg = cfg["training"]
    results_dir = Path(paths["results_dir"])
    runs_dir = results_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    ckpt_dir = Path(paths["checkpoint_dir"])
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    best_model_path = str(results_dir / f"model_{model_name}_{split_type}_seed{seed}.pth")
    epoch_ckpt_pattern = str(ckpt_dir / f"ckpt_{model_name}_{split_type}_seed{seed}_epoch{{epoch}}.pth")
    drive_ckpt_pattern = (
        str(Path(drive_ckpt_dir) / f"ckpt_{model_name}_{split_type}_seed{seed}_epoch{{epoch}}.pth")
        if drive_ckpt_dir else None
    )

    df = build_dataframe(paths["data_dir"])
    test_size = ds_cfg.get("test_size", 0.20)
    val_size = ds_cfg.get("val_size", 0.10)

    if split_type == "random":
        train_df, val_df, test_df = get_random_split(df, test_size=test_size, val_size=val_size, seed=seed)
        n_pids_shared = len(set(train_df["pid"].unique()) & set(test_df["pid"].unique()))
    else:
        train_df, val_df, test_df = get_patient_split(df, test_size=test_size, val_size=val_size, seed=seed)
        n_pids_shared = 0

    batch_size = tr_cfg.get("batch_size", 32)
    num_workers = tr_cfg.get("num_workers", 2)
    target_size = ds_cfg.get("image_size", 224)

    train_loader = torch.utils.data.DataLoader(
        BrainTumorDataset(train_df, get_transforms(train=True), target_size=target_size),
        batch_size=batch_size, shuffle=True, num_workers=num_workers, pin_memory=True, drop_last=True,
    )
    val_loader = torch.utils.data.DataLoader(
        BrainTumorDataset(val_df, get_transforms(train=False), target_size=target_size),
        batch_size=batch_size, shuffle=False, num_workers=num_workers, pin_memory=True,
    )
    test_loader = torch.utils.data.DataLoader(
        BrainTumorDataset(test_df, get_transforms(train=False), target_size=target_size),
        batch_size=batch_size, shuffle=False, num_workers=num_workers, pin_memory=True,
    )

    epochs = 2 if quick else tr_cfg.get("epochs", 10)
    max_batches = 2 if quick else None
    dropout = cfg["model"].get("dropout", 0.3)
    lr = tr_cfg.get("lr", 1.0e-4)

    model = build_model(model_name, n_classes=ds_cfg["num_classes"], dropout=dropout).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=tr_cfg.get("weight_decay", 1e-4))
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    criterion = nn.CrossEntropyLoss()
    scaler = GradScaler(enabled=device.type == "cuda")

    start_epoch = 0
    best_val_acc = 0.0

    if resume_path and Path(resume_path).exists():
        ckpt = torch.load(resume_path, map_location=device)
        model.load_state_dict(ckpt["model_state_dict"])
        optimizer.load_state_dict(ckpt["optimizer_state_dict"])
        if ckpt.get("scheduler_state_dict"):
            scheduler.load_state_dict(ckpt["scheduler_state_dict"])
        start_epoch = ckpt["epoch"]
        best_val_acc = ckpt.get("best_val_acc", 0.0)
        log.info(f"Resumed {model_name} from epoch {start_epoch} (best_val_acc={best_val_acc:.4f})")

    t_start = time.time()
    history = []

    for epoch in range(start_epoch, epochs):
        t0 = time.time()
        train_res = train_one_epoch(model, train_loader, optimizer, criterion, device, scaler, max_batches)
        val_res = eval_one_epoch(model, val_loader, criterion, device, max_batches)
        scheduler.step()
        elapsed = time.time() - t0

        log.info(
            f"[{model_name} | {split_type} | s{seed}] Ep {epoch+1:02d}/{epochs:02d} | "
            f"train loss={train_res['loss']:.4f} acc={train_res['acc']:.4f} | "
            f"val loss={val_res['loss']:.4f} acc={val_res['acc']:.4f} | {elapsed:.0f}s"
        )
        history.append({
            "epoch": epoch + 1,
            "train_loss": train_res["loss"],
            "train_acc": train_res["acc"],
            "val_loss": val_res["loss"],
            "val_acc": val_res["acc"],
        })

        # Save best model based on VALIDATION accuracy (never test)
        if val_res["acc"] > best_val_acc:
            best_val_acc = val_res["acc"]
            torch.save(
                {
                    "model_name": model_name,
                    "split_type": split_type,
                    "seed": seed,
                    "model_state_dict": model.state_dict(),
                    "val_acc": best_val_acc,
                    "epoch": epoch + 1,
                },
                best_model_path,
            )
            log.info(f"  ★ New best val acc = {best_val_acc:.4f}")

        # Checkpointing for Colab disconnect recovery
        local_ckpt = epoch_ckpt_pattern.format(epoch=epoch + 1)
        ckpt_state = {
            "epoch": epoch + 1,
            "best_val_acc": best_val_acc,
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "scheduler_state_dict": scheduler.state_dict(),
        }
        torch.save(ckpt_state, local_ckpt)
        if drive_ckpt_pattern:
            torch.save(ckpt_state, drive_ckpt_pattern.format(epoch=epoch + 1))

    total_time = round(time.time() - t_start, 1)

    # ── Final Test Evaluation on Best Weights ─────────────────────────────────
    from src.evaluate import run_inference, compute_metrics
    best_ckpt = torch.load(best_model_path, map_location=device)
    model.load_state_dict(best_ckpt["model_state_dict"])
    y_true, y_pred, y_prob = run_inference(model, test_loader, device)
    test_metrics = compute_metrics(y_true, y_pred, y_prob, split_type=split_type, seed=seed)

    run_record = {
        "model": model_name,
        "split_type": split_type,
        "seed": seed,
        "best_val_acc": round(float(best_val_acc), 4),
        "test_accuracy": test_metrics["accuracy"],
        "test_macro_f1": test_metrics["macro_f1"],
        "roc_auc_ovr_macro": test_metrics["roc_auc_ovr_macro"],
        "per_class_recall": test_metrics["per_class_recall"],
        "confusion_matrix": test_metrics["confusion_matrix"],
        "n_train": len(train_df),
        "n_val": len(val_df),
        "n_test": len(test_df),
        "n_pids_shared": n_pids_shared,
        "training_time_sec": total_time,
        "best_model_path": best_model_path,
        "history": history,
    }

    run_file = runs_dir / f"{model_name}_{split_type}_seed{seed}.json"
    run_file.write_text(json.dumps(run_record, indent=2))
    log.info(f"Run completed in {total_time}s -> {run_file}")
    return run_record


def main():
    p = argparse.ArgumentParser(description="Multi-model brain tumor training")
    p.add_argument("--models", nargs="+", default=["all"], help="Models to train, or 'all'")
    p.add_argument("--splits", nargs="+", default=["random", "patient"], help="Splits to train")
    p.add_argument("--seeds", nargs="+", type=int, default=[42], help="Random seeds")
    p.add_argument("--quick", action="store_true", help="Quick mode (2 epochs, 2 batches) for smoke test")
    p.add_argument("--config", default="config.yaml", help="Config file")
    p.add_argument("--drive-ckpt-dir", default=None, help="Google Drive checkpoint folder")
    args = p.parse_args()

    with open(args.config) as f:
        cfg = yaml.safe_load(f)

    models_to_run = SUPPORTED_MODELS if "all" in args.models else args.models
    for m in models_to_run:
        if m not in SUPPORTED_MODELS:
            raise ValueError(f"Unknown model: {m}. Choose from {SUPPORTED_MODELS}")

    all_records = []
    for model_name in models_to_run:
        for split_type in args.splits:
            for seed in args.seeds:
                # Check for existing checkpoint to resume
                ckpt_dir = Path(cfg["paths"]["checkpoint_dir"])
                ckpts = sorted(ckpt_dir.glob(f"ckpt_{model_name}_{split_type}_seed{seed}_epoch*.pth"))
                resume_path = str(ckpts[-1]) if ckpts else None
                rec = train_single_run(
                    model_name=model_name,
                    split_type=split_type,
                    seed=seed,
                    cfg=cfg,
                    quick=args.quick,
                    drive_ckpt_dir=args.drive_ckpt_dir,
                    resume_path=resume_path,
                )
                all_records.append(rec)

    # Update results/metrics.json
    metrics_path = Path(cfg["paths"]["metrics_path"])
    metrics_data = {"runs": all_records}
    metrics_path.write_text(json.dumps(metrics_data, indent=2))
    log.info(f"All runs finished. Combined metrics saved -> {metrics_path}")


if __name__ == "__main__":
    main()
