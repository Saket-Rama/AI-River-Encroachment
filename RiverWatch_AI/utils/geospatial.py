"""Geospatial helper functions using Rasterio, GeoPandas, Shapely, and PyProj."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import geopandas as gpd
import numpy as np
from pyproj import CRS
from shapely.geometry import Polygon, box, shape

try:
    import rasterio
    from rasterio.features import shapes as rasterio_shapes
    from rasterio.transform import Affine, from_bounds
    RASTERIO_AVAILABLE = True
    RASTERIO_IMPORT_ERROR: str | None = None
except Exception as exc:  # pragma: no cover - OS policy / missing native DLL
    rasterio = None  # type: ignore[assignment]
    rasterio_shapes = None  # type: ignore[assignment]
    Affine = Any  # type: ignore[assignment]
    from_bounds = None  # type: ignore[assignment]
    RASTERIO_AVAILABLE = False
    RASTERIO_IMPORT_ERROR = str(exc)


def estimate_metric_crs(crs_str: str | None, bounds_wgs84: list[float] | None) -> str:
    """Determine an appropriate metric CRS (UTM) for accurate meter-based distance/area."""
    if crs_str:
        try:
            parsed = CRS.from_user_input(crs_str)
            if parsed.is_projected:
                return parsed.to_string()
        except Exception:
            pass

    if bounds_wgs84 and len(bounds_wgs84) == 4:
        minx, miny, maxx, maxy = bounds_wgs84
        lon = (minx + maxx) / 2.0
        lat = (miny + maxy) / 2.0
        zone = int((lon + 180.0) / 6.0) + 1
        epsg = (32600 if lat >= 0 else 32700) + max(1, min(60, zone))
        return f"EPSG:{epsg}"

    return "EPSG:3857"


def mask_to_geodataframe(
    binary_mask: np.ndarray,
    transform: Any | None,
    crs_str: str | None,
    min_area_px: int = 16,
    label: str = "feature",
) -> gpd.GeoDataFrame:
    """Vectorize a binary raster mask (uint8 0/1) into a GeoDataFrame."""
    mask_u8 = (binary_mask > 0).astype(np.uint8)
    h, w = mask_u8.shape
    geoms = []

    if RASTERIO_AVAILABLE and rasterio_shapes is not None:
        if transform is None:
            transform = from_bounds(0.0, 0.0, float(w), float(h), w, h)
            crs_val = None
        else:
            crs_val = crs_str

        for geom_dict, val in rasterio_shapes(mask_u8, mask=(mask_u8 == 1), transform=transform):
            if val != 1:
                continue
            geom = shape(geom_dict)
            if not geom.is_valid:
                geom = geom.buffer(0)
            if not geom.is_empty:
                geoms.append(geom)
    else:
        # OpenCV contour vectorization fallback when rasterio DLL is unavailable
        crs_val = crs_str if transform is not None else None
        contours, _ = cv2.findContours(mask_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            if len(cnt) < 3:
                continue
            pts = cnt.squeeze(axis=1)
            if transform is not None:
                mapped = [transform * (float(px), float(py)) for px, py in pts]
            else:
                mapped = [(float(px), float(h - py)) for px, py in pts]
            poly = Polygon(mapped)
            if not poly.is_valid:
                poly = poly.buffer(0)
            if not poly.is_empty:
                geoms.append(poly)

    if not geoms:
        return gpd.GeoDataFrame({"label": [], "geometry": []}, crs=crs_val)

    gdf = gpd.GeoDataFrame({"label": [label] * len(geoms), "geometry": geoms}, crs=crs_val)

    if crs_val is None:
        gdf = gdf[gdf.geometry.area >= float(min_area_px)].copy()
    return gdf.reset_index(drop=True)


def compute_wgs84_bounds(
    width: int, height: int, transform: Affine | None, crs_str: str | None
) -> list[float] | None:
    """Compute [west, south, east, north] in EPSG:4326 if georeferenced."""
    if transform is None or not crs_str:
        return None
    left, top = transform * (0, 0)
    right, bottom = transform * (width, height)
    minx, maxx = min(left, right), max(left, right)
    miny, maxy = min(bottom, top), max(bottom, top)
    bbox_gdf = gpd.GeoDataFrame({"geometry": [box(minx, miny, maxx, maxy)]}, crs=crs_str)
    wgs = bbox_gdf.to_crs("EPSG:4326")
    b = wgs.total_bounds
    return [float(b[0]), float(b[1]), float(b[2]), float(b[3])]


def gdf_to_geojson_file(
    gdf: gpd.GeoDataFrame, output_path: Path, properties_extra: dict[str, Any] | None = None
) -> Path:
    """Serialize a GeoDataFrame to WGS84 GeoJSON (or local feature coordinates if non-georef)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    export_gdf = gdf.copy()
    if export_gdf.crs is not None:
        export_gdf = export_gdf.to_crs("EPSG:4326")
    if properties_extra:
        for k, v in properties_extra.items():
            export_gdf[k] = v

    if export_gdf.empty:
        payload = {"type": "FeatureCollection", "features": []}
        output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return output_path

    geojson_str = export_gdf.to_json()
    output_path.write_text(geojson_str, encoding="utf-8")
    return output_path


def find_matching_geo_files(directory: Path, extensions: tuple[str, ...]) -> list[Path]:
    """Return sorted geospatial files in a reference directory."""
    if not directory.exists():
        return []
    return sorted(
        p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in extensions
    )


def sample_dem_for_image(
    dem_dir: Path,
    bounds_wgs84: list[float] | None,
    target_shape: tuple[int, int],
) -> tuple[np.ndarray | None, dict[str, Any]]:
    """Sample a DEM GeoTIFF over image bounds if matching elevation data exists."""
    if bounds_wgs84 is None:
        return None, {
            "available": False,
            "reason": "Uploaded image is not georeferenced; DEM elevation lookup requires CRS/bounds.",
        }

    if not RASTERIO_AVAILABLE or rasterio is None:
        return None, {
            "available": False,
            "reason": f"Rasterio runtime unavailable for DEM GeoTIFF sampling ({RASTERIO_IMPORT_ERROR}).",
        }

    dem_files = find_matching_geo_files(dem_dir, (".tif", ".tiff"))
    if not dem_files:
        return None, {
            "available": False,
            "reason": "No DEM GeoTIFF files found in data/dem/.",
        }

    img_box = box(*bounds_wgs84)
    for dem_path in dem_files:
        try:
            with rasterio.open(dem_path) as src:
                if src.crs is None:
                    continue
                dem_wgs = gpd.GeoDataFrame(
                    {"geometry": [box(*src.bounds)]}, crs=src.crs
                ).to_crs("EPSG:4326")
                if not dem_wgs.geometry.iloc[0].intersects(img_box):
                    continue

                # Reproject image bounds into DEM CRS and read resampled window
                req_gdf = gpd.GeoDataFrame({"geometry": [img_box]}, crs="EPSG:4326").to_crs(src.crs)
                minx, miny, maxx, maxy = req_gdf.total_bounds
                win = rasterio.windows.from_bounds(minx, miny, maxx, maxy, transform=src.transform)
                arr = src.read(
                    1,
                    window=win,
                    out_shape=target_shape,
                    resampling=rasterio.enums.Resampling.bilinear,
                    boundless=True,
                    fill_value=np.nan,
                ).astype(np.float32)
                if np.all(np.isnan(arr)):
                    continue
                return arr, {
                    "available": True,
                    "source_file": dem_path.name,
                    "min_elevation_m": float(np.nanmin(arr)),
                    "max_elevation_m": float(np.nanmax(arr)),
                    "mean_elevation_m": float(np.nanmean(arr)),
                }
        except Exception:
            continue

    return None, {
        "available": False,
        "reason": "No DEM raster in data/dem/ covers the uploaded image bounds.",
    }
