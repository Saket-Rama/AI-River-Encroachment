"""Automated tests for Layer 3 AI, GIS processing, and PDF reporting."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.report_service import generate_pdf_report  # noqa: E402
from utils.encroachment import detect_encroachment  # noqa: E402
from utils.flood_risk import assess_flood_risk  # noqa: E402
from utils.geospatial import RASTERIO_AVAILABLE, RASTERIO_IMPORT_ERROR  # noqa: E402
from utils.preprocessing import preprocess_satellite_image, validate_image_file  # noqa: E402
from utils.segmentation import (  # noqa: E402
    ModelUnavailableError,
    SegmentationResult,
    check_tensorflow_runtime,
    run_unet_segmentation,
    save_segmentation_visuals,
)

TF_AVAILABLE, TF_ERROR = check_tensorflow_runtime()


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


def test_geopandas_encroachment_flood_risk_and_pdf_with_png_input(tmp_path: Path) -> None:
    """Verify preprocessing, OpenCV+GeoPandas encroachment, flood risk, and ReportLab PDF."""
    img_arr = np.full((128, 128, 3), 120, dtype=np.uint8)
    img_arr[44:80, :, :] = [20, 60, 100]  # river band
    img_path = tmp_path / "corridor.png"
    Image.fromarray(img_arr).save(img_path)

    pre = preprocess_satellite_image(img_path)
    assert pre.width == 128 and pre.height == 128
    assert pre.is_georeferenced is False

    # Construct deterministic segmentation result structure
    class_map = np.zeros((128, 128), dtype=np.uint8)
    class_map[48:76, :] = 1  # River
    class_map[72:96, 30:70] = 2  # Built-up overlapping buffer
    class_map[10:40, :] = 3  # Vegetation

    seg = SegmentationResult(
        class_map=class_map,
        river_mask=(class_map == 1).astype(np.uint8),
        builtup_mask=(class_map == 2).astype(np.uint8),
        vegetation_mask=(class_map == 3).astype(np.uint8),
        barren_mask=(class_map == 0).astype(np.uint8),
        mean_confidence=91.5,
        class_percentages={"river": 21.88, "built_up": 7.5, "vegetation": 23.44, "barren_land": 47.18},
        model_path="test_fixture",
    )

    vis = save_segmentation_visuals(pre.rgb_uint8, seg, tmp_path / "river.png", tmp_path / "builtup.png")
    assert Path(vis["river_mask_png"]).exists()
    assert Path(vis["builtup_mask_png"]).exists()

    data_dir = tmp_path / "data"
    (data_dir / "boundaries").mkdir(parents=True)
    (data_dir / "dem").mkdir(parents=True)
    (data_dir / "rainfall").mkdir(parents=True)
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
    assert enc.official_boundary_available is False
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
    assert risk.data_availability["dem"]["available"] is False
    assert risk.data_availability["historical_flood"]["historical_flood_available"] is True
    assert pytest.approx(risk.high_risk_pct + risk.moderate_risk_pct + risk.low_risk_pct, abs=0.2) == 100.0
    assert "not a validated hydrodynamic flood-inundation forecast" in risk.disclaimer.lower()

    pdf_path = generate_pdf_report(
        tmp_path / "report.pdf",
        analysis_record={
            "analysis_id": 42,
            "locality": "Test Basin",
            "analysis_date": "2026-12-28 20:30:00",
            "analyst_name": "Survey Officer",
            "analysis_status": "Partial Data",
            "verification_status": "Pending Verification",
        },
        metadata={
            "model_available": True,
            "is_georeferenced": False,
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
                "river_mask_png": vis["river_mask_png"],
                "encroachment_png": enc.overlay_png_path,
                "flood_risk_png": risk.overlay_png_path,
            },
        },
    )
    assert pdf_path.exists()
    assert pdf_path.read_bytes().startswith(b"%PDF-")


@pytest.mark.skipif(
    not (TF_AVAILABLE and RASTERIO_AVAILABLE),
    reason=f"Requires TensorFlow & Rasterio native DLLs (TF={TF_ERROR}, Rasterio={RASTERIO_IMPORT_ERROR})",
)
def test_full_geotiff_unet_inference_end_to_end(tmp_path: Path) -> None:
    import rasterio
    from rasterio.transform import from_bounds
    from models.train_unet import build_unet

    tif_path = tmp_path / "corridor.tif"
    transform = from_bounds(77.20, 28.60, 77.22, 28.62, 128, 128)
    rgb = np.full((3, 128, 128), 110, dtype=np.uint8)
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
    model_path = tmp_path / "unet_fixture.keras"
    build_unet(input_shape=(64, 64, 3), base_filters=4).save(model_path)

    seg = run_unet_segmentation(pre, model_path=model_path, default_tile_size=64)
    assert seg.class_map.shape == (128, 128)
