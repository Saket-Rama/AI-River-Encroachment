"""Satellite image validation, geospatial metadata extraction, and preprocessing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from utils.geospatial import RASTERIO_AVAILABLE, RASTERIO_IMPORT_ERROR, compute_wgs84_bounds, rasterio


MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "tif": (b"II*\x00", b"MM\x00*"),
    "tiff": (b"II*\x00", b"MM\x00*"),
}


@dataclass
class PreprocessedImage:
    """Normalized image data and geospatial context ready for U-Net segmentation."""

    rgb_uint8: np.ndarray
    normalized_float: np.ndarray
    width: int
    height: int
    channels: int
    is_georeferenced: bool
    crs: str | None
    transform: Any
    bounds_wgs84: list[float] | None
    pixel_size_meters: float | None


def validate_image_file(file_path: Path, allowed_extensions: set[str]) -> str:
    """Verify file extension and binary magic header against supported image formats."""
    ext = file_path.suffix.lower().lstrip(".")
    if ext not in allowed_extensions:
        raise ValueError(f"Unsupported file extension '.{ext}'. Allowed: {sorted(allowed_extensions)}")

    with file_path.open("rb") as fh:
        header = fh.read(16)

    signatures = MAGIC_SIGNATURES.get(ext, ())
    if not any(header.startswith(sig) for sig in signatures):
        raise ValueError(f"File header does not match declared '.{ext}' satellite image format.")
    return ext


def _estimate_pixel_size_meters(transform: Any, crs_str: str | None, bounds_wgs84: list[float] | None) -> float | None:
    if transform is None or not crs_str:
        return None
    from pyproj import CRS

    parsed = CRS.from_user_input(crs_str)
    dx = abs(float(transform.a))
    dy = abs(float(transform.e))
    if parsed.is_projected:
        return float((dx + dy) / 2.0)
    if bounds_wgs84:
        mid_lat_rad = np.deg2rad((bounds_wgs84[1] + bounds_wgs84[3]) / 2.0)
        meters_per_deg_lat = 111132.92
        meters_per_deg_lon = 111412.84 * np.cos(mid_lat_rad)
        return float(((dx * meters_per_deg_lon) + (dy * meters_per_deg_lat)) / 2.0)
    return None


def _to_uint8_rgb(arr: np.ndarray) -> np.ndarray:
    """Scale uint16 / float satellite bands cleanly into uint8 RGB for visualization & RGB U-Net."""
    if arr.dtype == np.uint8:
        return arr
    arr_f = arr.astype(np.float32)
    out = np.zeros_like(arr_f, dtype=np.uint8)
    for ch in range(arr_f.shape[2]):
        band = arr_f[:, :, ch]
        valid = band[np.isfinite(band)]
        if valid.size == 0:
            continue
        p2, p98 = np.percentile(valid, (2, 98))
        if p98 <= p2:
            p2, p98 = float(np.min(valid)), float(np.max(valid))
        if p98 > p2:
            scaled = np.clip((band - p2) / (p98 - p2), 0.0, 1.0) * 255.0
            out[:, :, ch] = scaled.astype(np.uint8)
    return out


def preprocess_satellite_image(
    image_path: Path,
    allowed_extensions: set[str] | None = None,
) -> PreprocessedImage:
    """Load, validate, and normalize a GeoTIFF or optical RGB satellite image."""
    exts = allowed_extensions or {"tif", "tiff", "png", "jpg", "jpeg"}
    ext = validate_image_file(image_path, exts)

    crs_str: str | None = None
    transform: Any = None
    is_georef = False

    if ext in {"tif", "tiff"}:
        if not RASTERIO_AVAILABLE or rasterio is None:
            # Fallback to Pillow RGB decoding for non-CRS TIFF inspection when Rasterio DLL is blocked
            try:
                with Image.open(image_path) as pil_img:
                    rgb_uint8 = np.asarray(pil_img.convert("RGB"), dtype=np.uint8)
            except Exception as exc:
                raise RuntimeError(
                    f"GeoTIFF decoding requires Rasterio ({RASTERIO_IMPORT_ERROR}): {exc}"
                ) from exc
        else:
            with rasterio.open(image_path) as src:
                if src.count == 0 or src.width < 32 or src.height < 32:
                    raise ValueError("Satellite image dimensions are too small (minimum 32x32 pixels).")
                band_indices = [1, 2, 3] if src.count >= 3 else [1, 1, 1]
                data = src.read(band_indices)  # (3, H, W)
                raw_hwc = np.transpose(data, (1, 2, 0))
                rgb_uint8 = _to_uint8_rgb(raw_hwc)
                if src.crs is not None:
                    crs_str = src.crs.to_string()
                    transform = src.transform
                    is_georef = True
    else:
        with Image.open(image_path) as pil_img:
            pil_rgb = pil_img.convert("RGB")
            rgb_uint8 = np.asarray(pil_rgb, dtype=np.uint8)
            if rgb_uint8.shape[0] < 32 or rgb_uint8.shape[1] < 32:
                raise ValueError("Satellite image dimensions are too small (minimum 32x32 pixels).")

    h, w, c = rgb_uint8.shape
    bounds_wgs84 = compute_wgs84_bounds(w, h, transform, crs_str) if is_georef else None
    px_meters = _estimate_pixel_size_meters(transform, crs_str, bounds_wgs84)
    normalized = rgb_uint8.astype(np.float32) / 255.0

    return PreprocessedImage(
        rgb_uint8=rgb_uint8,
        normalized_float=normalized,
        width=w,
        height=h,
        channels=c,
        is_georeferenced=is_georef,
        crs=crs_str,
        transform=transform,
        bounds_wgs84=bounds_wgs84,
        pixel_size_meters=px_meters,
    )


def save_preview_png(rgb_uint8: np.ndarray, output_path: Path, max_dim: int = 1280) -> Path:
    """Save a web-ready PNG preview of the satellite image."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    h, w = rgb_uint8.shape[:2]
    scale = min(1.0, max_dim / float(max(h, w)))
    img = rgb_uint8
    if scale < 1.0:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    cv2.imwrite(str(output_path), bgr)
    return output_path
