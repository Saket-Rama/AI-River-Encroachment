"""Satellite analysis, results retrieval, verification, and PDF report API routes."""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, current_app, g, jsonify, request, send_file

from services.analysis_service import execute_analysis_pipeline, get_analysis_detail
from services.auth_service import log_activity, login_required
from services.db import db_cursor
from services.report_service import generate_pdf_report
from services.upload_service import save_validated_upload
from utils.geospatial import RASTERIO_AVAILABLE, RASTERIO_IMPORT_ERROR, find_matching_geo_files
from utils.segmentation import check_tensorflow_runtime

analysis_api_bp = Blueprint("analysis_api", __name__, url_prefix="/api/analysis")


@analysis_api_bp.get("/system-status")
@login_required
def system_status():
    """Report real availability of trained U-Net model and supporting GIS layers."""
    model_path = Path(current_app.config["MODEL_PATH"])
    data_dir = Path(current_app.config["DATA_FOLDER"])
    dem_files = find_matching_geo_files(data_dir / "dem", (".tif", ".tiff"))
    boundary_files = find_matching_geo_files(
        data_dir / "boundaries", (".geojson", ".json", ".shp", ".gpkg")
    )
    rainfall_files = find_matching_geo_files(data_dir / "rainfall", (".json", ".csv"))
    tf_ok, tf_err = check_tensorflow_runtime()

    return jsonify(
        {
            "unet_model_available": model_path.exists() and model_path.is_file() and tf_ok,
            "unet_model_file_present": model_path.exists() and model_path.is_file(),
            "unet_model_path": str(model_path),
            "tensorflow_available": tf_ok,
            "tensorflow_error": tf_err,
            "rasterio_available": RASTERIO_AVAILABLE,
            "rasterio_error": RASTERIO_IMPORT_ERROR,
            "dem_files_count": len(dem_files),
            "boundary_files_count": len(boundary_files),
            "rainfall_files_count": len(rainfall_files),
        }
    )


@analysis_api_bp.post("/run")
@login_required
def run_analysis():
    """Upload a satellite image and execute the AI & GIS analysis pipeline."""
    locality = str(request.form.get("locality", "")).strip()
    rainfall_scenario = str(request.form.get("rainfall_scenario", "Moderate")).strip()
    file_storage = request.files.get("satellite_image")

    if not locality or len(locality) < 2:
        return jsonify({"error": "Please enter a valid locality, river corridor, or district name."}), 400

    try:
        saved_upload = save_validated_upload(file_storage)
        result = execute_analysis_pipeline(
            user_id=g.current_user["user_id"],
            analyst_name=g.current_user["full_name"],
            locality=locality,
            rainfall_scenario=rainfall_scenario,
            uploaded_image_path=saved_upload,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"Analysis pipeline error: {exc}"}), 500

    rec = result["record"]
    return (
        jsonify(
            {
                "analysis_id": rec["analysis_id"],
                "analysis_status": rec["analysis_status"],
                "model_available": result["metadata"].get("model_available", False),
                "redirect_url": f"/results/{rec['analysis_id']}",
            }
        ),
        201,
    )


@analysis_api_bp.get("/history")
@login_required
def list_history():
    """List analysis records permitted for the current user."""
    user = g.current_user
    with db_cursor(commit=False) as cursor:
        if user["role"] == "Administrator":
            cursor.execute(
                """
                SELECT ar.analysis_id, ar.locality, ar.analysis_date, ar.analysis_status,
                       ar.verification_status, u.full_name AS analyst_name, u.employee_id
                FROM Analysis_Records ar
                JOIN Users u ON ar.user_id = u.user_id
                ORDER BY ar.analysis_date DESC
                LIMIT 100
                """
            )
        else:
            cursor.execute(
                """
                SELECT ar.analysis_id, ar.locality, ar.analysis_date, ar.analysis_status,
                       ar.verification_status, u.full_name AS analyst_name, u.employee_id
                FROM Analysis_Records ar
                JOIN Users u ON ar.user_id = u.user_id
                WHERE ar.user_id = %s
                ORDER BY ar.analysis_date DESC
                LIMIT 100
                """,
                (user["user_id"],),
            )
        rows = cursor.fetchall()
    return jsonify({"records": rows})


@analysis_api_bp.get("/<int:analysis_id>")
@login_required
def get_analysis(analysis_id: int):
    """Fetch complete analysis details and authorized artifact URLs."""
    try:
        detail = get_analysis_detail(analysis_id, g.current_user)
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403

    if not detail:
        return jsonify({"error": "Analysis record not found."}), 404

    rec = detail["record"]
    meta = detail["metadata"]
    visuals = meta.get("visual_files", {})
    geojsons = meta.get("geojson_files", {})

    artifact_urls: dict[str, str | None] = {
        "preview": f"/api/analysis/{analysis_id}/artifact/preview" if visuals.get("preview_png") else None,
        "river": f"/api/analysis/{analysis_id}/artifact/river" if visuals.get("river_mask_png") else None,
        "builtup": f"/api/analysis/{analysis_id}/artifact/builtup" if visuals.get("builtup_mask_png") else None,
        "encroachment": f"/api/analysis/{analysis_id}/artifact/encroachment" if visuals.get("encroachment_png") else None,
        "flood_risk": f"/api/analysis/{analysis_id}/artifact/flood_risk" if visuals.get("flood_risk_png") else None,
        "encroachment_geojson": f"/api/analysis/{analysis_id}/artifact/encroachment_geojson" if geojsons.get("encroachment_geojson") else None,
        "flood_risk_geojson": f"/api/analysis/{analysis_id}/artifact/flood_risk_geojson" if geojsons.get("flood_risk_geojson") else None,
        "report_pdf": f"/api/analysis/{analysis_id}/report" if rec.get("report_path") else None,
    }

    return jsonify({"record": rec, "metadata": meta, "artifacts": artifact_urls})


@analysis_api_bp.get("/<int:analysis_id>/artifact/<string:kind>")
@login_required
def serve_artifact(analysis_id: int, kind: str):
    """Serve visual overlays or GeoJSON artifacts strictly to authorized users."""
    try:
        detail = get_analysis_detail(analysis_id, g.current_user)
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403

    if not detail:
        return jsonify({"error": "Analysis record not found."}), 404

    meta = detail["metadata"]
    mapping = {
        "preview": meta.get("visual_files", {}).get("preview_png"),
        "river": meta.get("visual_files", {}).get("river_mask_png"),
        "builtup": meta.get("visual_files", {}).get("builtup_mask_png"),
        "encroachment": meta.get("visual_files", {}).get("encroachment_png"),
        "flood_risk": meta.get("visual_files", {}).get("flood_risk_png"),
        "encroachment_geojson": meta.get("geojson_files", {}).get("encroachment_geojson"),
        "flood_risk_geojson": meta.get("geojson_files", {}).get("flood_risk_geojson"),
    }
    target = mapping.get(kind)
    if not target or not Path(target).exists():
        return jsonify({"error": f"Artifact '{kind}' is unavailable for this analysis."}), 404

    mimetype = "application/geo+json" if kind.endswith("geojson") else "image/png"
    return send_file(Path(target).resolve(), mimetype=mimetype)


@analysis_api_bp.get("/<int:analysis_id>/report")
@login_required
def download_report(analysis_id: int):
    """Download the official PDF assessment report."""
    try:
        detail = get_analysis_detail(analysis_id, g.current_user)
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403

    if not detail:
        return jsonify({"error": "Analysis record not found."}), 404

    rec = detail["record"]
    report_file = Path(rec["report_path"]) if rec.get("report_path") else None
    if not report_file or not report_file.exists():
        return jsonify({"error": "PDF report file not found."}), 404

    log_activity(g.current_user["user_id"], f"Downloaded PDF report for analysis #{analysis_id}")
    return send_file(
        report_file.resolve(),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"RiverWatch_AI_Report_{analysis_id}.pdf",
    )


@analysis_api_bp.post("/<int:analysis_id>/verify")
@login_required
def verify_analysis(analysis_id: int):
    """Record human field-verification status distinguishing verified findings from AI predictions."""
    try:
        detail = get_analysis_detail(analysis_id, g.current_user)
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403

    if not detail:
        return jsonify({"error": "Analysis record not found."}), 404

    payload = request.get_json(silent=True) or {}
    status = str(payload.get("verification_status", "")).strip()
    notes = str(payload.get("verification_notes", "")).strip()[:1000]
    if status not in {"Verified", "Disputed", "Pending Verification"}:
        return jsonify({"error": "Invalid verification status."}), 400

    with db_cursor(commit=True) as cursor:
        cursor.execute(
            """
            UPDATE Analysis_Records
            SET verification_status = %s,
                verified_by = %s,
                verified_at = CURRENT_TIMESTAMP,
                verification_notes = %s
            WHERE analysis_id = %s
            """,
            (status, g.current_user["user_id"], notes, analysis_id),
        )

    updated = get_analysis_detail(analysis_id, g.current_user)
    if updated and updated["record"].get("report_path"):
        generate_pdf_report(
            Path(updated["record"]["report_path"]),
            updated["record"],
            updated["metadata"],
        )

    log_activity(
        g.current_user["user_id"],
        f"Updated verification status for analysis #{analysis_id} to '{status}'",
    )
    return jsonify({"message": "Verification status updated.", "record": updated["record"] if updated else None})
