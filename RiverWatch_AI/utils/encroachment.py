"""Geospatial encroachment detection using GeoPandas, Shapely, and river protection boundaries."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import geopandas as gpd
import numpy as np
from shapely.geometry import box

from utils.geospatial import (
    estimate_metric_crs,
    find_matching_geo_files,
    gdf_to_geojson_file,
    mask_to_geodataframe,
)
from utils.preprocessing import PreprocessedImage
from utils.segmentation import PALETTE_RGB, SegmentationResult


@dataclass
class EncroachmentResult:
    """Geospatial encroachment outputs and data availability metadata."""

    encroached_polygons_count: int
    encroached_area_pct_of_builtup: float
    encroached_area_sq_meters: float | None
    official_boundary_available: bool
    boundary_source: str | None
    method_note: str
    overlay_png_path: str
    geojson_path: str


def _load_official_protection_boundary(
    boundaries_dir: Path, bounds_wgs84: list[float] | None
) -> tuple[gpd.GeoDataFrame | None, str | None]:
    """Load an official river protection boundary file overlapping the image bounds."""
    if bounds_wgs84 is None:
        return None, None

    files = find_matching_geo_files(boundaries_dir, (".geojson", ".json", ".shp", ".gpkg"))
    if not files:
        return None, None

    img_box = box(*bounds_wgs84)
    for bfile in files:
        try:
            gdf = gpd.read_file(bfile)
            if gdf.empty:
                continue
            if gdf.crs is None:
                gdf = gdf.set_crs("EPSG:4326")
            wgs = gdf.to_crs("EPSG:4326")
            hits = wgs[wgs.intersects(img_box)]
            if not hits.empty:
                return hits.copy(), bfile.name
        except Exception:
            continue
    return None, None


def detect_encroachment(
    preprocessed: PreprocessedImage,
    segmentation: SegmentationResult,
    boundaries_dir: Path,
    protection_buffer_m: float,
    overlay_png_path: Path,
    geojson_path: Path,
) -> EncroachmentResult:
    """Identify potential encroachment by intersecting built-up areas with river protection zones."""
    river_gdf = mask_to_geodataframe(
        segmentation.river_mask,
        transform=preprocessed.transform,
        crs_str=preprocessed.crs,
        min_area_px=25,
        label="river",
    )
    builtup_gdf = mask_to_geodataframe(
        segmentation.builtup_mask,
        transform=preprocessed.transform,
        crs_str=preprocessed.crs,
        min_area_px=16,
        label="built_up",
    )

    official_gdf, boundary_source = _load_official_protection_boundary(
        boundaries_dir, preprocessed.bounds_wgs84
    )

    encroached_gdf = gpd.GeoDataFrame({"label": [], "geometry": []}, crs=builtup_gdf.crs)
    encroached_sq_m: float | None = None
    method_note: str

    if not builtup_gdf.empty:
        if official_gdf is not None and preprocessed.is_georeferenced:
            metric_crs = estimate_metric_crs(preprocessed.crs, preprocessed.bounds_wgs84)
            built_m = builtup_gdf.to_crs(metric_crs)
            bound_m = official_gdf.to_crs(metric_crs)
            protected_union = bound_m.geometry.union_all()
            intersections = built_m.geometry.intersection(protected_union)
            valid_hits = intersections[~intersections.is_empty].copy()
            if not valid_hits.empty:
                encroached_sq_m = round(float(valid_hits.area.sum()), 2)
                encroached_gdf = gpd.GeoDataFrame(
                    {"label": ["potential_encroachment"] * len(valid_hits), "geometry": valid_hits},
                    crs=metric_crs,
                ).to_crs("EPSG:4326")
            else:
                encroached_sq_m = 0.0
            method_note = (
                f"Intersected U-Net built-up detections against official river protection "
                f"boundary ({boundary_source})."
            )
        elif not river_gdf.empty:
            if preprocessed.is_georeferenced:
                metric_crs = estimate_metric_crs(preprocessed.crs, preprocessed.bounds_wgs84)
                river_m = river_gdf.to_crs(metric_crs)
                built_m = builtup_gdf.to_crs(metric_crs)
                buffer_geom = river_m.geometry.buffer(protection_buffer_m).union_all()
                intersections = built_m.geometry.intersection(buffer_geom)
                valid_hits = intersections[~intersections.is_empty].copy()
                if not valid_hits.empty:
                    encroached_sq_m = round(float(valid_hits.area.sum()), 2)
                    encroached_gdf = gpd.GeoDataFrame(
                        {"label": ["potential_encroachment"] * len(valid_hits), "geometry": valid_hits},
                        crs=metric_crs,
                    ).to_crs("EPSG:4326")
                else:
                    encroached_sq_m = 0.0
                method_note = (
                    f"Official protection boundary unavailable in data/boundaries/. "
                    f"Computed preliminary {int(protection_buffer_m)}m geometric river buffer."
                )
            else:
                # Non-georeferenced image: pixel-space buffer around segmented river
                buffer_px = max(8, int(min(preprocessed.height, preprocessed.width) * 0.04))
                buffer_geom = river_gdf.geometry.buffer(buffer_px).union_all()
                intersections = builtup_gdf.geometry.intersection(buffer_geom)
                valid_hits = intersections[~intersections.is_empty].copy()
                if not valid_hits.empty:
                    encroached_gdf = gpd.GeoDataFrame(
                        {"label": ["potential_encroachment"] * len(valid_hits), "geometry": valid_hits},
                        crs=None,
                    )
                method_note = (
                    "Image is not georeferenced and no official protection boundary is available; "
                    f"computed pixel-space preliminary proximity buffer ({buffer_px} px)."
                )
        else:
            method_note = "No river channel polygons detected in segmentation output."
    else:
        method_note = (
            "No built-up structures detected by U-Net segmentation."
            if official_gdf is None
            else f"No built-up structures overlapped official boundary ({boundary_source})."
        )

    # Compute pixel-level encroachment ratio for visual overlay & summary stats
    kernel_size = max(11, (min(preprocessed.height, preprocessed.width) // 25) | 1)
    if preprocessed.pixel_size_meters:
        px_buf = max(3, int(round(protection_buffer_m / preprocessed.pixel_size_meters)))
        kernel_size = max(3, min(101, px_buf * 2 + 1))
    dilate_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
    river_zone = cv2.dilate(segmentation.river_mask, dilate_kernel)
    encroach_px_mask = (segmentation.builtup_mask > 0) & (river_zone > 0)

    builtup_px = int(np.sum(segmentation.builtup_mask > 0))
    encroach_px = int(np.sum(encroach_px_mask))
    encroach_pct = round((encroach_px / builtup_px) * 100.0, 2) if builtup_px > 0 else 0.0

    # Render PNG overlay strictly with palette colors: River (#123B5D), Encroachment (#DC4C4C)
    overlay_png_path.parent.mkdir(parents=True, exist_ok=True)
    vis = preprocessed.rgb_uint8.copy().astype(np.float32)
    r_mask = segmentation.river_mask > 0
    if np.any(r_mask):
        vis[r_mask] = 0.45 * vis[r_mask] + 0.55 * np.array(PALETTE_RGB["primary"], dtype=np.float32)
    if np.any(encroach_px_mask):
        vis[encroach_px_mask] = 0.25 * vis[encroach_px_mask] + 0.75 * np.array(
            PALETTE_RGB["error"], dtype=np.float32
        )
    cv2.imwrite(str(overlay_png_path), cv2.cvtColor(vis.astype(np.uint8), cv2.COLOR_RGB2BGR))

    gdf_to_geojson_file(
        encroached_gdf,
        geojson_path,
        properties_extra={
            "severity": "Potential Encroachment",
            "official_boundary_available": official_gdf is not None,
        },
    )

    return EncroachmentResult(
        encroached_polygons_count=int(len(encroached_gdf)),
        encroached_area_pct_of_builtup=encroach_pct,
        encroached_area_sq_meters=encroached_sq_m,
        official_boundary_available=official_gdf is not None,
        boundary_source=boundary_source,
        method_note=method_note,
        overlay_png_path=str(overlay_png_path),
        geojson_path=str(geojson_path),
    )
