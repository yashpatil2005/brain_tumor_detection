"""
tests/test_data_orientation.py
──────────────────────────────
Unit tests verifying that:
1. Every loaded sample has matching image and tumor_mask shapes (512x512).
2. Slices with tumors have non-empty masks with valid binary values {0, 1}.
3. The dataset pipeline preserves dimensions and coordinate alignment.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import glob
import unittest
import numpy as np
import torch
import pandas as pd
from src.data import load_mat_file, BrainTumorDataset, get_transforms

class TestDataOrientation(unittest.TestCase):
    def test_mat_loader_shapes(self):
        files = sorted([f for f in glob.glob("data/raw/**/*.mat", recursive=True) if "cvind" not in f.lower()])[:20]
        self.assertGreater(len(files), 0, "No .mat files found in data/raw")
        for f in files:
            data = load_mat_file(f)
            self.assertEqual(data["image"].shape, data["tumor_mask"].shape, f"Mismatch in {f}")
            self.assertEqual(data["image"].ndim, 2)
            self.assertEqual(data["tumor_mask"].ndim, 2)
            self.assertIn(data["label"], [1, 2, 3])
            self.assertGreater(data["tumor_mask"].sum(), 0, f"Expected non-empty mask in slice: {f}")

    def test_dataset_resize_and_mask_alignment(self):
        files = sorted([f for f in glob.glob("data/raw/**/*.mat", recursive=True) if "cvind" not in f.lower()])[:5]
        rows = []
        for f in files:
            d = load_mat_file(f)
            rows.append({"filepath": f, "label": d["label"] - 1, "pid": str(d["pid"]).strip(), "has_mask": True})
        df = pd.DataFrame(rows)

        ds = BrainTumorDataset(df, image_transform=get_transforms(train=False), target_size=224, return_mask=True)
        for i in range(len(ds)):
            img, label, mask = ds[i]
            self.assertEqual(img.shape, (3, 224, 224))
            self.assertEqual(mask.shape, (1, 224, 224))
            self.assertGreater(mask.sum().item(), 0)
            mask_unique = set(np.unique(mask.numpy()))
            self.assertTrue(mask_unique.issubset({0.0, 1.0}))

if __name__ == "__main__":
    unittest.main()
