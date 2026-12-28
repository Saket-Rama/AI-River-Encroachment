"""End-to-end orchestration for satellite upload analysis, MySQL persistence, and reporting."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from flask import current_app

from services.auth_service import log_activity
from services.db import db_cursor
from services.report_service import generate_pdf_report
from utils.encroachment import detect_encroachment
from utils.flood_risk import assess_flood_risk
from utils.preprocessing import preprocess_satellite_image, save_preview_png
from utils.segmentation import (
    ModelUnavailableError,
    run_unet_segmentation,
    save_segmentation_visuals,
)


def execute_analysis_pipeline(
    user_id: int,
    analyst_name: str,
    locality: str,
    rainfall_scenario: str,
    uploaded_image_path: Path,
) -> dict[str, Any]:
    """Run preprocessing -> U-Net -> encroachment -> flood risk -> PDF -> MySQL record."""
    job_key = uuid.uuid4().hex[:12]
    output_dir = Path(current_app.config["OUTPUT_FOLDER"]) / job_key
    output_dir.mkdir(parents=True, exist_ok=True)
    data_dir = Path(current_app.config["DATA_FOLDER"])
    model_path = Path(current_app.config["MODEL_PATH"])

    # 1. Preprocessing & metadata extraction
    preprocessed = preprocess_satellite_image(
        uploaded_image_path,
        allowed_extensions=set(current_app.config["ALLOWED_EXTENSIONS"]),
    )
    preview_path = save_preview_png(preprocessed.rgb_uint8, output_dir / "original_preview.png")

    metadata: dict[str, Any] = {
        "job_key": job_key,
        "locality": locality,
        "rainfall_scenario": rainfall_scenario,
        "image_dimensions": {"width": preprocessed.width, "height": preprocessed.height},
        "is_georeferenced": preprocessed.is_georeferenced,
        "crs": preprocessed.crs,
        "bounds_wgs84": preprocessed.bounds_wgs84,
        "pixel_size_meters": preprocessed.pixel_size_meters,
        "model_path": str(model_path),
        "visual_files": {"preview_png": str(preview_path)},
        "geojson_files": {},
        "disclaimer": (
            "PRELIMINARY RISK ASSESSMENT ONLY: A single satellite image cannot independently predict "
            "future flooding. Outputs distinguish probabilistic AI model detections from field-verified findings."
        ),
    }

    analysis_status = "Completed"
    encroachment_png: str | None = None
    flood_risk_png: str | None = None
    river_mask_png: str | None = None
    builtup_mask_png: str | None = None

    # 2. U-Net Semantic Segmentation (strictly no fake fallback predictions)
    try:
        seg = run_unet_segmentation(
            preprocessed,
            model_path=model_path,
            default_tile_size=int(current_app.config["UNET_TILE_SIZE"]),
        )
        seg_visuals = save_segmentation_visuals(
            preprocessed.rgb_uint8,
            seg,
            river_out_path=output_dir / "river_mask.png",
            builtup_out_path=output_dir / "builtup_mask.png",
        )
        river_mask_png = seg_visuals["river_mask_png"]
        builtup_mask_png = seg_visuals["builtup_mask_png"]
        metadata["model_available"] = True
        metadata["segmentation"] = {
            "mean_confidence_pct": seg.mean_confidence,
            "class_percentages": seg.class_percentages,
        }
        metadata["visual_files"].update(seg_visuals)

        # 3. Encroachment Detection
        enc = detect_encroachment(
            preprocessed=preprocessed,
            segmentation=seg,
            boundaries_dir=data_dir / "boundaries",
            protection_buffer_m=float(current_app.config["DEFAULT_PROTECTION_BUFFER_METERS"]),
            overlay_png_path=output_dir / "encroachment_overlay.png",
            geojson_path=output_dir / "encroachment.geojson",
        )
        encroachment_png = enc.overlay_png_path
        metadata["encroachment"] = {
            "encroached_polygons_count": enc.encroached_polygons_count,
            "encroached_area_pct_of_builtup": enc.encroached_area_pct_of_builtup,
            "encroached_area_sq_meters": enc.encroached_area_sq_meters,
            "official_boundary_available": enc.official_boundary_available,
            "boundary_source": enc.boundary_source,
            "method_note": enc.method_note,
        }
        metadata["visual_files"]["encroachment_png"] = enc.overlay_png_path
        metadata["geojson_files"]["encroachment_geojson"] = enc.geojson_path

        # 4. Separate Flood-Risk Assessment
        risk = assess_flood_risk(
            preprocessed=preprocessed,
            segmentation=seg,
            encroachment=enc,
            locality=locality,
            rainfall_scenario=rainfall_scenario,
            data_dir=data_dir,
            overlay_png_path=output_dir / "flood_risk_overlay.png",
            geojson_path=output_dir / "flood_risk.geojson",
        )
        flood_risk_png = risk.overlay_png_path
        metadata["flood_risk"] = {
            "high_risk_pct": risk.high_risk_pct,
            "moderate_risk_pct": risk.moderate_risk_pct,
            "low_risk_pct": risk.low_risk_pct,
            "rainfall_scenario": risk.rainfall_scenario,
        }
        metadata["data_availability"] = risk.data_availability
        metadata["disclaimer"] = risk.disclaimer
        metadata["visual_files"]["flood_risk_png"] = risk.overlay_png_path
        metadata["geojson_files"]["flood_risk_geojson"] = risk.geojson_path

        if not risk.data_availability["dem"]["available"] or not enc.official_boundary_available:
            analysis_status = "Partial Data"

    except ModelUnavailableError as exc:
        analysis_status = "Model Unavailable"
        metadata["model_available"] = False
        metadata["model_unavailable_reason"] = str(exc)
        metadata["data_availability"] = {
            "dem": {"available": False, "reason": "Skipped because U-Net model is unavailable."},
            "official_protection_boundary": {"available": False},
            "historical_flood": {"historical_flood_available": False},
        }

    metadata_json_path = output_dir / "metadata.json"
    metadata_json_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    report_path = output_dir / f"RiverWatch_Report_{job_key}.pdf"

    with db_cursor(commit=True) as cursor:
        cursor.execute(
            """
            INSERT INTO Analysis_Records (
                user_id, locality, uploaded_image_path, analysis_status,
                encroachment_result_path, flood_risk_result_path, report_path,
                river_mask_path, builtup_mask_path, metadata_json_path
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                user_id,
                locality,
                str(uploaded_image_path),
                analysis_status,
                encroachment_png,
                flood_risk_png,
                str(report_path),
                river_mask_png,
                builtup_mask_png,
                str(metadata_json_path),
            ),
        )
        analysis_id = cursor.lastrowid
        cursor.execute(
            "SELECT * FROM Analysis_Records WHERE analysis_id = %s",
            (analysis_id,),
        )
        record = cursor.fetchone()

    record["analyst_name"] = analyst_name
    generate_pdf_report(report_path, record, metadata)
    log_activity(user_id, f"Executed satellite analysis #{analysis_id} for '{locality}' ({analysis_status})")

    return {"record": record, "metadata": metadata}


def get_analysis_detail(analysis_id: int, requesting_user: dict[str, Any]) -> dict[str, Any] | None:
    """Fetch an Analysis_Record with metadata if caller is authorized."""
    with db_cursor(commit=False) as cursor:
        cursor.execute(
            """
            SELECT ar.*, u.full_name AS analyst_name, u.employee_id AS analyst_employee_id,
                   u.department AS analyst_department,
                   v.full_name AS verifier_name
            FROM Analysis_Records ar
            JOIN Users u ON ar.user_id = u.user_id
            LEFT JOIN Users v ON ar.verified_by = v.user_id
            WHERE ar.analysis_id = %s
            """,
            (analysis_id,),
        )
        record = cursor.fetchone()

    if not record:
        return None

    if requesting_user["role"] != "Administrator" and record["user_id"] != requesting_user["user_id"]:
        raise PermissionError("You do not have permission to view this analysis record.")

    meta: dict[str, Any] = {}
    meta_path = record.get("metadata_json_path")
    if meta_path and Path(meta_path).exists():
        meta = json.loads(Path(meta_path).read_text(encoding="utf-8"))

    return {"record": record, "metadata": meta}
