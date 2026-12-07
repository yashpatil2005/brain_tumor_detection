"""
src/models.py
─────────────
Model factory for multi-model brain tumor classification experiment:
Supported architectures (ImageNet pretrained via torchvision):
  - efficientnet_b0
  - vgg16
  - resnet50
  - densenet121
  - mobilenet_v3_large

Includes:
  - build(name, n_classes=3, dropout=0.3)
  - get_target_layer(model, name) for Grad-CAM
"""

import torch
import torch.nn as nn
from torchvision import models

SUPPORTED_MODELS = [
    "densenet121",
    "efficientnet_b0",
    "resnet50",
    "vgg16",
]


def build(name: str, n_classes: int = 3, dropout: float = 0.3) -> nn.Module:
    """
    Build torchvision model with pretrained ImageNet weights, replace classifier head
    with Dropout(p) -> Linear(in_features, n_classes).
    """
    name = name.lower().strip()
    if name not in SUPPORTED_MODELS:
        raise ValueError(f"Unsupported model '{name}'. Choose from: {SUPPORTED_MODELS}")

    if name == "efficientnet_b0":
        weights = models.EfficientNet_B0_Weights.IMAGENET1K_V1
        model = models.efficientnet_b0(weights=weights)
        in_features = model.classifier[1].in_features
        model.classifier = nn.Sequential(
            nn.Dropout(p=dropout, inplace=True),
            nn.Linear(in_features, n_classes),
        )

    elif name == "vgg16":
        weights = models.VGG16_Weights.IMAGENET1K_V1
        model = models.vgg16(weights=weights)
        # Disable in-place ReLUs to avoid corrupting Grad-CAM backward hooks
        for m in model.modules():
            if isinstance(m, nn.ReLU):
                m.inplace = False
        # vgg16 classifier has 7 layers: 0..6 (last linear is [6] with in_features=4096)
        in_features = model.classifier[6].in_features
        model.classifier[6] = nn.Sequential(
            nn.Dropout(p=dropout),
            nn.Linear(in_features, n_classes),
        )

    elif name == "resnet50":
        weights = models.ResNet50_Weights.IMAGENET1K_V2
        model = models.resnet50(weights=weights)
        in_features = model.fc.in_features
        model.fc = nn.Sequential(
            nn.Dropout(p=dropout),
            nn.Linear(in_features, n_classes),
        )

    elif name == "densenet121":
        weights = models.DenseNet121_Weights.IMAGENET1K_V1
        model = models.densenet121(weights=weights)
        in_features = model.classifier.in_features
        model.classifier = nn.Sequential(
            nn.Dropout(p=dropout),
            nn.Linear(in_features, n_classes),
        )

    elif name == "mobilenet_v3_large":
        weights = models.MobileNet_V3_Large_Weights.IMAGENET1K_V1
        model = models.mobilenet_v3_large(weights=weights)
        # classifier: [0] Linear, [1] Hardswish, [2] Dropout, [3] Linear
        in_features = model.classifier[3].in_features
        model.classifier[3] = nn.Sequential(
            nn.Dropout(p=dropout),
            nn.Linear(in_features, n_classes),
        )

    return model


def get_target_layer(model: nn.Module, model_name: str) -> nn.Module:
    """
    Return the correct Grad-CAM target layer per model architecture:
      - efficientnet_b0:    model.features[-1]
      - vgg16:              model.features[-1]
      - resnet50:           model.layer4[-1]
      - densenet121:        model.features.norm5
      - mobilenet_v3_large: model.features[-1]
    """
    name = model_name.lower().strip()
    if name == "efficientnet_b0":
        return model.features[-1]
    elif name == "vgg16":
        # features[26] (penultimate Conv2d in block 5) provides rich spatial localization
        # while avoiding the zero-padding edge artifact observed at features[28]
        return model.features[26]
    elif name == "resnet50":
        return model.layer4[-1]
    elif name == "densenet121":
        return model.features.norm5
    elif name == "mobilenet_v3_large":
        return model.features[-1]
    else:
        raise ValueError(f"Unknown target layer for model: {model_name}")


def load_model(
    model_name: str,
    checkpoint_path: str,
    device: torch.device,
    num_classes: int = 3,
    dropout: float = 0.3,
) -> nn.Module:
    """Load a trained model checkpoint."""
    model = build(model_name, n_classes=num_classes, dropout=dropout)
    ckpt = torch.load(checkpoint_path, map_location=device)
    state = ckpt.get("model_state_dict", ckpt)
    model.load_state_dict(state)
    model.to(device)
    model.eval()
    return model
