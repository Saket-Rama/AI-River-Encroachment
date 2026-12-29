"""TensorFlow/Keras U-Net semantic segmentation integration for RiverWatch AI.

Land-cover class index contract:
    0: Barren land
    1: River
    2: Built-up area
    3: Vegetation
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from utils.preprocessing import PreprocessedImage


CLASS_BARREN = 0
CLASS_RIVER = 1
CLASS_BUILTUP = 2
CLASS_VEGETATION = 3

CLASS_LABELS = {
    CLASS_BARREN: "Barren Land",
    CLASS_RIVER: "River",
    CLASS_BUILTUP: "Built-up Area",
    CLASS_VEGETATION: "Vegetation",
}

# Strict approved palette RGB tuples for mask overlays
PALETTE_RGB = {
    "primary": (18, 59, 93),       # #123B5D
    "secondary": (22, 140, 140),   # #168C8C
    "text_primary": (23, 43, 58),  # #172B3A
    "text_secondary": (100, 116, 139),  # #64748B
    "border": (220, 228, 235),     # #DCE4EB
    "success": (22, 163, 106),     # #16A36A
    "warning": (233, 162, 59),     # #E9A23B
    "error": (220, 76, 76),        # #DC4C4C
}

_MODEL_CACHE: dict[str, tuple[float, Any]] = {}
_TF_RUNTIME_CHECK: tuple[bool, str | None] | None = None


class ModelUnavailableError(RuntimeError):
    """Raised when the trained TensorFlow/Keras U-Net model is missing or invalid."""


def check_tensorflow_runtime() -> tuple[bool, str | None]:
    """Check whether TensorFlow/Keras native runtime can be imported in this environment."""
    global _TF_RUNTIME_CHECK
    if _TF_RUNTIME_CHECK is not None:
        return _TF_RUNTIME_CHECK
    try:
        import tensorflow as _tf  # noqa: F401
        _TF_RUNTIME_CHECK = (True, None)
    except Exception as exc:
        _TF_RUNTIME_CHECK = (False, str(exc))
    return _TF_RUNTIME_CHECK


@dataclass
class SegmentationResult:
    """Outputs produced by U-Net land-cover segmentation."""

    class_map: np.ndarray
    river_mask: np.ndarray
    builtup_mask: np.ndarray
    vegetation_mask: np.ndarray
    barren_mask: np.ndarray
    mean_confidence: float
    class_percentages: dict[str, float]
    model_path: str


def load_unet_model(model_path: Path) -> Any:
    """Load and cache the Keras U-Net model, or raise ModelUnavailableError."""
    resolved = model_path.resolve()
    if not resolved.exists() or not resolved.is_file():
        raise ModelUnavailableError(
            f"Trained U-Net model file not found at '{model_path}'. "
            "Place a trained Keras model at models/unet_model.keras (or run models/train_unet.py) "
            "before executing segmentation."
        )

    tf_ok, tf_err = check_tensorflow_runtime()
    if not tf_ok:
        raise ModelUnavailableError(
            f"TensorFlow/Keras runtime unavailable in this environment: {tf_err}"
        )

    import tensorflow as tf

    mtime = resolved.stat().st_mtime
    cache_key = str(resolved)
    cached = _MODEL_CACHE.get(cache_key)
    if cached and cached[0] == mtime:
        return cached[1]

    try:
        model = tf.keras.models.load_model(str(resolved), compile=False)
    except Exception as exc:
        raise ModelUnavailableError(
            f"Failed to load U-Net model from '{model_path}': {exc}"
        ) from exc

    _MODEL_CACHE[cache_key] = (mtime, model)
    return model


def _infer_tile_size(model: Any, fallback: int = 256) -> int:
    input_shape = getattr(model, "input_shape", None)
    if isinstance(input_shape, list):
        input_shape = input_shape[0]
    if input_shape and len(input_shape) >= 3 and isinstance(input_shape[1], int):
        return int(input_shape[1])
    return fallback


def run_unet_segmentation(
    preprocessed: PreprocessedImage,
    model_path: Path,
    default_tile_size: int = 256,
) -> SegmentationResult:
    """Run tiled TensorFlow/Keras U-Net segmentation over a preprocessed satellite image."""
    model = load_unet_model(model_path)
    tile_size = _infer_tile_size(model, fallback=default_tile_size)

    img = preprocessed.normalized_float
    h, w, _ = img.shape

    pad_h = (tile_size - (h % tile_size)) % tile_size
    pad_w = (tile_size - (w % tile_size)) % tile_size
    padded = np.pad(img, ((0, pad_h), (0, pad_w), (0, 0)), mode="reflect")
    ph, pw, _ = padded.shape

    tiles = []
    coords = []
    for y in range(0, ph, tile_size):
        for x in range(0, pw, tile_size):
            tiles.append(padded[y : y + tile_size, x : x + tile_size, :])
            coords.append((y, x))

    batch = np.stack(tiles, axis=0)
    preds = model.predict(batch, batch_size=4, verbose=0)
    if preds.ndim != 4 or preds.shape[-1] < 3:
        raise ModelUnavailableError(
            f"Unexpected U-Net output shape {preds.shape}. Expected (N, H, W, 4) class probabilities."
        )

    num_classes = preds.shape[-1]
    prob_canvas = np.zeros((ph, pw, num_classes), dtype=np.float32)
    for idx, (y, x) in enumerate(coords):
        prob_canvas[y : y + tile_size, x : x + tile_size, :] = preds[idx]

    prob_cropped = prob_canvas[:h, :w, :]
    class_map = np.argmax(prob_cropped, axis=-1).astype(np.uint8)
    max_probs = np.max(prob_cropped, axis=-1)
    mean_confidence = float(np.mean(max_probs))

    # Post-process masks mildly to suppress single-pixel noise
    kernel = np.ones((3, 3), np.uint8)
    river_mask = cv2.morphologyEx((class_map == CLASS_RIVER).astype(np.uint8), cv2.MORPH_OPEN, kernel)
    builtup_mask = cv2.morphologyEx((class_map == CLASS_BUILTUP).astype(np.uint8), cv2.MORPH_OPEN, kernel)
    vegetation_mask = (class_map == CLASS_VEGETATION).astype(np.uint8)
    barren_mask = (class_map == CLASS_BARREN).astype(np.uint8)

    total_px = float(h * w)
    percentages = {
        "river": round((float(np.sum(river_mask)) / total_px) * 100.0, 2),
        "built_up": round((float(np.sum(builtup_mask)) / total_px) * 100.0, 2),
        "vegetation": round((float(np.sum(vegetation_mask)) / total_px) * 100.0, 2),
        "barren_land": round((float(np.sum(barren_mask)) / total_px) * 100.0, 2),
    }

    return SegmentationResult(
        class_map=class_map,
        river_mask=river_mask,
        builtup_mask=builtup_mask,
        vegetation_mask=vegetation_mask,
        barren_mask=barren_mask,
        mean_confidence=round(mean_confidence * 100.0, 2),
        class_percentages=percentages,
        model_path=str(model_path),
    )


def save_segmentation_visuals(
    rgb_uint8: np.ndarray,
    seg: SegmentationResult,
    river_out_path: Path,
    builtup_out_path: Path,
) -> dict[str, str]:
    """Render river and built-up segmentation overlays using strictly palette colors."""
    river_out_path.parent.mkdir(parents=True, exist_ok=True)
    builtup_out_path.parent.mkdir(parents=True, exist_ok=True)

    # River overlay: blend Secondary (#168C8C) and Primary (#123B5D) on river pixels
    river_vis = rgb_uint8.copy().astype(np.float32)
    r_mask = seg.river_mask > 0
    if np.any(r_mask):
        river_color = np.array(PALETTE_RGB["secondary"], dtype=np.float32)
        river_vis[r_mask] = 0.35 * river_vis[r_mask] + 0.65 * river_color
        # Crisp shoreline border in Primary (#123B5D)
        edges = cv2.Canny((seg.river_mask * 255).astype(np.uint8), 50, 150) > 0
        river_vis[edges] = np.array(PALETTE_RGB["primary"], dtype=np.float32)
    cv2.imwrite(str(river_out_path), cv2.cvtColor(river_vis.astype(np.uint8), cv2.COLOR_RGB2BGR))

    # Built-up overlay: blend Text Primary (#172B3A) & Warning (#E9A23B) highlight
    built_vis = rgb_uint8.copy().astype(np.float32)
    b_mask = seg.builtup_mask > 0
    if np.any(b_mask):
        built_color = np.array(PALETTE_RGB["warning"], dtype=np.float32)
        built_vis[b_mask] = 0.40 * built_vis[b_mask] + 0.60 * built_color
        b_edges = cv2.Canny((seg.builtup_mask * 255).astype(np.uint8), 50, 150) > 0
        built_vis[b_edges] = np.array(PALETTE_RGB["text_primary"], dtype=np.float32)
    cv2.imwrite(str(builtup_out_path), cv2.cvtColor(built_vis.astype(np.uint8), cv2.COLOR_RGB2BGR))

    return {
        "river_mask_png": str(river_out_path),
        "builtup_mask_png": str(builtup_out_path),
    }
