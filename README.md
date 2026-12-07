# Brain Tumor Detection & Classification: Patient-Disjoint Evaluation with Grad-CAM

A rigorous machine learning capstone project evaluating the effect of data leakage on brain tumor MRI classification using the Figshare (Cheng et al.) benchmark dataset.

---

## 📌 Research Overview & Key Findings

Many published studies on brain tumor MRI classification evaluate deep learning models using random slice-level splits. In such splits, different MRI slices from the **same patient** appear in both the training and test sets.

This project experimentally audits and evaluates this phenomenon with **EfficientNet-B0** under two identical protocols:
1. **Random Slice-Level Split (Common Practice):** Stratified 80/20 slice split.
2. **Patient-Disjoint Split (Leakage-Free Protocol):** Split by Patient ID (`GroupShuffleSplit`) with a programmatic assertion of **0** overlapping patients between train and test.

### 🔬 Empirical Results

| Metric | Random Split (Leaked) | Patient-Disjoint (Leakage-Free) | Difference / Drop |
|---|---|---|---|
| **Top-1 Accuracy** | **98.53%** | **94.93%** | **-3.60%** |
| **Macro F1 Score** | **0.9832** | **0.9320** | **-0.0512** |
| **ROC-AUC (Macro OvR)** | **0.9988** | **0.9951** | **-0.0037** |
| **Meningioma Recall** | 96.48% | 91.84% | -4.64% |
| **Glioma Recall** | 98.95% | 95.14% | -3.81% |
| **Pituitary Recall** | 99.46% | 96.02% | -3.44% |
| **Shared Patients in Test** | **194 patients** (613 slices) | **0 patients** (Verified) | — |

### 🎯 Grad-CAM Localization Analysis (Patient-Disjoint Test Set)
Grad-CAM heatmaps were compared against expert tumor ground-truth masks across 612 slices:
- **Pointing Game Hit Rate:** **15.52%** (peak attention falls inside the expert tumor mask)
- **Binarized-Heatmap IoU (p80 threshold):** **0.0587**
- **Interpretation:** While the classifier achieves ~95% patient-level accuracy, its coarse convolutional activations frequently utilize broader anatomical brain context rather than confining attention strictly within the segmented tumor boundary.

---

## 📂 Project Structure

```
brain-tumor-patient-split/
├── config.yaml                    # Single source of truth (hyperparameters & paths)
├── requirements.txt               # Pinned dependencies
├── README.md                      # Complete documentation
│
├── src/                           # Core ML pipeline
│   ├── data.py                    # .mat HDF5 loader, splits with PID assertions, PyTorch Dataset
│   ├── model.py                   # Pretrained EfficientNet-B0 with custom head
│   ├── train.py                   # Training loop with AMP, checkpoints, and resume support
│   ├── evaluate.py                # Evaluation metrics, ROC-AUC, confusion matrices
│   ├── gradcam.py                 # Grad-CAM heatmap generator targeting model.features[-1]
│   └── localization.py            # Pointing Game & Binarized IoU against expert masks
│
├── notebooks/
│   └── train_colab.ipynb          # End-to-end 8-cell Google Colab training notebook
│
├── backend/
│   └── app.py                     # Flask REST API (/health, /predict, /metrics)
│
├── frontend/                      # Minimal, Apple-inspired responsive interface
│   ├── index.html                 # 2 tabs: "Analyze" (upload & Grad-CAM) & "Study Results"
│   ├── style.css                  # Modern stylesheet
│   └── script.js                  # Frontend client & Chart.js visualizations
│
├── results/                       # Generated experimental outputs (weights .pth excluded from git)
│   ├── metrics.json               # Full evaluation and localization metrics
│   ├── summary_table.csv          # Multi-backbone comparison summary
│   ├── runs/                      # Per-backbone JSON run logs
│   └── debug/                     # Visual diagnostic overlays
│
├── paper/                         # Publication artifacts
│   ├── paper.md                   # Full IEEE-format paper draft with real numbers
│   ├── ieee_paper.tex             # LaTeX source for the IEEE paper
│   ├── references.bib             # BibTeX references
│   └── figures/                   # Publication-ready charts & visual grids
│       ├── accuracy_comparison.png
│       ├── confusion_matrices.png
│       ├── localization_comparison.png
│       └── gradcam_grid.png
│
└── scripts/
    ├── fill_paper.py              # Injects real metrics into paper.md
    └── generate_paper_figures.py  # Generates high-resolution figures for the paper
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
  - Real-time Chart.js interactive charts detailing the empirical **3.0% to 3.8% performance drop** across all architectures.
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

## 📄 Generating the Paper Draft & Figures

To refresh the paper with updated results and generate figures:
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
