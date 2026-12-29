"""Authentication, registration, and session REST API endpoints."""

from __future__ import annotations

from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, request, session
from flask_wtf.csrf import generate_csrf

from extensions import limiter
from services.auth_service import authenticate_user, log_activity, login_required, register_user

auth_api_bp = Blueprint("auth_api", __name__, url_prefix="/api/auth")


@auth_api_bp.get("/csrf-token")
def get_csrf_token():
    """Return an active CSRF token bound to the current Flask session."""
    return jsonify({"csrf_token": generate_csrf()})


@auth_api_bp.post("/register")
@limiter.limit("10 per minute")
def register():
    """Create a new user/employee account with a regular email and sign in."""
    payload = request.get_json(silent=True) or {}
    full_name = str(payload.get("full_name", ""))
    email = str(payload.get("email", ""))
    employee_id = str(payload.get("employee_id", ""))
    department = str(payload.get("department", ""))
    password = str(payload.get("password", ""))

    user, error_msg, status_code = register_user(
        full_name=full_name,
        email=email,
        password=password,
        employee_id=employee_id,
        department=department,
    )
    if error_msg or not user:
        return jsonify({"error": error_msg or "Unable to create account."}), status_code

    session.clear()
    session["user_id"] = user["user_id"]
    session.permanent = True
    current_app.permanent_session_lifetime = timedelta(
        minutes=int(current_app.config["SESSION_LIFETIME_MINUTES"])
    )

    return (
        jsonify(
            {
                "message": "Account created successfully.",
                "user": {
                    "user_id": user["user_id"],
                    "employee_id": user["employee_id"],
                    "full_name": user["full_name"],
                    "email": user["email"],
                    "department": user["department"],
                    "role": user["role"],
                },
            }
        ),
        201,
    )


@auth_api_bp.post("/login")
@limiter.limit("10 per minute")
def login():
    """Authenticate an active user or employee and establish a Flask session."""
    payload = request.get_json(silent=True) or {}
    identifier = str(payload.get("identifier", "")).strip()
    password = str(payload.get("password", ""))
    remember_me = bool(payload.get("remember_me", False))

    user, error_msg = authenticate_user(identifier, password)
    if error_msg or not user:
        return jsonify({"error": error_msg or "Authentication failed."}), 401

    session.clear()
    session["user_id"] = user["user_id"]
    session.permanent = True
    if remember_me:
        current_app.permanent_session_lifetime = timedelta(
            days=int(current_app.config["REMEMBER_ME_DAYS"])
        )
    else:
        current_app.permanent_session_lifetime = timedelta(
            minutes=int(current_app.config["SESSION_LIFETIME_MINUTES"])
        )

    log_activity(user["user_id"], "Signed in to RiverWatch AI")
    return jsonify(
        {
            "message": "Login successful.",
            "user": {
                "user_id": user["user_id"],
                "employee_id": user["employee_id"],
                "full_name": user["full_name"],
                "email": user["email"],
                "department": user["department"],
                "role": user["role"],
            },
        }
    )


@auth_api_bp.post("/logout")
@login_required
def logout():
    """Terminate the authenticated session and record logout activity."""
    user = g.current_user
    log_activity(user["user_id"], "Signed out of RiverWatch AI")
    session.clear()
    return jsonify({"message": "Logged out successfully."})


@auth_api_bp.get("/me")
def current_session_user():
    """Return the active authenticated user profile, if any."""
    user = g.get("current_user")
    if not user:
        return jsonify({"authenticated": False, "user": None}), 200
    return jsonify({"authenticated": True, "user": user}), 200
