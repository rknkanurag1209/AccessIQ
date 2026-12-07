"""Shared SQLite query helpers and automatic Expected Permission sync across modules."""

import sqlite3
from typing import Any

from db import get_connection

VALID_CATEGORIES = ("Public", "Department-wise")


def normalize_category(raw_category: str | None) -> str | None:
    """Normalize incoming document category to 'Public' or 'Department-wise'."""
    val = (raw_category or "").strip().lower()
    if val == "public":
        return "Public"
    if val in ("department-wise", "department wise", "departmentwise"):
        return "Department-wise"
    return None


def compute_expected_value(
    emp_department: str | None,
    doc_category: str | None,
    doc_department: str | None,
) -> int:
    """Compute Expected Permission (1 or 0) from document Category and departments."""
    if (doc_category or "").strip().lower() == "public":
        return 1
    emp_norm = (emp_department or "").strip().lower()
    doc_norm = (doc_department or "").strip().lower()
    return 1 if emp_norm and emp_norm == doc_norm else 0


def sync_expected_for_file(conn: sqlite3.Connection, file_id: int) -> None:
    """Recalculate Expected Permissions for all approved active employees on a file without touching Actual Permissions."""
    doc = conn.execute(
        "SELECT id, category, department FROM files WHERE id = ?",
        (file_id,),
    ).fetchone()
    if not doc:
        return

    employees = conn.execute(
        "SELECT id, department FROM employees WHERE registration_status = 'APPROVED' AND is_active = 1"
    ).fetchall()
    note = (
        "Auto-policy: Public document"
        if (doc["category"] or "").strip().lower() == "public"
        else f"Auto-policy: Department-wise ({doc['department']})"
    )
    for emp in employees:
        expected_val = compute_expected_value(emp["department"], doc["category"], doc["department"])
        conn.execute(
            """
            INSERT INTO expected_permissions (employee_id, file_id, has_access, policy_note, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(employee_id, file_id) DO UPDATE SET
                has_access = excluded.has_access,
                policy_note = excluded.policy_note,
                updated_at = CURRENT_TIMESTAMP
            """,
            (emp["id"], file_id, expected_val, note),
        )


def sync_expected_for_employee(conn: sqlite3.Connection, employee_id: int) -> None:
    """Recalculate Expected Permissions for an employee across all files without touching Actual Permissions."""
    emp = conn.execute(
        "SELECT id, department, registration_status, is_active FROM employees WHERE id = ?",
        (employee_id,),
    ).fetchone()
    if not emp:
        return

    if emp["registration_status"] != "APPROVED" or int(emp["is_active"]) != 1:
        conn.execute(
            "UPDATE expected_permissions SET has_access = 0, updated_at = CURRENT_TIMESTAMP WHERE employee_id = ?",
            (employee_id,),
        )
        return

    files = conn.execute("SELECT id, category, department FROM files").fetchall()
    for doc in files:
        expected_val = compute_expected_value(emp["department"], doc["category"], doc["department"])
        note = (
            "Auto-policy: Public document"
            if (doc["category"] or "").strip().lower() == "public"
            else f"Auto-policy: Department-wise ({doc['department']})"
        )
        conn.execute(
            """
            INSERT INTO expected_permissions (employee_id, file_id, has_access, policy_note, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(employee_id, file_id) DO UPDATE SET
                has_access = excluded.has_access,
                policy_note = excluded.policy_note,
                updated_at = CURRENT_TIMESTAMP
            """,
            (employee_id, doc["id"], expected_val, note),
        )


def sync_all_expected_permissions(conn: sqlite3.Connection) -> None:
    """Synchronize all Expected Permissions across existing database records while preserving Actual Permissions."""
    conn.execute(
        """
        UPDATE expected_permissions
        SET has_access = 0, updated_at = CURRENT_TIMESTAMP
        WHERE employee_id IN (
            SELECT id FROM employees WHERE registration_status != 'APPROVED' OR is_active != 1
        ) AND has_access != 0
        """
    )
    employees = conn.execute(
        "SELECT id, department FROM employees WHERE registration_status = 'APPROVED' AND is_active = 1"
    ).fetchall()
    files = conn.execute("SELECT id, category, department FROM files").fetchall()
    for emp in employees:
        for doc in files:
            expected_val = compute_expected_value(emp["department"], doc["category"], doc["department"])
            note = (
                "Auto-policy: Public document"
                if (doc["category"] or "").strip().lower() == "public"
                else f"Auto-policy: Department-wise ({doc['department']})"
            )
            conn.execute(
                """
                INSERT INTO expected_permissions (employee_id, file_id, has_access, policy_note, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(employee_id, file_id) DO UPDATE SET
                    has_access = excluded.has_access,
                    policy_note = excluded.policy_note,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (emp["id"], doc["id"], expected_val, note),
            )


def load_organization_state(
    db_path: str,
    *,
    department: str | None = None,
    employee_id: int | None = None,
    file_id: int | None = None,
    category: str | None = None,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    set[tuple[int, int]],
    set[tuple[int, int]],
]:
    """
    Load approved active employees, files, actual permission pairs (A),
    and expected permission pairs (E) from the shared SQLite database.
    """
    conn = get_connection(db_path)
    try:
        emp_sql = """
            SELECT id, employee_code, full_name, email, department, role,
                   registration_status, is_active
            FROM employees
            WHERE registration_status = 'APPROVED' AND is_active = 1
        """
        emp_params: list[Any] = []
        if employee_id is not None:
            emp_sql += " AND id = ?"
            emp_params.append(employee_id)
        elif department:
            emp_sql += " AND department = ?"
            emp_params.append(department)
        emp_sql += " ORDER BY department, employee_code"

        employees = [dict(row) for row in conn.execute(emp_sql, emp_params).fetchall()]

        file_sql = """
            SELECT id, file_code, title, category, department,
                   original_filename, file_extension, file_size, created_at
            FROM files
            WHERE 1 = 1
        """
        file_params: list[Any] = []
        if file_id is not None:
            file_sql += " AND id = ?"
            file_params.append(file_id)
        if category:
            file_sql += " AND category = ?"
            file_params.append(category)
        file_sql += " ORDER BY category, department, file_code"

        files = [dict(row) for row in conn.execute(file_sql, file_params).fetchall()]

        actual_rows = conn.execute(
            "SELECT employee_id, file_id FROM actual_permissions WHERE has_access = 1"
        ).fetchall()
        expected_rows = conn.execute(
            "SELECT employee_id, file_id FROM expected_permissions WHERE has_access = 1"
        ).fetchall()

        actual_pairs = {(r["employee_id"], r["file_id"]) for r in actual_rows}
        expected_pairs = {(r["employee_id"], r["file_id"]) for r in expected_rows}

        return employees, files, actual_pairs, expected_pairs
    finally:
        conn.close()
