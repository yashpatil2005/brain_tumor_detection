"""
backend/app.py
──────────────
Flask REST API for Brain Tumor Classification & Grad-CAM Visualization.

Endpoints:
  GET  /health   -> Status and active model information
  GET  /models   -> List available trained models and specify default
  GET  /metrics  -> Serves summary_table.csv and metrics.json
  POST /predict  -> Predict MRI slice class + generate base64 Grad-CAM overlay
                    Accepts optional ?model=<name> query parameter.
"""

import io
import json
import logging
import os
import sys
import time
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from PIL import Image
import pandas as pd
import torch

# Ensure project root is importable
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.models import load_model, SUPPORTED_MODELS
from src.gradcam import predict_with_gradcam

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s")
log = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)

# Limit payload size to 10 MB
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg"}

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
RESULTS_DIR = PROJECT_ROOT / "results"
FRONTEND_DIR = PROJECT_ROOT / "frontend"
SAMPLES_DIR = PROJECT_ROOT / "samples"
METRICS_PATH = RESULTS_DIR / "metrics.json"
SUMMARY_CSV_PATH = RESULTS_DIR / "summary_table.csv"

# Model Metadata & Cache
MODEL_INFO = {
    "densenet121": {
        "title": "DenseNet-121",
        "params": "7.0M",
        "patient_acc": "95.8%",
        "macro_f1": "0.9439",
        "badge": "Top Patient Acc (95.8%)",
        "badge_type": "best",
        "description": "Dense layer feature reuse with optimal parameter efficiency and leading patient generalization.",
    },
    "efficientnet_b0": {
        "title": "EfficientNet-B0",
        "params": "4.0M",
        "patient_acc": "95.1%",
        "macro_f1": "0.9329",
        "badge": "Best Localization (16.3%)",
        "badge_type": "accent",
        "description": "Compound scaling architecture demonstrating highest attention overlap within ground-truth tumor masks.",
    },
    "resnet50": {
        "title": "ResNet-50",
        "params": "23.5M",
        "patient_acc": "94.6%",
        "macro_f1": "0.9283",
        "badge": "94.6% Patient Acc",
        "badge_type": "neutral",
        "description": "Standard deep residual learning backbone with skip connections and solid discrimination.",
    },
    "vgg16": {
        "title": "VGG-16",
        "params": "134.3M",
        "patient_acc": "93.3%",
        "macro_f1": "0.9137",
        "badge": "Highest Leakage Gap (3.8%)",
        "badge_type": "warn",
        "description": "Classical deep convolutional network exhibiting significant vulnerability to patient cranial memorization.",
    },
}

MODELS_CACHE = {}
DEFAULT_MODEL_NAME = "densenet121"  # Best validation score


def determine_best_model() -> str:
    """Read metrics.json / summary_table.csv to choose model with best validation accuracy."""
    try:
        if SUMMARY_CSV_PATH.exists():
            df = pd.read_csv(SUMMARY_CSV_PATH)
            if "patient_acc_mean" in df.columns:
                best_row = df.sort_values(by="patient_acc_mean", ascending=False).iloc[0]
                return str(best_row["model"])
        if METRICS_PATH.exists():
            data = json.loads(METRICS_PATH.read_text())
            runs = [r for r in data.get("runs", []) if r.get("split_type") == "patient"]
            if runs:
                # Rank by best_val_acc (never test set)
                runs.sort(key=lambda x: x.get("best_val_acc", 0.0), reverse=True)
                return str(runs[0].get("model", "densenet121"))
    except Exception as e:
        log.warning(f"Could not auto-determine best model: {e}")
    return "densenet121"


def get_model_path(model_name: str) -> Path:
    """Find checkpoint path for model_name."""
    # 1. Exact patient-split file
    p1 = RESULTS_DIR / f"model_{model_name}_patient_seed42.pth"
    if p1.exists():
        return p1
    # 2. Default model.pth if names match
    p2 = RESULTS_DIR / "model.pth"
    if p2.exists() and model_name == DEFAULT_MODEL_NAME:
        return p2
    return p1


def load_cached_model(model_name: str):
    """Retrieve model from cache or load from disk."""
    model_name = model_name.lower().strip()
    if model_name in MODELS_CACHE:
        return MODELS_CACHE[model_name]

    ckpt_path = get_model_path(model_name)
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Model checkpoint not found: {ckpt_path}")

    log.info(f"Loading {model_name} from {ckpt_path} on {DEVICE}...")
    model = load_model(model_name, str(ckpt_path), DEVICE, num_classes=3)
    MODELS_CACHE[model_name] = model
    return model


# Pre-warm default model at startup
DEFAULT_MODEL_NAME = determine_best_model()
try:
    load_cached_model(DEFAULT_MODEL_NAME)
    log.info(f"Default model '{DEFAULT_MODEL_NAME}' successfully loaded.")
except Exception as e:
    log.error(f"Failed to load default model '{DEFAULT_MODEL_NAME}': {e}")


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "device": str(DEVICE),
        "default_model": DEFAULT_MODEL_NAME,
        "loaded_models": list(MODELS_CACHE.keys()),
    })


@app.route("/models", methods=["GET"])
def list_models():
    """Returns available models, highlighting which ones have weights on disk and architectural metadata."""
    available = []
    for m in SUPPORTED_MODELS:
        path = get_model_path(m)
        meta = MODEL_INFO.get(m, {})
        available.append({
            "name": m,
            "title": meta.get("title", m),
            "available": path.exists(),
            "is_default": (m == DEFAULT_MODEL_NAME),
            "params": meta.get("params", "N/A"),
            "patient_acc": meta.get("patient_acc", "N/A"),
            "macro_f1": meta.get("macro_f1", "N/A"),
            "badge": meta.get("badge", ""),
            "badge_type": meta.get("badge_type", "neutral"),
            "description": meta.get("description", ""),
        })
    return jsonify({
        "default_model": DEFAULT_MODEL_NAME,
        "models": available,
    })


@app.route("/metrics", methods=["GET"])
def get_metrics():
    """Serves summary_table.csv data and raw metrics.json."""
    summary_data = []
    if SUMMARY_CSV_PATH.exists():
        df = pd.read_csv(SUMMARY_CSV_PATH)
        summary_data = df.to_dict(orient="records")

    raw_metrics = {}
    if METRICS_PATH.exists():
        raw_metrics = json.loads(METRICS_PATH.read_text())

    return jsonify({
        "summary_table": summary_data,
        "metrics": raw_metrics,
    })


@app.route("/samples", methods=["GET"])
def list_samples():
    """Returns metadata for pre-packaged clinical MRI verification test cases."""
    samples = [
        {
            "id": "pituitary",
            "name": "Pituitary Adenoma",
            "filename": "sample_pituitary.png",
            "ground_truth": "pituitary",
            "view": "Coronal T1-CE",
            "description": "T1-weighted contrast-enhanced coronal view exhibiting a well-defined sellar/suprasellar mass with pituitary fossa expansion.",
            "url": "/samples/sample_pituitary.png",
        },
        {
            "id": "meningioma",
            "name": "Meningioma",
            "filename": "sample_meningioma.png",
            "ground_truth": "meningioma",
            "view": "Sagittal T1-CE",
            "description": "T1-CE sagittal plane demonstrating dural-based extra-axial hemispheric mass with characteristic dural tail enhancement.",
            "url": "/samples/sample_meningioma.png",
        },
        {
            "id": "glioma",
            "name": "Glioma",
            "filename": "sample_glioma.png",
            "ground_truth": "glioma",
            "view": "Axial T1-CE",
            "description": "Axial T1-CE image showing high-grade infiltrative intra-axial lesion with peripheral ring enhancement and surrounding vasogenic edema.",
            "url": "/samples/sample_glioma.png",
        },
    ]
    return jsonify(samples)


@app.route("/samples/<path:filename>")
def serve_sample(filename):
    """Serves static sample MRI images."""
    if (SAMPLES_DIR / filename).exists():
        return send_from_directory(SAMPLES_DIR, filename)
    if (FRONTEND_DIR / "samples" / filename).exists():
        return send_from_directory(FRONTEND_DIR / "samples", filename)
    return jsonify({"error": f"Sample '{filename}' not found."}), 404


@app.route("/predict", methods=["POST"])
def predict():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded. Please upload an MRI image (PNG/JPG)."}), 400

    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "Empty filename."}), 400

    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        return jsonify({
            "error": f"Unsupported format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        }), 400

    # Model selection (query param ?model=name or default)
    model_name = request.args.get("model", DEFAULT_MODEL_NAME).lower().strip()
    if model_name not in SUPPORTED_MODELS:
        return jsonify({"error": f"Unknown model '{model_name}'. Choose from: {SUPPORTED_MODELS}"}), 400

    try:
        model = load_cached_model(model_name)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": f"Failed to load model '{model_name}': {str(e)}"}), 500

    try:
        start_time = time.perf_counter()
        image_bytes = file.read()
        pil_img = Image.open(io.BytesIO(image_bytes))
        result = predict_with_gradcam(model, model_name, pil_img, DEVICE)
        latency_ms = round((time.perf_counter() - start_time) * 1000, 1)

        result["latency_ms"] = latency_ms
        result["metadata"] = MODEL_INFO.get(model_name, {})
        return jsonify(result)
    except Exception as e:
        log.exception("Prediction failed")
        return jsonify({"error": f"Inference error: {str(e)}"}), 500


# ── Frontend Static Hosting ───────────────────────────────────────────────────

@app.route("/")
def serve_index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/<path:path>")
def serve_frontend_assets(path):
    if (FRONTEND_DIR / path).exists():
        return send_from_directory(FRONTEND_DIR, path)
    return jsonify({"error": f"Static asset '{path}' not found."}), 404


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    log.info(f"Starting Flask server on http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)
