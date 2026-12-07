# Brain Tumor Detection & Classification: Patient-Disjoint Evaluation with Grad-CAM

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.0%2B-EE4C2C.svg)](https://pytorch.org/)

A rigorous machine learning capstone project evaluating the effect of **patient-level data leakage** on brain tumor MRI classification across multiple CNN backbones using the Figshare (Cheng et al.) benchmark dataset (3,064 T1-CE MRI slices from 233 patients), paired with Grad-CAM explainability and a PACS-inspired web diagnostic workstation.

---

## 📄 Reports & Publication Artifacts

| Document | Description | Format |
|---|---|---|
| **Capstone Project Report** | Full B.Tech Capstone Report covering methodology, architecture, implementation, and results | [View PDF](Brain_Tumor_Capstone_Project_Report_Final.pdf) |
| **IEEE Research Paper** | Formatted IEEE conference-style paper on patient-disjoint evaluation & Grad-CAM localization | [View PDF](paper/IEEE_Brain_Tumor_Research_Paper.pdf) · [Markdown](paper/paper.md) · [LaTeX](paper/ieee_paper.tex) · [BibTeX](paper/references.bib) |

---

## 📌 Research Overview & Key Findings

Many published studies on brain tumor MRI classification evaluate deep learning models using random slice-level splits. In such splits, different 2D MRI slices from the **same patient** appear in both the training and test sets (**193 of 233 patients shared** in the random split).

This project experimentally audits this phenomenon across **DenseNet-121**, **EfficientNet-B0**, **ResNet-50**, and **VGG-16** under two identical protocols (seed `42`, identical hyperparameters):
1. **Random Slice-Level Split (Common Practice):** Stratified 80/20 slice split.
2. **Patient-Disjoint Split (Leakage-Free Protocol):** Split by Patient ID (`GroupShuffleSplit`) with a programmatic assertion of **0** overlapping patients between train, validation, and test sets.

### 🔬 Multi-Model Empirical Results

| Backbone | Random Split Acc (Leaked) | Patient-Disjoint Acc (Leakage-Free) | Leakage Gap | Patient Macro F1 | Patient ROC-AUC (Macro OvR) | Pointing Game Hit Rate | Binarized IoU (p80) |
|---|---|---|---|---|---|---|---|
| **DenseNet-121** | **98.69%** | **95.75%** | **-2.94 pp** | **0.9439** | **0.9956** | 12.25% *(9.0× chance)* | **0.0616** |
| **EfficientNet-B0** | 98.37% | 95.10% | -3.27 pp | 0.9329 | 0.9920 | **16.34%** *(12.0× chance)* | 0.0610 |
| **ResNet-50** | 97.88% | 94.61% | -3.27 pp | 0.9283 | 0.9930 | 13.07% *(9.6× chance)* | 0.0575 |
| **VGG-16** | 97.06% | 93.30% | -3.76 pp | 0.9137 | 0.9921 | 8.50% *(6.2× chance)* | 0.0310 |

> **Shared Patients in Test Set:** **193 patients** (Random Split, $N = 613$ slices) vs. **0 patients** (Patient-Disjoint Split, $N = 612$ slices, programmatically verified).  
> **MobileNet-V3 Large** was also benchmarked (`86.62%` random / `86.76%` patient-disjoint) and excluded from clinical deployment due to training instability on single-channel MRI slices.

---

## 📊 Experimental Graphs & Visualizations

### 1. Random vs. Patient-Disjoint Generalization Gap
Across all four CNN backbones, eliminating patient overlap produces a consistent **2.94 to 3.76 percentage-point** accuracy drop:

![Multi-Model Generalization: Random vs. Patient-Disjoint Evaluation](paper/figures/accuracy_comparison.png)

### 2. Confusion Matrices (DenseNet-121)
Comparison of test-set predictions on the leaked random split ($N = 613$) versus the leakage-free patient-disjoint split ($N = 612$):

![DenseNet-121 Confusion Matrices: Random vs. Patient-Disjoint Split](paper/figures/confusion_matrices.png)

### 3. Grad-CAM Localization vs. Chance Baseline
Because brain tumors occupy on average only **1.36%** of the slice area (`0.84%` for pituitary, `1.55%` for meningioma, `1.71%` for glioma), the empirical random chance baseline for the Pointing Game is **1.36%**. All evaluated models exceed chance by **6.2× to 12.0×**:

![Grad-CAM Localization on Patient-Disjoint Test Set vs. Chance Baseline](paper/figures/localization_comparison.png)

### 4. MRI Orientation & Ground-Truth Tumor Mask Alignment
Verification of 512×512 MRI slice orientation and expert tumor boundary masks across all three classes in the Cheng et al. Figshare dataset:

![Visual Verification of MRI Orientation and Expert Tumor Mask Alignment](paper/figures/gradcam_grid.png)

### 5. Sample MRI Slices & Grad-CAM Saliency Overlays
Representative test cases included in `samples/` and used in the web workstation's Quick Test Cases:

| Tumor Class | Original T1-CE MRI | Grad-CAM Saliency Overlay |
|---|---|---|
| **Glioma** *(Axial T1-CE)* | ![Glioma MRI](samples/sample_glioma.png) | ![Glioma Grad-CAM](samples/sample_glioma_gradcam.png) |
| **Meningioma** *(Sagittal/Axial T1-CE)* | ![Meningioma MRI](samples/sample_meningioma.png) | ![Meningioma Grad-CAM](samples/sample_meningioma_gradcam.png) |
| **Pituitary Adenoma** *(Coronal T1-CE)* | ![Pituitary MRI](samples/sample_pituitary.png) | ![Pituitary Grad-CAM](samples/sample_pituitary_gradcam.png) |

---

## 📂 Project Structure

```
brain-tumor-patient-split/
├── LICENSE                                        # MIT License
├── README.md                                      # Complete documentation & visual results
├── config.yaml                                    # Single source of truth (hyperparameters & paths)
├── requirements.txt                               # Pinned Python dependencies
├── Brain_Tumor_Capstone_Project_Report_Final.pdf  # Final Capstone Project Report
│
├── src/                           # Core ML pipeline
│   ├── data.py                    # .mat HDF5 loader, splits with PID assertions, PyTorch Dataset
│   ├── model.py                   # Model builder wrapper
│   ├── models.py                  # Multi-backbone loader (DenseNet-121, EfficientNet-B0, ResNet-50, VGG-16)
│   ├── train.py                   # Training loop with AMP, checkpoints, and resume support
│   ├── evaluate.py                # Evaluation metrics, ROC-AUC, confusion matrices
│   ├── gradcam.py                 # Grad-CAM heatmap generator
│   └── localization.py            # Pointing Game & Binarized IoU against expert masks
│
├── notebooks/
│   └── train_colab.ipynb          # End-to-end Google Colab training notebook
│
├── backend/
│   └── app.py                     # Flask REST API (/health, /models, /predict, /metrics, /samples)
│
├── frontend/                      # PACS-inspired responsive diagnostic web UI
│   ├── index.html                 # Multi-tab diagnostic workstation & study benchmark
│   ├── style.css                  # Dark/light radiology workstation theme
│   ├── script.js                  # Frontend client & Chart.js visualizations
│   └── samples/                   # Pre-packaged test case images
│
├── samples/                       # Sample MRI slices and Grad-CAM overlays
│
├── results/                       # Generated experimental outputs (weights .pth excluded from git)
│   ├── metrics.json               # Full evaluation and localization metrics
│   ├── summary_table.csv          # Multi-backbone comparison summary
│   ├── runs/                      # Per-backbone JSON run logs
│   └── debug/                     # Visual mask-alignment diagnostic overlays
│
├── paper/                         # Publication artifacts
│   ├── IEEE_Brain_Tumor_Research_Paper.pdf  # Compiled IEEE-format research paper
│   ├── paper.md                   # IEEE-format paper Markdown with real numbers
│   ├── ieee_paper.tex             # LaTeX source for the IEEE paper
│   ├── references.bib             # BibTeX references
│   └── figures/                   # Publication-ready charts & visual grids
│
├── tests/
│   └── test_data_orientation.py   # Unit tests for .mat loading & mask coordinate alignment
│
└── scripts/
    ├── fill_paper.py              # Injects real metrics into paper/paper.md
    ├── generate_paper_figures.py  # Generates high-resolution figures in paper/figures/
    └── generate_summary_table.py  # Builds results/summary_table.csv from run logs
```

---

## 🚀 Quickstart & Local Setup

### 1. Environment Installation
```bash
git clone https://github.com/yashpatil2005/BRAIN-TUMOR-DETECTION-AND-CLASSIFICATION-USING-MRI-IMAGES-A-PATIENT-DISJOINT-EVALUATION.git
cd BRAIN-TUMOR-DETECTION-AND-CLASSIFICATION-USING-MRI-IMAGES-A-PATIENT-DISJOINT-EVALUATION

# Recommended: create a virtual environment
python -m venv venv
# On Windows:
venv\Scripts\activate
# On Linux/macOS:
source venv/bin/activate

# Install requirements
pip install -r requirements.txt
```

### 2. Dataset & Model Weights Setup
1. Download the Figshare dataset (Cheng et al.): [Figshare dataset link](https://figshare.com/articles/dataset/brain_tumor_dataset/1512427) (or mirror).
2. Extract the `.mat` files into `data/raw/` (3,064 slices across 4 subfolders).
3. *(Optional for live `/predict` inference)* Train the models locally/on Colab (outputs saved to `results/model_<backbone>_patient_seed42.pth`), or place trained checkpoints into `results/`. Note: the Study Benchmark & Clinical Atlas tabs work directly from the included `results/metrics.json` and `results/summary_table.csv` even without `.pth` weights.

---

## 🔬 Running the Experiments

### Fast CPU Smoke-Test (Local Verification)
Verify that the full data loading, forward pass, backward pass, and checkpointing work locally in under 1 minute:
```bash
python src/train.py --split random --seed 42 --smoke --config config.yaml
```

### Full Training on Google Colab (Recommended for GPU)
1. Open Google Colab and upload `notebooks/train_colab.ipynb`.
2. Set Runtime > **Change runtime type** > **T4 GPU**.
3. Upload `project.zip` and the dataset zip to `MyDrive/brain_tumor_capstone/` in Google Drive.
4. Run the cells sequentially:
   - **Cell 1–2:** Environment setup and dataset verification.
   - **Cell 3–4:** Train Random Split and Patient-Disjoint Split (saves checkpoints every epoch).
   - **Cell 5–7:** Evaluate metrics, generate Grad-CAM overlays, and calculate Pointing Game / IoU localization.
   - **Cell 8:** Export `results.zip` back to Google Drive.

---

## 💻 Running the Modern Diagnostic Web Application

The platform features a modern, medical-grade diagnostic workstation UI inspired by clinical PACS systems:
- **Multi-Model Inference & Diagnostics:**
  - One-click **Quick Test Cases** (verified Figshare test cases for Pituitary Adenoma, Meningioma, and Glioma).
  - Comparative multi-backbone inference across **DenseNet-121**, **EfficientNet-B0**, **ResNet-50**, and **VGG-16**.
  - Multi-model consensus verdict and confidence breakdown.
  - Interactive **Grad-CAM Alpha Blend Slider** to continuously blend saliency heatmaps over anatomical brain slices.
- **PACS Heatmap Studio:**
  - Interactive **Split-Screen Wipe** divider to slide between raw MRI and explainability activations.
  - PACS Window/Level sliders for radiologic brightness, contrast, and image adjustments.
  - Clinical observation checklist and structured pathology impressions.
- **Study Benchmark & Leakage Audit:**
  - Real-time Chart.js interactive charts detailing the empirical **2.94 to 3.76 percentage-point performance drop** across all architectures.
  - Filterable multi-model comparison table and visual leakage explainer diagram.
- **Clinical Atlas & Printable Reports:**
  - Pathology guide with MRI hallmarks for each tumor class.
  - Single-click **Print / Export PDF Diagnostic Consultation Report**.
- **Dark/Light Theme:** Radiology Workstation Dark Mode & Clean Clinical Light Mode with local state persistence.

### 🚀 Quick Launch (Single Command)
Launch the Flask backend — which automatically serves the complete modern UI and APIs:
```bash
python backend/app.py
```
Open **`http://localhost:5000`** in your browser.

*(Alternatively, you can open `frontend/index.html` directly in your browser or serve via `cd frontend && python -m http.server 8000`)*

---

## 📄 Regenerating the Paper Draft & Figures

To refresh the paper with updated results and regenerate figures:
```bash
# 1. Fill real results from results/metrics.json into paper/paper.md
python scripts/fill_paper.py

# 2. Generate publication-ready figures in paper/figures/
python scripts/generate_paper_figures.py
```

---

## 📄 License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

---

## ⚖️ Ethics & Medical Disclaimer

> **Research prototype for educational use only. Not a medical device and not for clinical diagnosis.**  
> Predictions and Grad-CAM visual heatmaps produced by this software must not be used to direct medical intervention or replace expert clinical consultation with a board-certified radiologist.
