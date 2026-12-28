"""Automated tests for Layer 3 AI, GIS processing, and PDF reporting."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
import rasterio
from PIL import Image
from rasterio.transform import from_bounds

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from models.train_unet import build_unet  # noqa: E402
from services.report_service import generate_pdf_report  # noqa: E402
from utils.encroachment import detect_encroachment  # noqa: E402
from utils.flood_risk import assess_flood_risk  # noqa: E402
from utils.preprocessing import preprocess_satellite_image, validate_image_file  # noqa: E402
from utils.segmentation import (  # noqa: E402
    ModelUnavailableError,
    run_unet_segmentation,
    save_segmentation_visuals,
)


def test_magic_byte_validation_rejects_spoofed_file(tmp_path: Path) -> None:
    fake_png = tmp_path / "malicious.png"
    fake_png.write_text("not actually a png image", encoding="utf-8")
    with pytest.raises(ValueError, match="header does not match"):
        validate_image_file(fake_png, {"png", "jpg", "tif"})


def test_missing_unet_model_raises_model_unavailable(tmp_path: Path) -> None:
    img_path = tmp_path / "sample.png"
    Image.fromarray(np.zeros((128, 128, 3), dtype=np.uint8)).save(img_path)
    pre = preprocess_satellite_image(img_path)

    with pytest.raises(ModelUnavailableError):
        run_unet_segmentation(pre, model_path=tmp_path / "missing.keras")


def test_full_geotiff_unet_encroachment_flood_and_pdf_pipeline(tmp_path: Path) -> None:
    # 1. Create a valid georeferenced 3-band GeoTIFF (WGS84)
    tif_path = tmp_path / "corridor.tif"
    transform = from_bounds(77.20, 28.60, 77.22, 28.62, 128, 128)
    rgb = np.full((3, 128, 128), 110, dtype=np.uint8)
    rgb[:, 44:84, :] = 30  # dark river band
    with rasterio.open(
        tif_path,
        "w",
        driver="GTiff",
        height=128,
        width=128,
        count=3,
        dtype="uint8",
        crs="EPSG:4326",
        transform=transform,
    ) as dst:
        dst.write(rgb)

    pre = preprocess_satellite_image(tif_path)
    assert pre.is_georeferenced is True
    assert pre.bounds_wgs84 is not None

    # 2. Save a valid lightweight Keras U-Net fixture in tmp_path
    model_path = tmp_path / "unet_fixture.keras"
    model = build_unet(input_shape=(64, 64, 3), base_filters=4)
    model.save(model_path)

    seg = run_unet_segmentation(pre, model_path=model_path, default_tile_size=64)
    assert seg.class_map.shape == (128, 128)
    assert pytest.approx(sum(seg.class_percentages.values()), abs=1.5) == 100.0

    # Force a realistic deterministic river + built-up test overlap to exercise GeoPandas intersection
    seg.river_mask[:, :] = 0
    seg.river_mask[48:76, :] = 1
    seg.builtup_mask[:, :] = 0
    seg.builtup_mask[72:96, 30:70] = 1

    vis_paths = save_segmentation_visuals(
        pre.rgb_uint8,
        seg,
        tmp_path / "river.png",
        tmp_path / "builtup.png",
    )
    assert Path(vis_paths["river_mask_png"]).exists()

    # 3. Create synthetic official boundary + DEM + rainfall data under tmp_path/data/
    data_dir = tmp_path / "data"
    (data_dir / "boundaries").mkdir(parents=True)
    (data_dir / "dem").mkdir(parents=True)
    (data_dir / "rainfall").mkdir(parents=True)

    boundary_geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "Official Floodplain Zone"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[77.20, 28.605], [77.22, 28.605], [77.22, 28.615], [77.20, 28.615], [77.20, 28.605]]],
                },
            }
        ],
    }
    (data_dir / "boundaries" / "protected.geojson").write_text(
        json.dumps(boundary_geojson), encoding="utf-8"
    )

    # DEM GeoTIFF
    dem_arr = np.linspace(200.0, 230.0, 64 * 64, dtype=np.float32).reshape(64, 64)
    with rasterio.open(
        data_dir / "dem" / "test_dem.tif",
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_bounds(77.19, 28.59, 77.23, 28.63, 64, 64),
    ) as dst:
        dst.write(dem_arr, 1)

    (data_dir / "rainfall" / "history.json").write_text(
        json.dumps([{"locality": "Test Basin", "historical_flood_events": 3, "hydrological_runoff_index": 0.6}]),
        encoding="utf-8",
    )

    enc = detect_encroachment(
        preprocessed=pre,
        segmentation=seg,
        boundaries_dir=data_dir / "boundaries",
        protection_buffer_m=30.0,
        overlay_png_path=tmp_path / "encroach.png",
        geojson_path=tmp_path / "encroach.geojson",
    )
    assert enc.official_boundary_available is True
    assert enc.encroached_polygons_count >= 1
    assert Path(enc.overlay_png_path).exists()
    assert Path(enc.geojson_path).exists()

    risk = assess_flood_risk(
        preprocessed=pre,
        segmentation=seg,
        encroachment=enc,
        locality="Test Basin",
        rainfall_scenario="Heavy",
        data_dir=data_dir,
        overlay_png_path=tmp_path / "flood_risk.png",
        geojson_path=tmp_path / "flood_risk.geojson",
    )
    assert risk.data_availability["dem"]["available"] is True
    assert risk.data_availability["historical_flood"]["historical_flood_available"] is True
    total_risk = risk.high_risk_pct + risk.moderate_risk_pct + risk.low_risk_pct
    assert pytest.approx(total_risk, abs=0.2) == 100.0
    assert "not a validated hydrodynamic flood-inundation forecast" in risk.disclaimer.lower()

    pdf_path = generate_pdf_report(
        tmp_path / "report.pdf",
        analysis_record={
            "analysis_id": 42,
            "locality": "Test Basin",
            "analysis_date": "2026-12-28 20:30:00",
            "analyst_name": "Survey Officer",
            "analysis_status": "Completed",
            "verification_status": "Pending Verification",
        },
        metadata={
            "model_available": True,
            "is_georeferenced": True,
            "rainfall_scenario": "Heavy",
            "disclaimer": risk.disclaimer,
            "segmentation": {"class_percentages": seg.class_percentages},
            "encroachment": {
                "encroached_polygons_count": enc.encroached_polygons_count,
                "encroached_area_pct_of_builtup": enc.encroached_area_pct_of_builtup,
                "method_note": enc.method_note,
            },
            "flood_risk": {
                "high_risk_pct": risk.high_risk_pct,
                "moderate_risk_pct": risk.moderate_risk_pct,
                "low_risk_pct": risk.low_risk_pct,
            },
            "data_availability": risk.data_availability,
            "visual_files": {
                "river_mask_png": vis_paths["river_mask_png"],
                "encroachment_png": enc.overlay_png_path,
                "flood_risk_png": risk.overlay_png_path,
            },
        },
    )
    assert pdf_path.exists()
    assert pdf_path.read_bytes().startswith(b"%PDF-")
