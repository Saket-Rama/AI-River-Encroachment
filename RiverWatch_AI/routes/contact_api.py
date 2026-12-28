"""Government authority directory and contact submission API routes."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from extensions import limiter
from services.db import db_cursor

contact_api_bp = Blueprint("contact_api", __name__, url_prefix="/api/contact")


AUTHORITY_DIRECTORY = [
    {
        "division": "Central River & Floodplain Intelligence Directorate",
        "jurisdiction": "National Command & GIS Operations",
        "officer": "Chief Hydrological Monitoring Officer",
        "phone": "1800-11-4402 (24/7 Control Room)",
        "email": "controlroom@riverwatch-authority.gov",
    },
    {
        "division": "District Flood Response Unit — North Basin",
        "jurisdiction": "Upstream Catchments & Barrage Zones",
        "officer": "District Disaster Response Coordinator",
        "phone": "+91-11-2340-8810",
        "email": "northbasin.sdma@riverwatch-authority.gov",
    },
    {
        "division": "Urban Riparian Encroachment Enforcement Cell",
        "jurisdiction": "Metropolitan River Corridors & Floodways",
        "officer": "Senior Revenue & GIS Survey Officer",
        "phone": "+91-11-2340-8845",
        "email": "enforcement.gis@riverwatch-authority.gov",
    },
    {
        "division": "Lower Delta Early Warning & Evacuation Desk",
        "jurisdiction": "Downstream Floodplain & Coastal Confluence",
        "officer": "Regional Emergency Operations Director",
        "phone": "+91-11-2340-8890",
        "email": "deltaops.ddma@riverwatch-authority.gov",
    },
]


@contact_api_bp.get("/authorities")
def get_authorities():
    """Return official disaster-management and district authority contacts."""
    return jsonify({"authorities": AUTHORITY_DIRECTORY})


@contact_api_bp.post("/submit")
@limiter.limit("5 per minute")
def submit_contact_inquiry():
    """Persist a department or emergency coordination contact inquiry."""
    payload = request.get_json(silent=True) or {}
    sender_name = str(payload.get("sender_name", "")).strip()
    sender_email = str(payload.get("sender_email", "")).strip().lower()
    department = str(payload.get("department_or_district", "")).strip()
    urgency = str(payload.get("urgency", "Standard")).strip()
    subject = str(payload.get("subject", "")).strip()
    message = str(payload.get("message", "")).strip()

    if not all([sender_name, sender_email, department, subject, message]):
        return jsonify({"error": "All contact fields are required."}), 400
    if "@" not in sender_email:
        return jsonify({"error": "Please enter a valid official email address."}), 400
    if urgency not in {"Standard", "Priority", "Emergency"}:
        return jsonify({"error": "Invalid urgency classification."}), 400

    with db_cursor(commit=True) as cursor:
        cursor.execute(
            """
            INSERT INTO Contact_Inquiries (
                sender_name, sender_email, department_or_district,
                urgency, subject, message
            ) VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (sender_name, sender_email, department, urgency, subject, message),
        )
        inquiry_id = cursor.lastrowid

    return (
        jsonify(
            {
                "message": "Your submission has been logged with the Disaster Management Desk.",
                "ticket_id": f"RW-INQ-{inquiry_id}",
            }
        ),
        201,
    )
