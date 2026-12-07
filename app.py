"""AccessIQ Flask application factory and local server entrypoint."""

import os
from pathlib import Path

from flask import Flask, jsonify, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

from db import DEFAULT_DB_PATH, db_transaction, init_db
from engine.repository import sync_all_expected_permissions
from routes import audit_bp, auth_bp, document_bp, impact_bp, management_bp

BASE_DIR = Path(__file__).resolve().parent


def create_app(
    db_path: str | Path | None = None,
    upload_folder: str | Path | None = None,
    secret_key: str | None = None,
) -> Flask:
    """Create and configure the AccessIQ Flask application."""
    app = Flask(__name__, static_folder="static", static_url_path="/static")

    data_root = Path(os.environ.get("ACCESSIQ_DATA_DIR", str(BASE_DIR)))
    resolved_db = Path(db_path or os.environ.get("ACCESSIQ_DATABASE_PATH", str(data_root / "accessiq.db")))
    resolved_uploads = Path(upload_folder or os.environ.get("ACCESSIQ_UPLOAD_FOLDER", str(data_root / "uploads")))
    resolved_uploads.mkdir(parents=True, exist_ok=True)

    app.config["DATABASE_PATH"] = str(resolved_db)
    app.config["UPLOAD_FOLDER"] = str(resolved_uploads)
    app.config["SECRET_KEY"] = (
        secret_key
        or os.environ.get("ACCESSIQ_SECRET_KEY")
        or "accessiq-local-dev-secret-change-in-production"
    )
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # 25 MB upload limit
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

    init_db(resolved_db)
    with db_transaction(resolved_db) as conn:
        sync_all_expected_permissions(conn)

    app.register_blueprint(auth_bp)
    app.register_blueprint(management_bp)
    app.register_blueprint(document_bp)
    app.register_blueprint(audit_bp)
    app.register_blueprint(impact_bp)

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_err):
        return jsonify({"error": "Uploaded file exceeds the 25 MB size limit."}), 413

    @app.errorhandler(404)
    def handle_not_found(_err):
        return jsonify({"error": "Requested resource not found."}), 404

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="127.0.0.1", port=5000, debug=False)
