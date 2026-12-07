"""Permission Auditing & Analysis routes (Set Theory & Boolean Logic)."""

from flask import Blueprint, jsonify, request

from engine.repository import load_organization_state
from engine.set_logic import evaluate_permissions
from utils.security import admin_required, get_db_path

audit_bp = Blueprint("audit", __name__, url_prefix="/api/audit")


def _parse_optional_int(name: str) -> int | None:
    raw = request.args.get(name, "").strip()
    if not raw:
        return None
    return int(raw)


@audit_bp.get("/analyze")
@admin_required
def analyze_permissions():
    """Run live Set Theory and Boolean Logic permission comparison over universal set U."""
    department = request.args.get("department", "").strip() or None
    category = request.args.get("category", "").strip() or None
    status_filter = request.args.get("status", "ALL").strip().upper()
    try:
        employee_id = _parse_optional_int("employee_id")
        file_id = _parse_optional_int("file_id")
    except ValueError:
        return jsonify({"error": "Invalid employee_id or file_id filter."}), 400

    employees, files, actual_pairs, expected_pairs = load_organization_state(
        get_db_path(),
        department=department,
        employee_id=employee_id,
        file_id=file_id,
        category=category,
    )
    result = evaluate_permissions(
        employees,
        files,
        actual_pairs,
        expected_pairs,
        status_filter=status_filter,
    )
    return jsonify(result)
