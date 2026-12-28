"""Official Government PDF Assessment Report generation using ReportLab."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


# Strict palette hex colors
COLOR_PRIMARY = colors.HexColor("#123B5D")
COLOR_SECONDARY = colors.HexColor("#168C8C")
COLOR_BG = colors.HexColor("#F4F7FA")
COLOR_SURFACE = colors.HexColor("#FFFFFF")
COLOR_TEXT_PRIMARY = colors.HexColor("#172B3A")
COLOR_TEXT_SECONDARY = colors.HexColor("#64748B")
COLOR_BORDER = colors.HexColor("#DCE4EB")
COLOR_SUCCESS = colors.HexColor("#16A36A")
COLOR_WARNING = colors.HexColor("#E9A23B")
COLOR_ERROR = colors.HexColor("#DC4C4C")


def generate_pdf_report(
    output_pdf_path: Path,
    analysis_record: dict[str, Any],
    metadata: dict[str, Any],
) -> Path:
    """Build a multi-section official PDF assessment report."""
    output_pdf_path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(output_pdf_path),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"RiverWatch AI Assessment #{analysis_record.get('analysis_id', '')}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "RWTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=16,
        leading=20,
        textColor=COLOR_SURFACE,
    )
    subtitle_style = ParagraphStyle(
        "RWSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=COLOR_BG,
    )
    section_style = ParagraphStyle(
        "RWSection",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=16,
        textColor=COLOR_PRIMARY,
        spaceBefore=10,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "RWBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=13.5,
        textColor=COLOR_TEXT_PRIMARY,
    )
    caption_style = ParagraphStyle(
        "RWCaption",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=11,
        textColor=COLOR_TEXT_SECONDARY,
    )

    elements: list[Any] = []

    # Header Banner
    header_table = Table(
        [
            [Paragraph("RIVERWATCH AI — OFFICIAL ASSESSMENT REPORT", title_style)],
            [
                Paragraph(
                    "River Encroachment & Preliminary Flood Vulnerability Decision-Support System",
                    subtitle_style,
                )
            ],
        ],
        colWidths=[178 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), COLOR_PRIMARY),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (0, 0), 10),
                ("BOTTOMPADDING", (0, 1), (0, 1), 10),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 8))

    # Analysis & Verification Metadata Table
    elements.append(Paragraph("1. Assessment Metadata & Verification Status", section_style))
    meta_rows = [
        ["Analysis ID", f"RW-{analysis_record.get('analysis_id', 'N/A')}", "Locality", str(analysis_record.get("locality", "N/A"))],
        ["Analysis Timestamp", str(analysis_record.get("analysis_date", "N/A")), "Submitted By", str(analysis_record.get("analyst_name", "Authorized Officer"))],
        ["Pipeline Status", str(analysis_record.get("analysis_status", "N/A")), "Verification Status", str(analysis_record.get("verification_status", "Pending Verification"))],
        ["Georeferenced", "Yes" if metadata.get("is_georeferenced") else "No (Pixel Space)", "Rainfall Scenario", str(metadata.get("rainfall_scenario", "Moderate"))],
    ]
    meta_table = Table(meta_rows, colWidths=[34 * mm, 55 * mm, 36 * mm, 53 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), COLOR_BG),
                ("BACKGROUND", (2, 0), (2, -1), COLOR_BG),
                ("TEXTCOLOR", (0, 0), (-1, -1), COLOR_TEXT_PRIMARY),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 8))

    # Mandatory Scientific Distinction Banner
    disclaimer_text = metadata.get(
        "disclaimer",
        "PRELIMINARY RISK ASSESSMENT: Model predictions are decision-support estimates and must be "
        "field-verified before legal or emergency enforcement. A single satellite image does not "
        "independently predict future flooding.",
    )
    disc_table = Table([[Paragraph(f"<b>IMPORTANT NOTICE:</b> {disclaimer_text}", body_style)]], colWidths=[178 * mm])
    disc_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), COLOR_BG),
                ("LINEBEFORE", (0, 0), (0, -1), 3, COLOR_WARNING),
                ("BOX", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                ("PADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(disc_table)
    elements.append(Spacer(1, 8))

    # Quantitative Results
    if metadata.get("model_available", False):
        seg = metadata.get("segmentation", {}).get("class_percentages", {})
        enc = metadata.get("encroachment", {})
        risk = metadata.get("flood_risk", {})

        elements.append(Paragraph("2. Segmentation & Encroachment Summary (AI Model Output)", section_style))
        seg_rows = [
            ["Metric", "Value", "Interpretation"],
            ["River Waterbody Coverage", f"{seg.get('river', 0)}%", "Segmented channel mask"],
            ["Built-Up Area Coverage", f"{seg.get('built_up', 0)}%", "Detected impervious structures"],
            ["Vegetation Coverage", f"{seg.get('vegetation', 0)}%", "Vegetated riparian / land cover"],
            ["Barren Land Coverage", f"{seg.get('barren_land', 0)}%", "Exposed soil / non-vegetated land"],
            ["Potential Encroachment Polygons", str(enc.get("encroached_polygons_count", 0)), str(enc.get("method_note", ""))],
            ["Built-Up Area Inside Buffer", f"{enc.get('encroached_area_pct_of_builtup', 0)}%", "Overlapping protection zone"],
        ]
        seg_table = Table(seg_rows, colWidths=[52 * mm, 30 * mm, 96 * mm])
        seg_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), COLOR_PRIMARY),
                    ("TEXTCOLOR", (0, 0), (-1, 0), COLOR_SURFACE),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("GRID", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        elements.append(seg_table)
        elements.append(Spacer(1, 8))

        elements.append(Paragraph("3. Preliminary Flood Vulnerability Breakdown", section_style))
        risk_rows = [
            ["Risk Category", "Area Share (%)", "Operational Guidance"],
            ["High Risk", f"{risk.get('high_risk_pct', 0)}%", "Immediate field survey & monitoring priority"],
            ["Moderate Risk", f"{risk.get('moderate_risk_pct', 0)}%", "Buffer regulation & drainage audit"],
            ["Low Risk", f"{risk.get('low_risk_pct', 0)}%", "Standard seasonal monitoring"],
        ]
        risk_table = Table(risk_rows, colWidths=[45 * mm, 35 * mm, 98 * mm])
        risk_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), COLOR_SECONDARY),
                    ("TEXTCOLOR", (0, 0), (-1, 0), COLOR_SURFACE),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("TEXTCOLOR", (0, 1), (0, 1), COLOR_ERROR),
                    ("TEXTCOLOR", (0, 2), (0, 2), COLOR_WARNING),
                    ("TEXTCOLOR", (0, 3), (0, 3), COLOR_SUCCESS),
                    ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("GRID", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        elements.append(risk_table)
        elements.append(Spacer(1, 10))
    else:
        elements.append(Paragraph("2. Model Availability Notice", section_style))
        elements.append(
            Paragraph(
                str(metadata.get("model_unavailable_reason", "Trained U-Net model is not yet available.")),
                body_style,
            )
        )
        elements.append(Spacer(1, 8))

    # Supporting Data Availability Audit
    avail = metadata.get("data_availability", {})
    elements.append(Paragraph("4. Supporting Geospatial Data Availability", section_style))
    avail_rows = [
        ["Dataset Layer", "Status", "Source / Note"],
        ["Trained U-Net Model", "Available" if metadata.get("model_available") else "Unavailable", str(metadata.get("model_path", "models/unet_model.keras"))],
        ["DEM Elevation Raster", "Available" if avail.get("dem", {}).get("available") else "Unavailable", str(avail.get("dem", {}).get("source_file") or avail.get("dem", {}).get("reason", "Not provided"))],
        ["Official Protection Boundary", "Available" if avail.get("official_protection_boundary", {}).get("available") else "Unavailable", str(avail.get("official_protection_boundary", {}).get("source_file") or "Fallback geometric proximity buffer used")],
        ["Historical Flood Records", "Available" if avail.get("historical_flood", {}).get("historical_flood_available") else "Unavailable", str(avail.get("historical_flood", {}).get("note", "Not provided"))],
    ]
    avail_table = Table(avail_rows, colWidths=[50 * mm, 28 * mm, 100 * mm])
    avail_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), COLOR_BG),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(avail_table)
    elements.append(Spacer(1, 10))

    # Visual Plates
    visual_paths = metadata.get("visual_files", {})
    plate_items: list[tuple[str, Path]] = []
    for title_label, key in (
        ("Original Satellite Input", "preview_png"),
        ("River Segmentation Mask", "river_mask_png"),
        ("Built-up Area Segmentation", "builtup_mask_png"),
        ("Potential Encroachment Overlay", "encroachment_png"),
        ("Preliminary Flood-Risk Overlay", "flood_risk_png"),
    ):
        raw_p = visual_paths.get(key)
        if raw_p and Path(raw_p).exists():
            plate_items.append((title_label, Path(raw_p)))

    if plate_items:
        elements.append(Paragraph("5. Visual Inspection Plates", section_style))
        grid_rows = []
        for idx in range(0, len(plate_items), 2):
            pair = plate_items[idx : idx + 2]
            row_cells = []
            for label_txt, img_path in pair:
                img_flow = RLImage(str(img_path), width=82 * mm, height=56 * mm, kind="proportional")
                row_cells.append([img_flow, Paragraph(label_txt, caption_style)])
            while len(row_cells) < 2:
                row_cells.append([Spacer(1, 1), Spacer(1, 1)])
            grid_rows.append(
                [
                    Table([[row_cells[0][0]], [row_cells[0][1]]], colWidths=[85 * mm]),
                    Table([[row_cells[1][0]], [row_cells[1][1]]], colWidths=[85 * mm]),
                ]
            )
        plates_table = Table(grid_rows, colWidths=[89 * mm, 89 * mm])
        plates_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
        elements.append(plates_table)

    doc.build(elements)
    return output_pdf_path
