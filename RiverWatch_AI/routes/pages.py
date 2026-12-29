"""HTML page routes for RiverWatch AI."""

from __future__ import annotations

from flask import Blueprint, g, redirect, render_template, request, url_for

from services.auth_service import login_required, role_required

pages_bp = Blueprint("pages", __name__)


@pages_bp.get("/")
def home_page():
    """Render the institutional RiverWatch AI Homepage."""
    return render_template("home.html", active_page="home")


@pages_bp.get("/login")
def login_page():
    """Render the user/employee sign-in and account creation page."""
    if g.get("current_user") is not None:
        return redirect(url_for("pages.analysis_page"))
    return render_template(
        "login.html",
        active_page="login",
        initial_mode="login",
        next_url=request.args.get("next", "/analysis"),
    )


@pages_bp.get("/register")
def register_page():
    """Render the create-account view directly."""
    if g.get("current_user") is not None:
        return redirect(url_for("pages.analysis_page"))
    return render_template(
        "login.html",
        active_page="login",
        initial_mode="register",
        next_url=request.args.get("next", "/analysis"),
    )


@pages_bp.get("/analysis")
@login_required
def analysis_page():
    """Render the authenticated satellite upload and analysis workspace."""
    return render_template("analysis.html", active_page="analysis")


@pages_bp.get("/results")
@pages_bp.get("/results/<int:analysis_id>")
@login_required
def results_page(analysis_id: int | None = None):
    """Render the AI encroachment & flood-risk results dashboard."""
    resolved_id = analysis_id if analysis_id is not None else request.args.get("id", type=int)
    return render_template("results.html", active_page="results", analysis_id=resolved_id)


@pages_bp.get("/contact")
def contact_page():
    """Render the government authority directory and emergency contact page."""
    return render_template("contact.html", active_page="contact")


@pages_bp.get("/admin")
@role_required("Administrator")
def admin_page():
    """Render the Administrator user, audit log, and record oversight dashboard."""
    return render_template("admin.html", active_page="admin")
