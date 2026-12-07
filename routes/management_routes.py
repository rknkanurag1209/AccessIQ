"""Administrator management routes: employees, registration approval, files, and binary permissions."""

from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, session
from werkzeug.security import generate_password_hash

from db import db_transaction, get_connection
from engine.document_service import (
    FORMAT_LABELS,
    delete_stored_files,
    validate_and_save_upload,
)
from engine.repository import (
    load_organization_state,
    normalize_category,
    sync_expected_for_employee,
    sync_expected_for_file,
)
from engine.set_logic import evaluate_permissions
from utils.security import (
    admin_required,
    get_db_path,
    validate_code,
    validate_email,
)

management_bp = Blueprint("management", __name__, url_prefix="/api/management")


def _upload_root() -> Path:
    return Path(current_app.config["UPLOAD_FOLDER"])


@management_bp.get("/overview")
@admin_required
def get_overview():
    """Return live database metrics for the administrator header."""
    db_path = get_db_path()
    conn = get_connection(db_path)
    try:
        approved_employees = conn.execute(
            "SELECT COUNT(*) FROM employees WHERE registration_status = 'APPROVED' AND is_active = 1"
        ).fetchone()[0]
        pending_employees = conn.execute(
            "SELECT COUNT(*) FROM employees WHERE registration_status = 'PENDING'"
        ).fetchone()[0]
        total_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        history_count = conn.execute("SELECT COUNT(*) FROM permission_change_history").fetchone()[0]
    finally:
        conn.close()

    employees, files, actual_pairs, expected_pairs = load_organization_state(db_path)
    audit = evaluate_permissions(employees, files, actual_pairs, expected_pairs)
    summary = audit["summary"]

    return jsonify(
        {
            "approved_employees": approved_employees,
            "pending_registrations": pending_employees,
            "total_files": total_files,
            "extra_count": summary["extra_count"],
            "missing_count": summary["missing_count"],
            "match_count": summary["match_count"],
            "discrepancy_count": summary["extra_count"] + summary["missing_count"],
            "history_count": history_count,
        }
    )


@management_bp.get("/employees")
@admin_required
def list_employees():
    conn = get_connection(get_db_path())
    try:
        rows = conn.execute(
            """
            SELECT e.id, e.employee_code, e.full_name, e.email, e.department,
                   e.role, e.registration_status, e.is_active, e.created_at, e.approved_at,
                   (SELECT COUNT(*) FROM actual_permissions ap
                    WHERE ap.employee_id = e.id AND ap.has_access = 1) AS actual_count,
                   (SELECT COUNT(*) FROM expected_permissions ep
                    WHERE ep.employee_id = e.id AND ep.has_access = 1) AS expected_count
            FROM employees e
            ORDER BY
                CASE e.registration_status WHEN 'PENDING' THEN 0 WHEN 'APPROVED' THEN 1 ELSE 2 END,
                e.department,
                e.employee_code
            """
        ).fetchall()
        return jsonify({"employees": [dict(r) for r in rows]})
    finally:
        conn.close()


@management_bp.post("/employees")
@admin_required
def create_employee():
    data = request.get_json(silent=True) or {}
    employee_code = (data.get("employee_code") or "").strip().upper()
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    department = (data.get("department") or "").strip()
    role = (data.get("role") or "").strip()
    password = data.get("password") or ""

    if not all([employee_code, full_name, email, department, role, password]):
        return jsonify({"error": "All employee fields including password are required."}), 400
    if not validate_code(employee_code):
        return jsonify({"error": "Employee ID must be 2-32 alphanumeric/'-'/'_' characters."}), 400
    if not validate_email(email):
        return jsonify({"error": "Invalid email address."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters long."}), 400

    with db_transaction(get_db_path()) as conn:
        dup = conn.execute(
            "SELECT id FROM employees WHERE UPPER(employee_code) = ? OR LOWER(email) = ?",
            (employee_code, email),
        ).fetchone()
        if dup:
            return jsonify({"error": "Employee ID or email already exists."}), 409

        cur = conn.execute(
            """
            INSERT INTO employees (
                employee_code, full_name, email, department, role,
                password_hash, registration_status, is_active, approved_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'APPROVED', 1, CURRENT_TIMESTAMP)
            """,
            (
                employee_code,
                full_name,
                email,
                department,
                role,
                generate_password_hash(password),
            ),
        )
        new_id = cur.lastrowid
        sync_expected_for_employee(conn, new_id)

    return jsonify({"message": "Employee created successfully.", "id": new_id}), 201


@management_bp.put("/employees/<int:emp_id>")
@admin_required
def update_employee(emp_id: int):
    data = request.get_json(silent=True) or {}
    employee_code = (data.get("employee_code") or "").strip().upper()
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    department = (data.get("department") or "").strip()
    role = (data.get("role") or "").strip()
    is_active = 1 if int(data.get("is_active", 1)) == 1 else 0
    new_password = data.get("password") or ""

    if not all([employee_code, full_name, email, department, role]):
        return jsonify({"error": "Employee ID, name, email, department, and role are required."}), 400
    if not validate_code(employee_code):
        return jsonify({"error": "Employee ID must be 2-32 alphanumeric/'-'/'_' characters."}), 400
    if not validate_email(email):
        return jsonify({"error": "Invalid email address."}), 400
    if new_password and len(new_password) < 6:
        return jsonify({"error": "New password must be at least 6 characters."}), 400

    with db_transaction(get_db_path()) as conn:
        existing = conn.execute("SELECT id FROM employees WHERE id = ?", (emp_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Employee not found."}), 404

        dup = conn.execute(
            """
            SELECT id FROM employees
            WHERE (UPPER(employee_code) = ? OR LOWER(email) = ?) AND id != ?
            """,
            (employee_code, email, emp_id),
        ).fetchone()
        if dup:
            return jsonify({"error": "Another employee already uses that Employee ID or email."}), 409

        if new_password:
            conn.execute(
                """
                UPDATE employees
                SET employee_code = ?, full_name = ?, email = ?, department = ?,
                    role = ?, is_active = ?, password_hash = ?
                WHERE id = ?
                """,
                (
                    employee_code,
                    full_name,
                    email,
                    department,
                    role,
                    is_active,
                    generate_password_hash(new_password),
                    emp_id,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE employees
                SET employee_code = ?, full_name = ?, email = ?, department = ?,
                    role = ?, is_active = ?
                WHERE id = ?
                """,
                (employee_code, full_name, email, department, role, is_active, emp_id),
            )
        sync_expected_for_employee(conn, emp_id)

    return jsonify({"message": "Employee updated successfully."})


@management_bp.post("/employees/<int:emp_id>/status")
@admin_required
def update_employee_registration_status(emp_id: int):
    """Approve or reject an employee registration."""
    data = request.get_json(silent=True) or {}
    decision = (data.get("status") or "").strip().upper()
    if decision not in ("APPROVED", "REJECTED"):
        return jsonify({"error": "Status must be APPROVED or REJECTED."}), 400

    with db_transaction(get_db_path()) as conn:
        emp = conn.execute("SELECT id FROM employees WHERE id = ?", (emp_id,)).fetchone()
        if not emp:
            return jsonify({"error": "Employee not found."}), 404

        if decision == "APPROVED":
            conn.execute(
                """
                UPDATE employees
                SET registration_status = 'APPROVED',
                    is_active = 1,
                    approved_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (emp_id,),
            )
        else:
            conn.execute(
                """
                UPDATE employees
                SET registration_status = 'REJECTED',
                    is_active = 0
                WHERE id = ?
                """,
                (emp_id,),
            )
        sync_expected_for_employee(conn, emp_id)

    return jsonify({"message": f"Employee registration marked as {decision}."})


@management_bp.delete("/employees/<int:emp_id>")
@admin_required
def delete_employee(emp_id: int):
    with db_transaction(get_db_path()) as conn:
        cur = conn.execute("DELETE FROM employees WHERE id = ?", (emp_id,))
        if cur.rowcount == 0:
            return jsonify({"error": "Employee not found."}), 404
    return jsonify({"message": "Employee record deleted."})


@management_bp.get("/files")
@admin_required
def list_files():
    conn = get_connection(get_db_path())
    try:
        rows = conn.execute(
            """
            SELECT f.id, f.file_code, f.title, f.category, f.department,
                   f.description, f.original_filename,
                   f.file_extension, f.file_size, f.mime_type, f.created_at,
                   (SELECT COUNT(*) FROM actual_permissions ap
                    WHERE ap.file_id = f.id AND ap.has_access = 1) AS actual_users_count,
                   (SELECT COUNT(*) FROM expected_permissions ep
                    WHERE ep.file_id = f.id AND ep.has_access = 1) AS expected_users_count
            FROM files f
            ORDER BY f.category, f.department, f.file_code
            """
        ).fetchall()
        files = []
        for r in rows:
            item = dict(r)
            item["format_label"] = FORMAT_LABELS.get(item["file_extension"], item["file_extension"])
            files.append(item)
        return jsonify({"files": files})
    finally:
        conn.close()


@management_bp.post("/files")
@admin_required
def upload_file():
    file_code = (request.form.get("file_code") or "").strip().upper()
    title = (request.form.get("title") or "").strip()
    category = normalize_category(request.form.get("category"))
    department = (request.form.get("department") or "").strip()
    description = (request.form.get("description") or "").strip()
    upload = request.files.get("document")

    if not all([file_code, title, department]):
        return jsonify({"error": "File ID, title, and department are required."}), 400
    if not validate_code(file_code):
        return jsonify({"error": "File ID must be 2-32 alphanumeric/'-'/'_' characters."}), 400
    if not category:
        return jsonify({"error": "Category must be either 'Public' or 'Department-wise'."}), 400

    conn = get_connection(get_db_path())
    try:
        dup = conn.execute(
            "SELECT id FROM files WHERE UPPER(file_code) = ?", (file_code,)
        ).fetchone()
    finally:
        conn.close()
    if dup:
        return jsonify({"error": "A document with this File ID already exists."}), 409

    try:
        meta = validate_and_save_upload(upload, _upload_root())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    try:
        with db_transaction(get_db_path()) as conn:
            cur = conn.execute(
                """
                INSERT INTO files (
                    file_code, title, category, department,
                    description, original_filename, stored_filename,
                    file_extension, file_size, mime_type, uploaded_by_admin_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    file_code,
                    title,
                    category,
                    department,
                    description,
                    meta["original_filename"],
                    meta["stored_filename"],
                    meta["file_extension"],
                    meta["file_size"],
                    meta["mime_type"],
                    session.get("user_id"),
                ),
            )
            new_id = cur.lastrowid
            sync_expected_for_file(conn, new_id)
    except Exception as exc:
        delete_stored_files(_upload_root(), str(meta["stored_filename"]))
        return jsonify({"error": f"Database error while saving file: {exc}"}), 500

    return jsonify({"message": "Document uploaded and registered.", "id": new_id}), 201


@management_bp.put("/files/<int:file_id>")
@admin_required
def update_file(file_id: int):
    """Edit document metadata and optionally replace the stored file."""
    if request.content_type and "multipart/form-data" in request.content_type:
        file_code = (request.form.get("file_code") or "").strip().upper()
        title = (request.form.get("title") or "").strip()
        category = normalize_category(request.form.get("category"))
        department = (request.form.get("department") or "").strip()
        description = (request.form.get("description") or "").strip()
        replacement_upload = request.files.get("document")
    else:
        data = request.get_json(silent=True) or {}
        file_code = (data.get("file_code") or "").strip().upper()
        title = (data.get("title") or "").strip()
        category = normalize_category(data.get("category"))
        department = (data.get("department") or "").strip()
        description = (data.get("description") or "").strip()
        replacement_upload = None

    if not all([file_code, title, department]):
        return jsonify({"error": "File ID, title, and department are required."}), 400
    if not validate_code(file_code):
        return jsonify({"error": "File ID must be 2-32 alphanumeric/'-'/'_' characters."}), 400
    if not category:
        return jsonify({"error": "Category must be either 'Public' or 'Department-wise'."}), 400

    conn = get_connection(get_db_path())
    try:
        existing = conn.execute(
            "SELECT id, stored_filename FROM files WHERE id = ?", (file_id,)
        ).fetchone()
        dup = conn.execute(
            "SELECT id FROM files WHERE UPPER(file_code) = ? AND id != ?",
            (file_code, file_id),
        ).fetchone()
    finally:
        conn.close()

    if not existing:
        return jsonify({"error": "File record not found."}), 404
    if dup:
        return jsonify({"error": "Another file already uses this File ID."}), 409

    new_meta = None
    if replacement_upload and replacement_upload.filename:
        try:
            new_meta = validate_and_save_upload(replacement_upload, _upload_root())
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    try:
        with db_transaction(get_db_path()) as conn:
            if new_meta:
                conn.execute(
                    """
                    UPDATE files
                    SET file_code = ?, title = ?, category = ?, department = ?,
                        description = ?,
                        original_filename = ?, stored_filename = ?,
                        file_extension = ?, file_size = ?, mime_type = ?
                    WHERE id = ?
                    """,
                    (
                        file_code,
                        title,
                        category,
                        department,
                        description,
                        new_meta["original_filename"],
                        new_meta["stored_filename"],
                        new_meta["file_extension"],
                        new_meta["file_size"],
                        new_meta["mime_type"],
                        file_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE files
                    SET file_code = ?, title = ?, category = ?, department = ?,
                        description = ?
                    WHERE id = ?
                    """,
                    (file_code, title, category, department, description, file_id),
                )
            sync_expected_for_file(conn, file_id)
    except Exception as exc:
        if new_meta:
            delete_stored_files(_upload_root(), str(new_meta["stored_filename"]))
        return jsonify({"error": f"Failed to update file record: {exc}"}), 500

    if new_meta:
        delete_stored_files(_upload_root(), existing["stored_filename"])

    return jsonify({"message": "Document updated successfully."})


@management_bp.post("/files/<int:file_id>/grant-all")
@admin_required
def grant_access_to_all_employees(file_id: int):
    """Administrator-only bulk action for Public documents: set Actual Permission = 1 for all approved employees."""
    with db_transaction(get_db_path()) as conn:
        doc = conn.execute(
            "SELECT id, file_code, title, category FROM files WHERE id = ?",
            (file_id,),
        ).fetchone()
        if not doc:
            return jsonify({"error": "Document not found."}), 404
        if (doc["category"] or "").strip().lower() != "public":
            return (
                jsonify(
                    {
                        "error": "'Grant Access to All Employees' is only allowed for documents with Category 'Public'."
                    }
                ),
                400,
            )

        approved_emps = conn.execute(
            """
            SELECT id, employee_code, full_name
            FROM employees
            WHERE registration_status = 'APPROVED' AND is_active = 1
            """
        ).fetchall()

        granted_count = 0
        already_count = 0
        for emp in approved_emps:
            emp_id = emp["id"]
            prev_row = conn.execute(
                "SELECT has_access FROM actual_permissions WHERE employee_id = ? AND file_id = ?",
                (emp_id, file_id),
            ).fetchone()
            prev_val = int(prev_row["has_access"]) if prev_row else 0

            conn.execute(
                """
                INSERT INTO actual_permissions (employee_id, file_id, has_access, updated_at)
                VALUES (?, ?, 1, CURRENT_TIMESTAMP)
                ON CONFLICT(employee_id, file_id) DO UPDATE SET
                    has_access = 1,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (emp_id, file_id),
            )
            conn.execute(
                """
                INSERT INTO expected_permissions (employee_id, file_id, has_access, policy_note, updated_at)
                VALUES (?, ?, 1, 'Auto-policy: Public document', CURRENT_TIMESTAMP)
                ON CONFLICT(employee_id, file_id) DO UPDATE SET
                    has_access = 1,
                    policy_note = 'Auto-policy: Public document',
                    updated_at = CURRENT_TIMESTAMP
                """,
                (emp_id, file_id),
            )
            if prev_val == 0:
                granted_count += 1
                conn.execute(
                    """
                    INSERT INTO permission_change_history (
                        admin_id, employee_id, employee_code, employee_name,
                        file_id, file_code, file_title,
                        permission_type, previous_value, new_value, note
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'ACTUAL', 0, 1, 'Bulk action: Grant Access to All Employees')
                    """,
                    (
                        session.get("user_id"),
                        emp_id,
                        emp["employee_code"],
                        emp["full_name"],
                        file_id,
                        doc["file_code"],
                        doc["title"],
                    ),
                )
            else:
                already_count += 1

    return jsonify(
        {
            "message": (
                f"Granted Actual Permission (A = 1) on {doc['file_code']} to {granted_count} "
                f"employee(s) ({len(approved_emps)} total approved)."
            ),
            "file_id": file_id,
            "granted_count": granted_count,
            "already_granted_count": already_count,
            "total_approved": len(approved_emps),
        }
    )


@management_bp.delete("/files/<int:file_id>")
@admin_required
def delete_file(file_id: int):
    with db_transaction(get_db_path()) as conn:
        row = conn.execute(
            "SELECT stored_filename FROM files WHERE id = ?", (file_id,)
        ).fetchone()
        if not row:
            return jsonify({"error": "File record not found."}), 404
        stored_name = row["stored_filename"]
        conn.execute("DELETE FROM files WHERE id = ?", (file_id,))

    delete_stored_files(_upload_root(), stored_name)
    return jsonify({"message": "Document and file record deleted."})


@management_bp.get("/permissions")
@admin_required
def get_permissions_matrix():
    """Return approved employees, files, and independent actual/expected access sets."""
    db_path = get_db_path()
    employees, files, actual_pairs, expected_pairs = load_organization_state(db_path)

    conn = get_connection(db_path)
    try:
        notes_rows = conn.execute(
            "SELECT employee_id, file_id, policy_note FROM expected_permissions WHERE has_access = 1"
        ).fetchall()
    finally:
        conn.close()

    policy_notes = {
        f"{r['employee_id']}:{r['file_id']}": r["policy_note"] for r in notes_rows
    }

    return jsonify(
        {
            "employees": employees,
            "files": files,
            "actual_pairs": [[u, f] for (u, f) in sorted(actual_pairs)],
            "expected_pairs": [[u, f] for (u, f) in sorted(expected_pairs)],
            "policy_notes": policy_notes,
        }
    )


@management_bp.put("/permissions/actual")
@admin_required
def set_actual_permission():
    """Assign binary actual permission (1 or 0). Never modifies expected_permissions."""
    data = request.get_json(silent=True) or {}
    try:
        emp_id = int(data["employee_id"])
        file_id = int(data["file_id"])
        has_access = int(data["has_access"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "employee_id, file_id, and binary has_access (0 or 1) are required."}), 400

    if has_access not in (0, 1):
        return jsonify({"error": "has_access must be 0 or 1."}), 400

    with db_transaction(get_db_path()) as conn:
        emp = conn.execute(
            """
            SELECT id, employee_code, full_name FROM employees
            WHERE id = ? AND registration_status = 'APPROVED' AND is_active = 1
            """,
            (emp_id,),
        ).fetchone()
        doc = conn.execute(
            "SELECT id, file_code, title FROM files WHERE id = ?", (file_id,)
        ).fetchone()
        if not emp or not doc:
            return jsonify({"error": "Approved active employee or file not found."}), 404

        prev_row = conn.execute(
            "SELECT has_access FROM actual_permissions WHERE employee_id = ? AND file_id = ?",
            (emp_id, file_id),
        ).fetchone()
        prev_val = int(prev_row["has_access"]) if prev_row else 0

        conn.execute(
            """
            INSERT INTO actual_permissions (employee_id, file_id, has_access, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(employee_id, file_id) DO UPDATE SET
                has_access = excluded.has_access,
                updated_at = CURRENT_TIMESTAMP
            """,
            (emp_id, file_id, has_access),
        )

        if prev_val != has_access:
            conn.execute(
                """
                INSERT INTO permission_change_history (
                    admin_id, employee_id, employee_code, employee_name,
                    file_id, file_code, file_title,
                    permission_type, previous_value, new_value, note
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'ACTUAL', ?, ?, 'Direct update in Access Matrix')
                """,
                (
                    session.get("user_id"),
                    emp_id,
                    emp["employee_code"],
                    emp["full_name"],
                    file_id,
                    doc["file_code"],
                    doc["title"],
                    prev_val,
                    has_access,
                ),
            )

    return jsonify(
        {
            "message": "Actual permission updated.",
            "employee_id": emp_id,
            "file_id": file_id,
            "has_access": has_access,
        }
    )


@management_bp.put("/permissions/expected")
@admin_required
def set_expected_permission():
    """Expected Permissions are automatically calculated from Category (Public/Department-wise) and departments."""
    return (
        jsonify(
            {
                "error": (
                    "Expected Permission (E) is automatically calculated from document Category "
                    "(Public or Department-wise) and departments. Administrators manually control only Actual Permission (A)."
                )
            }
        ),
        400,
    )
