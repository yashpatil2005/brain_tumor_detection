"""
src/gradcam.py
──────────────
Multi-model Grad-CAM generator and visualization engine.
Supports all 5 architectures:
  - efficientnet_b0
  - vgg16
  - resnet50
  - densenet121
  - mobilenet_v3_large
"""

import base64
import io
import logging
import sys
from pathlib import Path
from typing import Optional

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from PIL import Image
from pytorch_grad_cam import GradCAM
from pytorch_grad_cam.utils.image import show_cam_on_image
from pytorch_grad_cam.utils.model_targets import ClassifierOutputTarget
from torchvision import transforms

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.models import get_target_layer

log = logging.getLogger(__name__)

CLASS_NAMES = ["meningioma", "glioma", "pituitary"]
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD  = [0.229, 0.224, 0.225]


def get_cam(model: torch.nn.Module, model_name: str, device: torch.device) -> GradCAM:
    """Instantiate GradCAM with the model's architecture-specific target layer."""
    # Ensure in-place ReLUs are disabled so backward hooks receive intact activations
    for m in model.modules():
        if isinstance(m, torch.nn.ReLU):
            m.inplace = False
    target_layer = get_target_layer(model, model_name)
    return GradCAM(model=model, target_layers=[target_layer])


def tensor_to_rgb(image_tensor: torch.Tensor) -> np.ndarray:
    """De-normalize tensor (3, H, W) to float32 [0, 1] RGB array (H, W, 3)."""
    mean = torch.tensor(IMAGENET_MEAN).view(3, 1, 1)
    std  = torch.tensor(IMAGENET_STD).view(3, 1, 1)
    img = image_tensor.cpu() * std + mean
    return img.clamp(0, 1).permute(1, 2, 0).numpy()


def generate_heatmap(
    cam: GradCAM,
    image_tensor: torch.Tensor,
    target_class: Optional[int] = None,
) -> tuple:
    """
    Run GradCAM on input_tensor.
    Returns:
      heatmap: (H, W) float32 in [0, 1]
      overlay: (H, W, 3) uint8 RGB
      rgb_img: (H, W, 3) float32 in [0, 1]
    """
    targets = [ClassifierOutputTarget(target_class)] if target_class is not None else None
    heatmap = cam(input_tensor=image_tensor, targets=targets)[0]
    rgb_img = tensor_to_rgb(image_tensor.squeeze(0))
    overlay = show_cam_on_image(rgb_img, heatmap, use_rgb=True)
    return heatmap, overlay, rgb_img


def overlay_to_base64(overlay: np.ndarray) -> str:
    """Encode RGB numpy overlay to base64 PNG string."""
    pil_img = Image.fromarray(overlay)
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def predict_with_gradcam(
    model: torch.nn.Module,
    model_name: str,
    pil_image: Image.Image,
    device: torch.device,
) -> dict:
    """Inference + Grad-CAM generation for Flask backend."""
    preprocess = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])

    if pil_image.mode != "RGB":
        pil_image = pil_image.convert("RGB")

    img_tensor = preprocess(pil_image).unsqueeze(0).to(device)
    model.eval()
    cam = get_cam(model, model_name, device)

    with torch.no_grad():
        logits = model(img_tensor)
        probs = torch.softmax(logits, dim=1).cpu().numpy()[0]
        pred_label = int(np.argmax(probs))
        confidence = float(probs[pred_label])

    heatmap, overlay, _ = generate_heatmap(cam, img_tensor, target_class=pred_label)

    return {
        "model": model_name,
        "predicted_class": CLASS_NAMES[pred_label],
        "confidence": round(confidence, 4),
        "probabilities": {
            CLASS_NAMES[i]: round(float(p), 4) for i, p in enumerate(probs)
        },
        "gradcam_base64": overlay_to_base64(overlay),
    }
