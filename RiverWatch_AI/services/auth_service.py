"""Authentication, RBAC, session enforcement, and audit logging service."""

from __future__ import annotations

from functools import wraps
from typing import Any, Callable

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import g, jsonify, redirect, request, session, url_for

from services.db import db_cursor

_HASHER = PasswordHasher()


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash."""
    try:
        return _HASHER.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def log_activity(user_id: int, action: str) -> None:
    """Append an immutable entry to Activity_Logs."""
    safe_action = action.strip()[:495]
    with db_cursor(commit=True) as cursor:
        cursor.execute(
            "INSERT INTO Activity_Logs (user_id, action) VALUES (%s, %s)",
            (user_id, safe_action),
        )


def get_user_by_id(user_id: int) -> dict[str, Any] | None:
    """Fetch public-safe user record by user_id."""
    with db_cursor(commit=False) as cursor:
        cursor.execute(
            """
            SELECT user_id, employee_id, full_name, email, department, role, account_status, created_at
            FROM Users
            WHERE user_id = %s
            """,
            (user_id,),
        )
        return cursor.fetchone()


def authenticate_user(identifier: str, password: str) -> tuple[dict[str, Any] | None, str | None]:
    """Authenticate an employee by email or employee_id.

    Returns (user_dict, error_message).
    """
    cleaned = identifier.strip()
    if not cleaned or not password:
        return None, "Email / Employee ID and password are required."

    with db_cursor(commit=False) as cursor:
        cursor.execute(
            """
            SELECT user_id, employee_id, full_name, email, password_hash,
                   department, role, account_status, created_at
            FROM Users
            WHERE email = %s OR employee_id = %s
            LIMIT 1
            """,
            (cleaned, cleaned),
        )
        user = cursor.fetchone()

    if not user:
        return None, "Invalid email/ID or password. Please check your credentials or create an account."

    if user["account_status"] != "Active":
        log_activity(user["user_id"], "Blocked login attempt on deactivated account")
        return None, "This account has been deactivated. Contact your system administrator."

    if not verify_password(password, user["password_hash"]):
        log_activity(user["user_id"], "Failed login attempt (invalid password)")
        return None, "Invalid email/ID or password. Please check your credentials or create an account."

    safe_user = {k: v for k, v in user.items() if k != "password_hash"}
    return safe_user, None


def register_user(
    full_name: str,
    email: str,
    password: str,
    employee_id: str = "",
    department: str = "",
) -> tuple[dict[str, Any] | None, str | None, int]:
    """Register a new standard user/employee account with a regular email address.

    Returns (user_dict, error_message, http_status).
    """
    import uuid

    clean_name = full_name.strip()
    clean_email = email.strip().lower()
    clean_emp_id = employee_id.strip() or f"USR-{uuid.uuid4().hex[:6].upper()}"
    clean_dept = department.strip() or "General Operations"

    if not clean_name or not clean_email or not password:
        return None, "Full name, email address, and password are required.", 400
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        return None, "Please enter a valid email address.", 400
    if len(password) < 8:
        return None, "Password must be at least 8 characters long.", 400

    pw_hash = hash_password(password)

    with db_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT user_id FROM Users WHERE email = %s OR employee_id = %s LIMIT 1",
            (clean_email, clean_emp_id),
        )
        if cursor.fetchone():
            return None, "An account with this email or Employee ID already exists.", 409

        cursor.execute(
            """
            INSERT INTO Users (
                employee_id, full_name, email, password_hash,
                department, role, account_status
            ) VALUES (%s, %s, %s, %s, %s, 'Government Employee', 'Active')
            """,
            (clean_emp_id, clean_name, clean_email, pw_hash, clean_dept),
        )
        new_id = cursor.lastrowid
        cursor.execute(
            """
            SELECT user_id, employee_id, full_name, email, department, role, account_status, created_at
            FROM Users
            WHERE user_id = %s
            """,
            (new_id,),
        )
        created_user = cursor.fetchone()

    log_activity(new_id, f"Registered new user account ({clean_email})")
    return created_user, None, 201


def load_logged_in_user() -> None:
    """Flask before_request hook to validate active session & account status."""
    g.current_user = None
    user_id = session.get("user_id")
    if not user_id:
        return

    try:
        user = get_user_by_id(int(user_id))
    except Exception:
        user = None

    if not user or user["account_status"] != "Active":
        session.clear()
        return

    g.current_user = user


def _is_api_request() -> bool:
    return request.path.startswith("/api/")


def login_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Require an authenticated active session."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if g.get("current_user") is None:
            if _is_api_request():
                return jsonify({"error": "Authentication required."}), 401
            return redirect(url_for("pages.login_page", next=request.path))
        return fn(*args, **kwargs)

    return wrapper


def role_required(*allowed_roles: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Require authenticated user holding one of allowed_roles."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            user = g.get("current_user")
            if user is None:
                if _is_api_request():
                    return jsonify({"error": "Authentication required."}), 401
                return redirect(url_for("pages.login_page", next=request.path))
            if user["role"] not in allowed_roles:
                if _is_api_request():
                    return jsonify({"error": "Insufficient role permissions."}), 403
                return redirect(url_for("pages.home_page"))
            return fn(*args, **kwargs)

        return wrapper

    return decorator
