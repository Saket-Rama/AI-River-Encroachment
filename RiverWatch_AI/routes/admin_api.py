"""Administrator REST API routes for user, role, audit log, and record oversight."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from services.auth_service import hash_password, log_activity, role_required
from services.db import db_cursor

admin_api_bp = Blueprint("admin_api", __name__, url_prefix="/api/admin")


@admin_api_bp.get("/users")
@role_required("Administrator")
def list_users():
    """List all provisioned employee and administrator accounts."""
    with db_cursor(commit=False) as cursor:
        cursor.execute(
            """
            SELECT user_id, employee_id, full_name, email, department, role, account_status, created_at
            FROM Users
            ORDER BY created_at DESC
            """
        )
        users = cursor.fetchall()
    return jsonify({"users": users})


@admin_api_bp.post("/users")
@role_required("Administrator")
def create_user():
    """Create a new employee or administrator account (admin-only provisioning)."""
    payload = request.get_json(silent=True) or {}
    employee_id = str(payload.get("employee_id", "")).strip()
    full_name = str(payload.get("full_name", "")).strip()
    email = str(payload.get("email", "")).strip().lower()
    department = str(payload.get("department", "")).strip()
    role = str(payload.get("role", "Government Employee")).strip()
    password = str(payload.get("password", ""))

    if not all([employee_id, full_name, email, department, password]):
        return jsonify({"error": "All employee fields and an initial password are required."}), 400
    if "@" not in email:
        return jsonify({"error": "Please enter a valid official email address."}), 400
    if len(password) < 10:
        return jsonify({"error": "Initial password must be at least 10 characters long."}), 400
    if role not in {"Administrator", "Government Employee"}:
        return jsonify({"error": "Invalid role selected."}), 400

    pw_hash = hash_password(password)
    try:
        with db_cursor(commit=True) as cursor:
            cursor.execute(
                "SELECT user_id FROM Users WHERE email = %s OR employee_id = %s",
                (email, employee_id),
            )
            if cursor.fetchone():
                return jsonify({"error": "An account with this email or Employee ID already exists."}), 409

            cursor.execute(
                """
                INSERT INTO Users (
                    employee_id, full_name, email, password_hash,
                    department, role, account_status
                ) VALUES (%s, %s, %s, %s, %s, %s, 'Active')
                """,
                (employee_id, full_name, email, pw_hash, department, role),
            )
            new_id = cursor.lastrowid
    except Exception as exc:
        return jsonify({"error": f"Unable to create user: {exc}"}), 500

    log_activity(
        g.current_user["user_id"],
        f"Provisioned {role} account '{employee_id}' ({email})",
    )
    return jsonify({"message": "Employee account created.", "user_id": new_id}), 201


@admin_api_bp.patch("/users/<int:target_user_id>")
@role_required("Administrator")
def update_user(target_user_id: int):
    """Update employee role, department, or Active/Deactivated status."""
    payload = request.get_json(silent=True) or {}
    new_role = payload.get("role")
    new_status = payload.get("account_status")
    new_dept = payload.get("department")

    if target_user_id == g.current_user["user_id"] and new_status == "Deactivated":
        return jsonify({"error": "Administrators cannot deactivate their own active session."}), 400

    updates = []
    params = []
    if new_role is not None:
        if new_role not in {"Administrator", "Government Employee"}:
            return jsonify({"error": "Invalid role specified."}), 400
        updates.append("role = %s")
        params.append(new_role)
    if new_status is not None:
        if new_status not in {"Active", "Deactivated"}:
            return jsonify({"error": "Invalid account status specified."}), 400
        updates.append("account_status = %s")
        params.append(new_status)
    if new_dept is not None:
        cleaned_dept = str(new_dept).strip()
        if not cleaned_dept:
            return jsonify({"error": "Department cannot be empty."}), 400
        updates.append("department = %s")
        params.append(cleaned_dept)

    if not updates:
        return jsonify({"error": "No valid fields supplied for update."}), 400

    params.append(target_user_id)
    with db_cursor(commit=True) as cursor:
        cursor.execute(f"UPDATE Users SET {', '.join(updates)} WHERE user_id = %s", tuple(params))
        if cursor.rowcount == 0:
            return jsonify({"error": "User account not found."}), 404

    log_activity(
        g.current_user["user_id"],
        f"Updated account #{target_user_id}: role={new_role or '-'}, status={new_status or '-'}",
    )
    return jsonify({"message": "User account updated successfully."})


@admin_api_bp.get("/logs")
@role_required("Administrator")
def list_activity_logs():
    """Return recent employee activity logs."""
    limit = min(250, max(10, request.args.get("limit", default=100, type=int)))
    with db_cursor(commit=False) as cursor:
        cursor.execute(
            """
            SELECT al.log_id, al.user_id, al.action, al.timestamp,
                   u.employee_id, u.full_name, u.role
            FROM Activity_Logs al
            JOIN Users u ON al.user_id = u.user_id
            ORDER BY al.timestamp DESC
            LIMIT %s
            """,
            (limit,),
        )
        logs = cursor.fetchall()
    return jsonify({"logs": logs})


@admin_api_bp.get("/analyses")
@role_required("Administrator")
def list_all_analyses():
    """Review all historical satellite analyses across departments."""
    with db_cursor(commit=False) as cursor:
        cursor.execute(
            """
            SELECT ar.analysis_id, ar.user_id, ar.locality, ar.analysis_date,
                   ar.analysis_status, ar.verification_status,
                   u.employee_id, u.full_name AS analyst_name, u.department
            FROM Analysis_Records ar
            JOIN Users u ON ar.user_id = u.user_id
            ORDER BY ar.analysis_date DESC
            LIMIT 200
            """
        )
        records = cursor.fetchall()
    return jsonify({"records": records})
