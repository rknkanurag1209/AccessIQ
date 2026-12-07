"""Permission Impact Assessment routes: Graph simulation, Matplotlib graph, and atomic commit."""

from flask import Blueprint, Response, jsonify, request, session

from db import db_transaction, get_connection
from engine.graph_engine import simulate_permission_impact
from engine.repository import load_organization_state
from engine.visualizer import render_impact_graph_png
from utils.security import admin_required, get_db_path

impact_bp = Blueprint("impact", __name__, url_prefix="/api/impact")


def _validate_actual_only_changes(changes: list) -> str | None:
    for item in changes:
        if not isinstance(item, dict):
            return "Each proposed change must be an object."
        perm_type = str(item.get("permission_type", "ACTUAL")).strip().upper()
        if perm_type != "ACTUAL":
            return (
                "Expected Permission (E) is automatically calculated from document Category "
                "(Public / Department-wise) and departments. Administrators can manually modify only Actual Permission (A)."
            )
    return None


@impact_bp.post("/simulate")
@admin_required
def simulate_impact():
    """Preview proposed ACTUAL permission changes without mutating SQLite."""
    data = request.get_json(silent=True) or {}
    changes = data.get("changes")
    if not isinstance(changes, list):
        return jsonify({"error": "'changes' must be a list of permission proposals."}), 400
    err_msg = _validate_actual_only_changes(changes)
    if err_msg:
        return jsonify({"error": err_msg}), 400

    employees, files, actual_pairs, expected_pairs = load_organization_state(get_db_path())
    try:
        simulation = simulate_permission_impact(
            employees, files, actual_pairs, expected_pairs, changes
        )
    except (ValueError, KeyError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(simulation)


@impact_bp.post("/graph.png")
@admin_required
def impact_graph_png():
    """Render side-by-side Matplotlib bipartite graphs (Current G vs Proposed G') filtered by department."""
    data = request.get_json(silent=True) or {}
    changes = data.get("changes") or []
    department = (data.get("department") or "").strip() or None

    if not isinstance(changes, list):
        return jsonify({"error": "'changes' must be a list."}), 400
    err_msg = _validate_actual_only_changes(changes)
    if err_msg:
        return jsonify({"error": err_msg}), 400

    employees, files, actual_pairs, expected_pairs = load_organization_state(get_db_path())
    try:
        simulation = simulate_permission_impact(
            employees, files, actual_pairs, expected_pairs, changes
        )
    except (ValueError, KeyError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400

    png_bytes = render_impact_graph_png(employees, files, simulation, department=department)
    return Response(
        png_bytes,
        mimetype="image/png",
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@impact_bp.post("/commit")
@admin_required
def commit_changes():
    """Apply confirmed ACTUAL/EXPECTED changes atomically and record per-item history."""
    data = request.get_json(silent=True) or {}
    changes = data.get("changes")
    if not isinstance(changes, list) or len(changes) == 0:
        return jsonify({"error": "At least one proposed change is required to commit."}), 400
    err_msg = _validate_actual_only_changes(changes)
    if err_msg:
        return jsonify({"error": err_msg}), 400

    employees, files, actual_pairs, expected_pairs = load_organization_state(get_db_path())
    try:
        simulation = simulate_permission_impact(
            employees, files, actual_pairs, expected_pairs, changes
        )
    except (ValueError, KeyError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400

    effective = simulation["effective_changes"]
    if not effective:
        return (
            jsonify(
                {
                    "error": "No effective permission changes to apply (proposed values match current state)."
                }
            ),
            400,
        )

    note = (data.get("note") or data.get("summary") or "").strip()

    with db_transaction(get_db_path()) as conn:
        for ch in effective:
            if ch["permission_type"] == "ACTUAL":
                conn.execute(
                    """
                    INSERT INTO actual_permissions (employee_id, file_id, has_access, updated_at)
                    VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(employee_id, file_id) DO UPDATE SET
                        has_access = excluded.has_access,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (ch["employee_id"], ch["file_id"], ch["new_value"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO expected_permissions (employee_id, file_id, has_access, updated_at)
                    VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(employee_id, file_id) DO UPDATE SET
                        has_access = excluded.has_access,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (ch["employee_id"], ch["file_id"], ch["new_value"]),
                )

            conn.execute(
                """
                INSERT INTO permission_change_history (
                    admin_id, employee_id, employee_code, employee_name,
                    file_id, file_code, file_title,
                    permission_type, previous_value, new_value, note
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session.get("user_id"),
                    ch["employee_id"],
                    ch["employee_code"],
                    ch["employee_name"],
                    ch["file_id"],
                    ch["file_code"],
                    ch["file_title"],
                    ch["permission_type"],
                    ch["previous_value"],
                    ch["new_value"],
                    note,
                ),
            )

    return jsonify(
        {
            "message": f"Applied {len(effective)} confirmed permission change(s).",
            "applied_count": len(effective),
            "affected_employees_count": simulation["graph_metrics"]["affected_employees_count"],
            "affected_files_count": simulation["graph_metrics"]["affected_files_count"],
        }
    )


@impact_bp.get("/logs")
@admin_required
def list_change_history():
    """Return structured permission change history from SQLite."""
    conn = get_connection(get_db_path())
    try:
        rows = conn.execute(
            """
            SELECT h.id, h.employee_code, h.employee_name,
                   h.file_code, h.file_title, h.permission_type,
                   h.previous_value, h.new_value, h.note, h.changed_at,
                   COALESCE(a.full_name, 'Administrator') AS admin_name
            FROM permission_change_history h
            LEFT JOIN admins a ON a.id = h.admin_id
            ORDER BY h.id DESC
            LIMIT 50
            """
        ).fetchall()
        return jsonify({"history": [dict(r) for r in rows]})
    finally:
        conn.close()


@impact_bp.delete("/logs")
@admin_required
def clear_change_history():
    """Clear all records from permission_change_history without touching any other table."""
    with db_transaction(get_db_path()) as conn:
        cur = conn.execute("DELETE FROM permission_change_history")
        deleted_count = cur.rowcount
    return jsonify(
        {
            "message": "Permission change history cleared.",
            "deleted_count": deleted_count,
        }
    )
