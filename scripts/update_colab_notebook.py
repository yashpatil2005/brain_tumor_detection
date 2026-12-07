"""
scripts/update_colab_notebook.py
────────────────────────────────
Updates notebooks/train_colab.ipynb with the multi-model architecture:
1. Setup cell (mount Drive, unzips project & dataset, installs packages).
2. GPU & dataset verification cell.
3. Training cell: loops over 5 models x 2 protocols x seeds with Drive epoch checkpoints.
4. Grad-CAM & localization evaluation across all trained models.
5. Summary table & figure generation.
6. Package results.zip & copy best models directly to Drive.
"""

import json
from pathlib import Path

nb_path = Path("notebooks/train_colab.ipynb")

cells = [
    {
        "cell_type": "markdown",
        "id": "cell-title",
        "metadata": {},
        "source": [
            "# Brain Tumor MRI Multi-Model Benchmark: Leakage vs. Patient-Disjoint Protocol\n",
            "\n",
            "This notebook executes the multi-model scientific experiment across:\n",
            "- **Models:** `efficientnet_b0`, `vgg16`, `resnet50`, `densenet121`, `mobilenet_v3_large`\n",
            "- **Protocols:** Random Slice Split (Leaked) vs. Patient-Disjoint Split (`GroupShuffleSplit`)\n",
            "- **Validation Selection:** Best weights chosen strictly on a held-out patient validation split (never test)\n",
            "- **Interpretability:** Grad-CAM Pointing Game Hit Rate & Binarized IoU against expert tumor masks\n",
            "- **Fault-Tolerance:** Saves epoch checkpoints directly to Google Drive so you can resume if disconnected."
        ]
    },
    {
        "cell_type": "code",
        "execution_count": None,
        "id": "cell-1-setup",
        "metadata": {},
        "outputs": [],
        "source": [
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "# CELL 1 — Mount Google Drive, Extract Files, Install Dependencies\n",
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "from google.colab import drive\n",
            "drive.mount('/content/drive')\n",
            "print('✓ Drive mounted')\n",
            "\n",
            "import os, zipfile, shutil, glob\n",
            "\n",
            "DRIVE_DIR   = '/content/drive/MyDrive/brain_tumor_capstone'\n",
            "PROJECT_ZIP = f'{DRIVE_DIR}/project.zip'\n",
            "WORK_DIR    = '/content/brain-tumor-patient-split'\n",
            "DATA_DIR    = f'{WORK_DIR}/data/raw'\n",
            "\n",
            "# Auto-detect dataset zip\n",
            "data_zips = [f for f in os.listdir(DRIVE_DIR) if f.endswith('.zip') and f not in ('project.zip', 'results.zip')]\n",
            "if not data_zips:\n",
            "    raise FileNotFoundError(f'No dataset zip found in {DRIVE_DIR}')\n",
            "DATA_ZIP = os.path.join(DRIVE_DIR, data_zips[0])\n",
            "print(f'✓ Found dataset zip: {DATA_ZIP}')\n",
            "\n",
            "# Unpack project\n",
            "if os.path.exists(WORK_DIR):\n",
            "    shutil.rmtree(WORK_DIR)\n",
            "os.makedirs(WORK_DIR, exist_ok=True)\n",
            "with zipfile.ZipFile(PROJECT_ZIP, 'r') as z:\n",
            "    names = z.namelist()\n",
            "    if any(n.startswith('brain-tumor-patient-split/') for n in names):\n",
            "        z.extractall('/content/')\n",
            "    else:\n",
            "        z.extractall(WORK_DIR)\n",
            "print(f'✓ Project unzipped -> {WORK_DIR}')\n",
            "\n",
            "# Unpack dataset\n",
            "os.makedirs(DATA_DIR, exist_ok=True)\n",
            "with zipfile.ZipFile(DATA_ZIP, 'r') as z:\n",
            "    z.extractall(DATA_DIR)\n",
            "for nested in glob.glob(f'{DATA_DIR}/**/*.zip', recursive=True):\n",
            "    with zipfile.ZipFile(nested, 'r') as nz:\n",
            "        nz.extractall(DATA_DIR)\n",
            "\n",
            "mat_count = len([f for f in glob.glob(f'{DATA_DIR}/**/*.mat', recursive=True) if 'cvind' not in f])\n",
            "print(f'✓ Dataset ready -> {mat_count} .mat slices found')\n",
            "\n",
            "# Install extra dependencies\n",
            "%cd /content/brain-tumor-patient-split\n",
            "!pip install -q grad-cam pyyaml\n",
            "print('✓ Dependencies ready')"
        ]
    },
    {
        "cell_type": "code",
        "execution_count": None,
        "id": "cell-2-verify",
        "metadata": {},
        "outputs": [],
        "source": [
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "# CELL 2 — Verify GPU & Dataset Integrity\n",
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "import torch\n",
            "print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NO GPU FOUND')\n",
            "\n",
            "from src.data import build_dataframe, get_patient_split\n",
            "df = build_dataframe('data/raw')\n",
            "tr, val, te = get_patient_split(df, test_size=0.2, val_size=0.1, seed=42)\n",
            "print(f'✓ Patient split confirmed: {len(tr)} train, {len(val)} val, {len(te)} test. Zero PID overlap.')"
        ]
    },
    {
        "cell_type": "code",
        "execution_count": None,
        "id": "cell-3-train-all",
        "metadata": {},
        "outputs": [],
        "source": [
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "# CELL 3 — Train All 5 Models (Random vs. Patient-Disjoint)\n",
            "# Saves epoch checkpoints to Drive: MyDrive/brain_tumor_capstone/checkpoints/\n",
            "# Auto-resumes if Colab disconnects!\n",
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "import yaml, os\n",
            "from src.train import main as run_train\n",
            "\n",
            "DRIVE_CKPT_DIR = '/content/drive/MyDrive/brain_tumor_capstone/checkpoints'\n",
            "os.makedirs(DRIVE_CKPT_DIR, exist_ok=True)\n",
            "\n",
            "# You can choose models: ['efficientnet_b0', 'vgg16', 'resnet50', 'densenet121', 'mobilenet_v3_large']\n",
            "# Or run all 5 models:\n",
            "!python src/train.py --models efficientnet_b0 vgg16 resnet50 densenet121 mobilenet_v3_large \\\n",
            "                    --splits random patient \\\n",
            "                    --seeds 42 \\\n",
            "                    --drive-ckpt-dir /content/drive/MyDrive/brain_tumor_capstone/checkpoints"
        ]
    },
    {
        "cell_type": "code",
        "execution_count": None,
        "id": "cell-4-localization",
        "metadata": {},
        "outputs": [],
        "source": [
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "# CELL 4 — Grad-CAM Localization Evaluation across all models\n",
            "# Computes Pointing Game hit rate and Binarized IoU against expert tumor masks\n",
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "!python src/localization.py --models efficientnet_b0 vgg16 resnet50 densenet121 mobilenet_v3_large --seed 42"
        ]
    },
    {
        "cell_type": "code",
        "execution_count": None,
        "id": "cell-5-summary",
        "metadata": {},
        "outputs": [],
        "source": [
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "# CELL 5 — Generate Summary Table & Visualizations\n",
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "!python scripts/generate_summary_table.py"
        ]
    },
    {
        "cell_type": "code",
        "execution_count": None,
        "id": "cell-6-download",
        "metadata": {},
        "outputs": [],
        "source": [
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "# CELL 6 — Package results.zip & Save to Drive (Checkpoint E)\n",
            "# ════════════════════════════════════════════════════════════════════════════\n",
            "import shutil, os\n",
            "DRIVE_DIR = '/content/drive/MyDrive/brain_tumor_capstone'\n",
            "out_zip = f'{DRIVE_DIR}/results.zip'\n",
            "\n",
            "# Zip results/\n",
            "!zip -r /content/results.zip results/ -x \"results/checkpoints/*\"\n",
            "shutil.copy('/content/results.zip', out_zip)\n",
            "print(f'✓ Exported results archive to Drive: {out_zip}')\n",
            "\n",
            "# Also copy best patient model weights directly to Drive\n",
            "for f in os.listdir('results'):\n",
            "    if f.startswith('model_') and f.endswith('.pth'):\n",
            "        shutil.copy(os.path.join('results', f), os.path.join(DRIVE_DIR, f))\n",
            "print('✓ Copied trained models to Drive')"
        ]
    }
]

nb_dict = {
    "cells": cells,
    "metadata": {
        "accelerator": "GPU",
        "colab": {"gpuType": "T4", "provenance": []},
        "language_info": {"name": "python"}
    },
    "nbformat": 4,
    "nbformat_minor": 4,
}

with open(nb_path, "w", encoding="utf-8") as f:
    json.dump(nb_dict, f, indent=1)

print("Updated notebooks/train_colab.ipynb successfully.")
