"""Document repository preview and download routes protected by strict backend RBAC."""

from pathlib import Path

from flask import Blueprint, current_app, jsonify, send_file

from db import get_connection
from engine.document_service import (
    FORMAT_LABELS,
    ensure_preview_pdf,
    get_original_file_path,
)
from utils.security import (
    current_user_record,
    employee_required,
    get_db_path,
    login_required,
)

document_bp = Blueprint("documents", __name__, url_prefix="/api")


def _check_document_access(file_id: int) -> tuple[dict | None, tuple[dict, int] | None]:
    """
    Verify authenticated user has backend permission to access file_id.
    Administrators can access any uploaded document; employees ONLY if
    actual_permissions.has_access = 1.
    """
    user = current_user_record()
    if not user:
        return None, ({"error": "Authentication required."}, 401)

    conn = get_connection(get_db_path())
    try:
        doc = conn.execute(
            """
            SELECT id, file_code, title, category, department,
                   description, original_filename, stored_filename,
                   file_extension, file_size, mime_type, created_at
            FROM files
            WHERE id = ?
            """,
            (file_id,),
        ).fetchone()
        if not doc:
            return None, ({"error": "Document not found."}, 404)

        if user["role"] == "employee":
            perm = conn.execute(
                """
                SELECT has_access FROM actual_permissions
                WHERE employee_id = ? AND file_id = ?
                """,
                (user["id"], file_id),
            ).fetchone()
            if not perm or perm["has_access"] != 1:
                return None, (
                    {"error": "Access denied: you do not have actual permission for this document."},
                    403,
                )

        return dict(doc), None
    finally:
        conn.close()


@document_bp.get("/employee/documents")
@employee_required
def list_authorized_employee_documents():
    """Return ONLY the documents for which the logged-in employee has actual access (1)."""
    user = current_user_record()
    assert user is not None

    conn = get_connection(get_db_path())
    try:
        rows = conn.execute(
            """
            SELECT f.id, f.file_code, f.title, f.category, f.department,
                   f.description, f.original_filename,
                   f.file_extension, f.file_size, f.created_at
            FROM files f
            INNER JOIN actual_permissions ap
                ON ap.file_id = f.id
               AND ap.employee_id = ?
               AND ap.has_access = 1
            ORDER BY f.category, f.department, f.file_code
            """,
            (user["id"],),
        ).fetchall()

        docs = []
        for r in rows:
            item = dict(r)
            item["format_label"] = FORMAT_LABELS.get(item["file_extension"], item["file_extension"])
            docs.append(item)

        return jsonify({"documents": docs, "employee": user})
    finally:
        conn.close()


@document_bp.get("/documents/<int:file_id>/preview-info")
@login_required
def get_preview_info(file_id: int):
    """Check authorization and report whether in-browser PDF preview is available."""
    doc, err = _check_document_access(file_id)
    if err:
        return jsonify(err[0]), err[1]
    assert doc is not None

    upload_root = Path(current_app.config["UPLOAD_FOLDER"])
    pdf_path, reason = ensure_preview_pdf(
        upload_root,
        doc["stored_filename"],
        doc["file_extension"],
        doc["title"],
    )

    return jsonify(
        {
            "file_id": doc["id"],
            "file_code": doc["file_code"],
            "title": doc["title"],
            "original_filename": doc["original_filename"],
            "file_extension": doc["file_extension"],
            "format_label": FORMAT_LABELS.get(doc["file_extension"], doc["file_extension"]),
            "preview_supported": pdf_path is not None,
            "preview_url": f"/api/documents/{doc['id']}/preview" if pdf_path else None,
            "download_url": f"/api/documents/{doc['id']}/download",
            "unavailable_reason": reason,
        }
    )


@document_bp.get("/documents/<int:file_id>/preview")
@login_required
def preview_document(file_id: int):
    """Stream an inline PDF preview after enforcing backend permission checks."""
    doc, err = _check_document_access(file_id)
    if err:
        return jsonify(err[0]), err[1]
    assert doc is not None

    upload_root = Path(current_app.config["UPLOAD_FOLDER"])
    pdf_path, reason = ensure_preview_pdf(
        upload_root,
        doc["stored_filename"],
        doc["file_extension"],
        doc["title"],
    )
    if not pdf_path:
        return jsonify({"error": reason or "In-browser preview unavailable."}), 415

    return send_file(
        pdf_path,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=f"{Path(doc['original_filename']).stem}_preview.pdf",
    )


@document_bp.get("/documents/<int:file_id>/download")
@login_required
def download_document(file_id: int):
    """Download the preserved original document after enforcing backend permission checks."""
    doc, err = _check_document_access(file_id)
    if err:
        return jsonify(err[0]), err[1]
    assert doc is not None

    upload_root = Path(current_app.config["UPLOAD_FOLDER"])
    original_path = get_original_file_path(upload_root, doc["stored_filename"])
    if not original_path.is_file():
        return jsonify({"error": "Original file not found on server storage."}), 404

    return send_file(
        original_path,
        mimetype=doc["mime_type"],
        as_attachment=True,
        download_name=doc["original_filename"],
    )
