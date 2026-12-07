"""Flask blueprint registration."""

from .audit_routes import audit_bp
from .auth_routes import auth_bp
from .document_routes import document_bp
from .impact_routes import impact_bp
from .management_routes import management_bp

__all__ = [
    "audit_bp",
    "auth_bp",
    "document_bp",
    "impact_bp",
    "management_bp",
]
