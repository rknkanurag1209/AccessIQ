"""Authentication and first-time administrator setup routes."""

from flask import Blueprint, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from db import db_transaction, get_connection, has_admin_account
from utils.security import (
    current_user_record,
    get_db_path,
    validate_code,
    validate_email,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.get("/setup-status")
def setup_status():
    """Report whether first-time administrator setup is required."""
    return jsonify({"needs_admin_setup": not has_admin_account(get_db_path())})


@auth_bp.post("/admin/setup")
def admin_first_time_setup():
    """
    Create the initial administrator account ONLY when no administrator exists yet.
    Once an admin exists, this endpoint permanently refuses further setup calls.
    """
    db_path = get_db_path()
    if has_admin_account(db_path):
        return (
            jsonify(
                {
                    "error": "Initial administrator setup is already completed. Please sign in."
                }
            ),
            403,
        )

    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not all([username, full_name, email, password]):
        return jsonify({"error": "Username, full name, email, and password are required."}), 400
    if not validate_code(username):
        return jsonify({"error": "Username must be 2-32 characters (letters, numbers, '-' or '_')."}), 400
    if not validate_email(email):
        return jsonify({"error": "Please enter a valid email address."}), 400
    if len(password) < 8:
        return jsonify({"error": "Administrator password must be at least 8 characters long."}), 400

    with db_transaction(db_path) as conn:
        # Re-check inside transaction to avoid race condition
        if conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0] > 0:
            return jsonify({"error": "Administrator account already exists."}), 403

        cur = conn.execute(
            """
            INSERT INTO admins (username, full_name, email, password_hash)
            VALUES (?, ?, ?, ?)
            """,
            (username, full_name, email, generate_password_hash(password)),
        )
        admin_id = cur.lastrowid

    session.clear()
    session["user_id"] = admin_id
    session["role"] = "admin"
    session["display_name"] = full_name

    return (
        jsonify(
            {
                "message": "Initial administrator account created and signed in.",
                "user": {
                    "id": admin_id,
                    "role": "admin",
                    "username": username,
                    "full_name": full_name,
                    "email": email,
                },
            }
        ),
        201,
    )


@auth_bp.get("/session")
def get_session_status():
    """Return the authenticated user's session profile and initial setup state."""
    needs_setup = not has_admin_account(get_db_path())
    user = current_user_record()
    if not user:
        return jsonify(
            {
                "authenticated": False,
                "user": None,
                "needs_admin_setup": needs_setup,
            }
        )
    return jsonify(
        {
            "authenticated": True,
            "user": user,
            "needs_admin_setup": needs_setup,
        }
    )


@auth_bp.post("/admin/login")
def admin_login():
    """Authenticate an administrator using username or email and password."""
    db_path = get_db_path()
    if not has_admin_account(db_path):
        return (
            jsonify(
                {
                    "error": "No administrator account exists yet. Complete first-time administrator setup first."
                }
            ),
            403,
        )

    data = request.get_json(silent=True) or {}
    identifier = (data.get("username") or data.get("identifier") or "").strip()
    password = data.get("password") or ""

    if not identifier or not password:
        return jsonify({"error": "Username/email and password are required."}), 400

    conn = get_connection(db_path)
    try:
        admin = conn.execute(
            """
            SELECT id, username, full_name, email, password_hash
            FROM admins
            WHERE LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?)
            """,
            (identifier, identifier),
        ).fetchone()
    finally:
        conn.close()

    if not admin or not check_password_hash(admin["password_hash"], password):
        return jsonify({"error": "Invalid administrator credentials."}), 401

    session.clear()
    session["user_id"] = admin["id"]
    session["role"] = "admin"
    session["display_name"] = admin["full_name"]

    return jsonify(
        {
            "message": "Administrator sign-in successful.",
            "user": {
                "id": admin["id"],
                "role": "admin",
                "username": admin["username"],
                "full_name": admin["full_name"],
                "email": admin["email"],
            },
        }
    )


@auth_bp.post("/employee/register")
def employee_register():
    """Register a new employee account in PENDING status awaiting admin approval."""
    data = request.get_json(silent=True) or {}
    employee_code = (data.get("employee_code") or "").strip().upper()
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    department = (data.get("department") or "").strip()
    job_role = (data.get("role") or data.get("job_role") or "").strip()
    password = data.get("password") or ""

    if not all([employee_code, full_name, email, department, job_role, password]):
        return jsonify({"error": "All registration fields are required."}), 400
    if not validate_code(employee_code):
        return (
            jsonify(
                {
                    "error": "Employee ID must be 2-32 characters (letters, numbers, '-' or '_')."
                }
            ),
            400,
        )
    if not validate_email(email):
        return jsonify({"error": "Please enter a valid email address."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters long."}), 400

    with db_transaction(get_db_path()) as conn:
        existing = conn.execute(
            """
            SELECT id FROM employees
            WHERE UPPER(employee_code) = ? OR LOWER(email) = ?
            """,
            (employee_code, email),
        ).fetchone()
        if existing:
            return (
                jsonify(
                    {
                        "error": "An employee with this Employee ID or email is already registered."
                    }
                ),
                409,
            )

        cursor = conn.execute(
            """
            INSERT INTO employees (
                employee_code, full_name, email, department, role,
                password_hash, registration_status, is_active
            )
            VALUES (?, ?, ?, ?, ?, ?, 'PENDING', 0)
            """,
            (
                employee_code,
                full_name,
                email,
                department,
                job_role,
                generate_password_hash(password),
            ),
        )
        new_id = cursor.lastrowid

    return (
        jsonify(
            {
                "message": "Registration submitted. An administrator must approve your account before you can sign in.",
                "employee_id": new_id,
                "employee_code": employee_code,
                "registration_status": "PENDING",
            }
        ),
        201,
    )


@auth_bp.post("/employee/login")
def employee_login():
    """Authenticate an approved and active employee."""
    data = request.get_json(silent=True) or {}
    identifier = (data.get("identifier") or data.get("employee_code") or "").strip()
    password = data.get("password") or ""

    if not identifier or not password:
        return jsonify({"error": "Employee ID/email and password are required."}), 400

    conn = get_connection(get_db_path())
    try:
        emp = conn.execute(
            """
            SELECT id, employee_code, full_name, email, department, role,
                   password_hash, registration_status, is_active
            FROM employees
            WHERE UPPER(employee_code) = UPPER(?) OR LOWER(email) = LOWER(?)
            """,
            (identifier, identifier),
        ).fetchone()
    finally:
        conn.close()

    if not emp or not check_password_hash(emp["password_hash"], password):
        return jsonify({"error": "Invalid employee credentials."}), 401

    if emp["registration_status"] == "PENDING":
        return jsonify({"error": "Your registration is pending administrator approval."}), 403
    if emp["registration_status"] == "REJECTED":
        return jsonify({"error": "Your registration request was rejected by an administrator."}), 403
    if emp["is_active"] != 1:
        return jsonify({"error": "Your employee account is inactive."}), 403

    session.clear()
    session["user_id"] = emp["id"]
    session["role"] = "employee"
    session["display_name"] = emp["full_name"]

    return jsonify(
        {
            "message": "Employee sign-in successful.",
            "user": {
                "id": emp["id"],
                "role": "employee",
                "employee_code": emp["employee_code"],
                "full_name": emp["full_name"],
                "email": emp["email"],
                "department": emp["department"],
                "job_role": emp["role"],
                "registration_status": emp["registration_status"],
                "is_active": emp["is_active"],
            },
        }
    )


@auth_bp.post("/logout")
def logout():
    """Clear the active session."""
    session.clear()
    return jsonify({"message": "Signed out."})
