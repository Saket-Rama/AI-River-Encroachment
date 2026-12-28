"""Separate multi-factor geospatial flood-risk assessment engine."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from utils.encroachment import EncroachmentResult
from utils.geospatial import gdf_to_geojson_file, mask_to_geodataframe, sample_dem_for_image
from utils.preprocessing import PreprocessedImage
from utils.segmentation import PALETTE_RGB, SegmentationResult


RAINFALL_SCENARIO_FACTORS: dict[str, tuple[float, str]] = {
    "Low": (0.15, "Seasonal Baseline (< 25 mm/day)"),
    "Moderate": (0.35, "Monsoon Moderate (25–75 mm/day)"),
    "Heavy": (0.65, "Heavy Cloudburst Alert (75–150 mm/day)"),
    "Extreme": (0.90, "Extreme Cyclonic / Spillway (> 150 mm/day)"),
}


@dataclass
class FloodRiskResult:
    """Outputs of the preliminary multi-factor flood-risk engine."""

    high_risk_pct: float
    moderate_risk_pct: float
    low_risk_pct: float
    rainfall_scenario: str
    data_availability: dict[str, Any]
    disclaimer: str
    overlay_png_path: str
    geojson_path: str


def _load_locality_rainfall_history(
    rainfall_dir: Path, locality: str
) -> dict[str, Any]:
    """Check data/rainfall/ for matching historical flood or hydrological metadata."""
    if not rainfall_dir.exists():
        return {
            "historical_flood_available": False,
            "hydrological_available": False,
            "historical_boost": 0.0,
            "source_file": None,
            "note": "No rainfall or historical flood records found in data/rainfall/.",
        }

    norm_locality = locality.strip().lower()
    for json_file in sorted(rainfall_dir.glob("*.json")):
        try:
            payload = json.loads(json_file.read_text(encoding="utf-8"))
            records = payload if isinstance(payload, list) else payload.get("localities", [])
            for rec in records:
                name = str(rec.get("locality", "")).strip().lower()
                if name and (name in norm_locality or norm_locality in name):
                    hist_events = int(rec.get("historical_flood_events", 0))
                    hydro_idx = float(rec.get("hydrological_runoff_index", 0.0))
                    boost = min(0.25, hist_events * 0.04 + hydro_idx * 0.15)
                    return {
                        "historical_flood_available": True,
                        "hydrological_available": "hydrological_runoff_index" in rec,
                        "historical_boost": boost,
                        "historical_flood_events": hist_events,
                        "source_file": json_file.name,
                        "note": f"Matched historical record in {json_file.name}.",
                    }
        except Exception:
            continue

    return {
        "historical_flood_available": False,
        "hydrological_available": False,
        "historical_boost": 0.0,
        "source_file": None,
        "note": f"No locality-specific historical flood record found for '{locality}'.",
    }


def assess_flood_risk(
    preprocessed: PreprocessedImage,
    segmentation: SegmentationResult,
    encroachment: EncroachmentResult,
    locality: str,
    rainfall_scenario: str,
    data_dir: Path,
    overlay_png_path: Path,
    geojson_path: Path,
) -> FloodRiskResult:
    """Compute preliminary High / Moderate / Low flood vulnerability zones."""
    scenario_key = rainfall_scenario if rainfall_scenario in RAINFALL_SCENARIO_FACTORS else "Moderate"
    rain_weight, rain_desc = RAINFALL_SCENARIO_FACTORS[scenario_key]

    h, w = preprocessed.height, preprocessed.width

    # 1. River proximity factor (0..1, 1 near/inside river)
    if np.any(segmentation.river_mask > 0):
        inv_river = (segmentation.river_mask == 0).astype(np.uint8)
        dist_px = cv2.distanceTransform(inv_river, cv2.DIST_L2, 5)
        if preprocessed.pixel_size_meters:
            dist_m = dist_px * preprocessed.pixel_size_meters
            proximity_score = np.exp(-dist_m / 180.0)
        else:
            scale_px = max(20.0, min(h, w) * 0.18)
            proximity_score = np.exp(-dist_px / scale_px)
    else:
        proximity_score = np.zeros((h, w), dtype=np.float32)

    # 2. Built-up / impervious runoff & encroachment factor
    impervious_score = segmentation.builtup_mask.astype(np.float32) * 0.30
    if encroachment.encroached_area_pct_of_builtup > 0:
        impervious_score = np.clip(
            impervious_score + (segmentation.builtup_mask.astype(np.float32) * proximity_score * 0.25),
            0.0,
            1.0,
        )

    # 3. DEM elevation & slope factor (only if matching GeoTIFF exists in data/dem/)
    dem_arr, dem_meta = sample_dem_for_image(data_dir / "dem", preprocessed.bounds_wgs84, (h, w))
    if dem_arr is not None:
        valid_dem = dem_arr[np.isfinite(dem_arr)]
        d_min, d_max = float(np.min(valid_dem)), float(np.max(valid_dem))
        if d_max > d_min:
            norm_elev = np.clip((dem_arr - d_min) / (d_max - d_min), 0.0, 1.0)
            low_lying_score = np.nan_to_num(1.0 - norm_elev, nan=0.4)
        else:
            low_lying_score = np.full((h, w), 0.4, dtype=np.float32)
        dem_weight = 0.25
    else:
        low_lying_score = np.zeros((h, w), dtype=np.float32)
        dem_weight = 0.0

    # 4. Rainfall intensity + historical flood lookup
    hist_meta = _load_locality_rainfall_history(data_dir / "rainfall", locality)
    hist_boost = float(hist_meta["historical_boost"])

    # Combine normalized weighted vulnerability score
    base_prox_weight = 0.50 if dem_weight > 0 else 0.65
    score = (
        base_prox_weight * proximity_score
        + 0.20 * impervious_score
        + dem_weight * low_lying_score
        + 0.15 * rain_weight
        + hist_boost
    )
    score = np.clip(score, 0.0, 1.0)

    # Classify zones: 3 = High, 2 = Moderate, 1 = Low
    risk_class = np.ones((h, w), dtype=np.uint8)
    risk_class[score >= 0.42] = 2
    risk_class[score >= 0.68] = 3

    total_px = float(h * w)
    high_pct = round((float(np.sum(risk_class == 3)) / total_px) * 100.0, 2)
    mod_pct = round((float(np.sum(risk_class == 2)) / total_px) * 100.0, 2)
    low_pct = round((float(np.sum(risk_class == 1)) / total_px) * 100.0, 2)

    # Render flood-risk overlay strictly using Error (#DC4C4C), Warning (#E9A23B), Success (#16A36A)
    overlay_png_path.parent.mkdir(parents=True, exist_ok=True)
    vis = preprocessed.rgb_uint8.copy().astype(np.float32)
    for level, color_key, alpha in (
        (1, "success", 0.30),
        (2, "warning", 0.50),
        (3, "error", 0.65),
    ):
        mask = risk_class == level
        if np.any(mask):
            vis[mask] = (1.0 - alpha) * vis[mask] + alpha * np.array(
                PALETTE_RGB[color_key], dtype=np.float32
            )
    cv2.imwrite(str(overlay_png_path), cv2.cvtColor(vis.astype(np.uint8), cv2.COLOR_RGB2BGR))

    # Export High & Moderate risk polygons to GeoJSON for Leaflet.js
    high_gdf = mask_to_geodataframe(
        (risk_class == 3).astype(np.uint8),
        preprocessed.transform,
        preprocessed.crs,
        min_area_px=36,
        label="High",
    )
    mod_gdf = mask_to_geodataframe(
        (risk_class == 2).astype(np.uint8),
        preprocessed.transform,
        preprocessed.crs,
        min_area_px=36,
        label="Moderate",
    )
    import pandas as pd

    combined = gpd_concat_safe(high_gdf, mod_gdf)
    gdf_to_geojson_file(combined, geojson_path)

    data_availability = {
        "dem": dem_meta,
        "rainfall_scenario": {"name": scenario_key, "description": rain_desc},
        "historical_flood": hist_meta,
        "official_protection_boundary": {
            "available": encroachment.official_boundary_available,
            "source_file": encroachment.boundary_source,
        },
    }

    disclaimer = (
        "PRELIMINARY RISK ASSESSMENT ONLY: A single satellite image cannot independently predict "
        "future flooding. This map represents a multi-factor vulnerability estimate combining U-Net "
        "land-cover segmentation, proximity, and available DEM/rainfall records—not a validated "
        "hydrodynamic flood-inundation forecast."
    )

    return FloodRiskResult(
        high_risk_pct=high_pct,
        moderate_risk_pct=mod_pct,
        low_risk_pct=low_pct,
        rainfall_scenario=scenario_key,
        data_availability=data_availability,
        disclaimer=disclaimer,
        overlay_png_path=str(overlay_png_path),
        geojson_path=str(geojson_path),
    )


def gpd_concat_safe(gdf_a: Any, gdf_b: Any) -> Any:
    """Safely concatenate two GeoDataFrames handling empty frames."""
    import geopandas as gpd
    import pandas as pd

    frames = [g for g in (gdf_a, gdf_b) if g is not None and not g.empty]
    if not frames:
        return gpd.GeoDataFrame({"label": [], "geometry": []}, crs=gdf_a.crs)
    return gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=frames[0].crs)
