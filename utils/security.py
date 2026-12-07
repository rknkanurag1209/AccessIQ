"""Authentication, RBAC decorators, and input validation helpers."""

from functools import wraps
import re
from typing import Any, Callable

from flask import current_app, jsonify, session

from db import get_connection

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{2,32}$")


def validate_email(email: str) -> bool:
    return bool(EMAIL_RE.match(email.strip()))


def validate_code(code: str) -> bool:
    return bool(CODE_RE.match(code.strip()))


def get_db_path() -> str:
    return str(current_app.config["DATABASE_PATH"])


def current_user_record() -> dict[str, Any] | None:
    """Resolve the active session user from SQLite, returning None if invalid."""
    user_id = session.get("user_id")
    role = session.get("role")
    if not user_id or role not in ("admin", "employee"):
        return None

    conn = get_connection(get_db_path())
    try:
        if role == "admin":
            row = conn.execute(
                "SELECT id, username, full_name, email FROM admins WHERE id = ?",
                (user_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "id": row["id"],
                "role": "admin",
                "username": row["username"],
                "full_name": row["full_name"],
                "email": row["email"],
            }

        row = conn.execute(
            """
            SELECT id, employee_code, full_name, email, department, role AS job_role,
                   registration_status, is_active
            FROM employees
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()
        if not row or row["registration_status"] != "APPROVED" or row["is_active"] != 1:
            return None
        return {
            "id": row["id"],
            "role": "employee",
            "employee_code": row["employee_code"],
            "full_name": row["full_name"],
            "email": row["email"],
            "department": row["department"],
            "job_role": row["job_role"],
            "registration_status": row["registration_status"],
            "is_active": row["is_active"],
        }
    finally:
        conn.close()


def login_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Require an authenticated admin or approved active employee."""
    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        user = current_user_record()
        if not user:
            session.clear()
            return jsonify({"error": "Authentication required."}), 401
        return fn(*args, **kwargs)

    return wrapper


def admin_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Require an authenticated administrator."""
    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        user = current_user_record()
        if not user:
            session.clear()
            return jsonify({"error": "Authentication required."}), 401
        if user["role"] != "admin":
            return jsonify({"error": "Administrator privileges required."}), 403
        return fn(*args, **kwargs)

    return wrapper


def employee_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Require an authenticated, approved, and active employee."""
    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        user = current_user_record()
        if not user:
            session.clear()
            return jsonify({"error": "Authentication required."}), 401
        if user["role"] != "employee":
            return jsonify({"error": "Employee account required."}), 403
        return fn(*args, **kwargs)

    return wrapper
