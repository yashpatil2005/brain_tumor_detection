"""
src/data.py
───────────
Loads the Figshare (Cheng) brain-tumor .mat dataset, builds a flat DataFrame,
and returns patient-disjoint or random-split DataLoaders.

Each .mat file contains a MATLAB struct `cjdata` with:
  • label      : 1=meningioma, 2=glioma, 3=pituitary
  • PID        : patient ID (string or scalar)
  • image      : H×W MRI slice (uint8 or float)
  • tumorMask  : H×W binary mask  (same size as image)

We try h5py first (MATLAB v7.3 / HDF5 files), then fall back to scipy.io.
"""

import os
import glob
import logging
from pathlib import Path
from typing import Tuple, List, Optional

import h5py
import numpy as np
import pandas as pd
import scipy.io as sio
import cv2
import torch
from torch.utils.data import Dataset, DataLoader
from torchvision import transforms
from sklearn.model_selection import train_test_split, GroupShuffleSplit

log = logging.getLogger(__name__)


# ── MAT file loader ───────────────────────────────────────────────────────────

def load_mat_file(path: str) -> dict:
    """
    Load one .mat file and return a normalised dict with keys:
      image, label, pid, tumor_mask
    Tries h5py (MATLAB v7.3) first; falls back to scipy.io (v5).
    """
    try:
        return _load_h5(path)
    except Exception:
        return _load_scipy(path)


def _load_h5(path: str) -> dict:
    """Parse MATLAB v7.3 HDF5 .mat files using h5py."""
    with h5py.File(path, "r") as f:
        cj = f["cjdata"]

        # image — transpose because MATLAB stores column-major
        image = np.array(cj["image"]).T.astype(np.float32)

        # label — stored as 1-D array or scalar
        label = int(np.array(cj["label"]).flatten()[0])

        # PID — may be an HDF5 object reference (string)
        pid_raw = cj["PID"]
        if isinstance(pid_raw, h5py.Dataset):
            pid_bytes = np.array(pid_raw).flatten()
            # HDF5 stores chars as uint16
            pid = "".join(chr(c) for c in pid_bytes if c != 0)
        else:
            pid = str(pid_raw)

        # tumorMask — may be absent in some files
        if "tumorMask" in cj:
            mask = np.array(cj["tumorMask"]).T.astype(np.uint8)
        else:
            mask = np.zeros_like(image, dtype=np.uint8)

    return {"image": image, "label": label, "pid": pid, "tumor_mask": mask}


def _load_scipy(path: str) -> dict:
    """Parse MATLAB v5 .mat files using scipy.io."""
    mat = sio.loadmat(path, squeeze_me=True, struct_as_record=False)
    cj = mat["cjdata"]

    image = np.array(cj.image).astype(np.float32)
    label = int(cj.label)

    # PID may be a numpy string array
    pid = str(cj.PID).strip()

    if hasattr(cj, "tumorMask"):
        mask = np.array(cj.tumorMask).astype(np.uint8)
    else:
        mask = np.zeros(image.shape, dtype=np.uint8)

    return {"image": image, "label": label, "pid": pid, "tumor_mask": mask}


# ── Dataset inventory ─────────────────────────────────────────────────────────

def build_dataframe(data_dir: str) -> pd.DataFrame:
    """
    Scan data_dir recursively for all .mat files.
    Load each one and build a DataFrame with columns:
      filepath | label | pid | has_mask
    Labels are converted to 0-indexed (1→0, 2→1, 3→2).
    """
    mat_files = sorted(glob.glob(os.path.join(data_dir, "**", "*.mat"), recursive=True))
    if not mat_files:
        raise FileNotFoundError(f"No .mat files found under: {data_dir}")

    log.info(f"Found {len(mat_files)} .mat files — loading metadata …")
    rows = []
    for path in mat_files:
        if "cvind" in os.path.basename(path).lower():
            continue
        try:
            data = load_mat_file(path)
            rows.append(
                {
                    "filepath": path,
                    "label": data["label"] - 1,   # 0-indexed
                    "pid": str(data["pid"]).strip(),
                    "has_mask": data["tumor_mask"].sum() > 0,
                }
            )
        except Exception as e:
            log.warning(f"Skipping {path}: {e}")

    df = pd.DataFrame(rows)
    log.info(
        f"Loaded {len(df)} slices | {df['pid'].nunique()} patients | "
        f"label counts: {df['label'].value_counts().to_dict()}"
    )
    return df


# ── Splits ────────────────────────────────────────────────────────────────────

def get_random_split(
    df: pd.DataFrame, test_size: float = 0.2, val_size: float = 0.1, seed: int = 42
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Stratified random slice-level split: train, val, test.
    val is carved from the non-test set.
    """
    train_val_df, test_df = train_test_split(
        df,
        test_size=test_size,
        stratify=df["label"],
        random_state=seed,
    )

    # Relative val size within train_val
    rel_val_size = val_size / (1.0 - test_size)
    train_df, val_df = train_test_split(
        train_val_df,
        test_size=rel_val_size,
        stratify=train_val_df["label"],
        random_state=seed,
    )

    # ── Leakage audit ─────────────────────────────────────────────────────────
    train_pids = set(train_df["pid"].unique())
    test_pids = set(test_df["pid"].unique())
    leaked_pids = train_pids & test_pids
    leaked_slices = test_df[test_df["pid"].isin(leaked_pids)]
    log.info(
        f"[RANDOM SPLIT] {len(leaked_pids)} PIDs appear in both train & test "
        f"({len(leaked_slices)} test slices = "
        f"{100*len(leaked_slices)/len(test_df):.1f}% of test set) | "
        f"Train: {len(train_df)}, Val: {len(val_df)}, Test: {len(test_df)}"
    )
    return train_df.reset_index(drop=True), val_df.reset_index(drop=True), test_df.reset_index(drop=True)


def get_patient_split(
    df: pd.DataFrame, test_size: float = 0.2, val_size: float = 0.1, seed: int = 42
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Patient-disjoint split using GroupShuffleSplit into train, val, test.
    val is carved from training patients only.
    ASSERTS that no PID appears across train, val, and test.
    """
    gss = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
    train_val_idx, test_idx = next(gss.split(df, df["label"], groups=df["pid"]))

    train_val_df = df.iloc[train_val_idx].reset_index(drop=True)
    test_df = df.iloc[test_idx].reset_index(drop=True)

    rel_val_size = val_size / (1.0 - test_size)
    gss_val = GroupShuffleSplit(n_splits=1, test_size=rel_val_size, random_state=seed)
    train_idx, val_idx = next(gss_val.split(train_val_df, train_val_df["label"], groups=train_val_df["pid"]))

    train_df = train_val_df.iloc[train_idx].reset_index(drop=True)
    val_df = train_val_df.iloc[val_idx].reset_index(drop=True)

    # ── Mandatory assertions ───────────────────────────────────────────────────
    train_pids = set(train_df["pid"].unique())
    val_pids = set(val_df["pid"].unique())
    test_pids = set(test_df["pid"].unique())

    assert len(train_pids & test_pids) == 0, f"Leakage train/test: {train_pids & test_pids}"
    assert len(val_pids & test_pids) == 0, f"Leakage val/test: {val_pids & test_pids}"
    assert len(train_pids & val_pids) == 0, f"Leakage train/val: {train_pids & val_pids}"

    log.info(
        f"[PATIENT SPLIT] Train: {len(train_df)} ({train_df['pid'].nunique()} pts) | "
        f"Val: {len(val_df)} ({val_df['pid'].nunique()} pts) | "
        f"Test: {len(test_df)} ({test_df['pid'].nunique()} pts) — ZERO overlap verified ✓"
    )
    return train_df, val_df, test_df


# ── PyTorch Dataset ───────────────────────────────────────────────────────────

class BrainTumorDataset(Dataset):
    """
    Loads MRI slices on-the-fly from .mat files.
    Returns (image_tensor [3×224×224], label, mask_tensor [1×224×224]).
    """

    TARGET_SIZE = 224  # overridden by config if needed

    def __init__(
        self,
        df: pd.DataFrame,
        image_transform=None,
        target_size: int = 224,
        return_mask: bool = False,
    ):
        self.df = df.reset_index(drop=True)
        self.image_transform = image_transform
        self.target_size = target_size
        self.return_mask = return_mask

    def __len__(self):
        return len(self.df)

    def __getitem__(self, idx):
        row = self.df.iloc[idx]
        data = load_mat_file(row["filepath"])

        # ── Image preprocessing ───────────────────────────────────────────────
        img = data["image"]                       # float32 HxW
        img = _normalise(img)                     # scale to [0, 255]
        img = cv2.resize(img, (self.target_size, self.target_size))
        img_rgb = np.stack([img, img, img], axis=2).astype(np.uint8)  # HxWx3

        if self.image_transform:
            img_tensor = self.image_transform(img_rgb)
        else:
            img_tensor = transforms.ToTensor()(img_rgb)

        label = int(row["label"])

        if not self.return_mask:
            return img_tensor, label

        # ── Mask (nearest-neighbour resize preserves binary values) ──────────
        mask = data["tumor_mask"]
        mask = cv2.resize(
            mask.astype(np.float32),
            (self.target_size, self.target_size),
            interpolation=cv2.INTER_NEAREST,
        )
        mask_tensor = torch.from_numpy(mask).unsqueeze(0).float()  # 1xHxW
        return img_tensor, label, mask_tensor


def _normalise(arr: np.ndarray) -> np.ndarray:
    """Scale array to [0, 255] float32."""
    lo, hi = arr.min(), arr.max()
    if hi - lo < 1e-6:
        return np.zeros_like(arr)
    return (arr - lo) / (hi - lo) * 255.0


# ── DataLoaders ───────────────────────────────────────────────────────────────

def get_transforms(train: bool = True):
    """Standard ImageNet normalisation + light augmentation for training."""
    mean = [0.485, 0.456, 0.406]
    std = [0.229, 0.224, 0.225]

    if train:
        return transforms.Compose(
            [
                transforms.ToPILImage(),
                transforms.RandomHorizontalFlip(p=0.5),
                transforms.RandomRotation(degrees=10),
                transforms.ColorJitter(brightness=0.1, contrast=0.1),
                transforms.ToTensor(),
                transforms.Normalize(mean, std),
            ]
        )
    return transforms.Compose(
        [
            transforms.ToPILImage(),
            transforms.ToTensor(),
            transforms.Normalize(mean, std),
        ]
    )


def get_loaders(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    batch_size: int = 32,
    num_workers: int = 2,
    target_size: int = 224,
    return_mask: bool = False,
) -> Tuple[DataLoader, DataLoader]:
    """Build train and test DataLoaders."""
    train_ds = BrainTumorDataset(
        train_df,
        image_transform=get_transforms(train=True),
        target_size=target_size,
        return_mask=return_mask,
    )
    test_ds = BrainTumorDataset(
        test_df,
        image_transform=get_transforms(train=False),
        target_size=target_size,
        return_mask=return_mask,
    )

    train_loader = DataLoader(
        train_ds,
        batch_size=batch_size,
        shuffle=True,
        num_workers=num_workers,
        pin_memory=True,
        drop_last=True,
    )
    test_loader = DataLoader(
        test_ds,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=True,
    )
    return train_loader, test_loader
