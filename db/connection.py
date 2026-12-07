"""SQLite connection and schema initialization helpers."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "accessiq.db"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Create a SQLite connection with foreign keys enabled and Row factory."""
    target = str(db_path or DEFAULT_DB_PATH)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_transaction(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager that commits on success and rolls back on exception."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrate_files_remove_sensitivity(conn: sqlite3.Connection) -> None:
    """Safely migrate legacy files table (with sensitivity_level) to two-option Category while preserving all records."""
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(files)").fetchall()}
    if not cols or "sensitivity_level" not in cols:
        return

    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.executescript(
            """
            CREATE TABLE files_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_code TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Department-wise'
                    CHECK(category IN ('Public', 'Department-wise')),
                department TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL UNIQUE,
                file_extension TEXT NOT NULL
                    CHECK(file_extension IN ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx')),
                file_size INTEGER NOT NULL DEFAULT 0,
                mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
                uploaded_by_admin_id INTEGER REFERENCES admins(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            INSERT INTO files_new (
                id, file_code, title, category, department, description,
                original_filename, stored_filename, file_extension, file_size,
                mime_type, uploaded_by_admin_id, created_at
            )
            SELECT
                id,
                file_code,
                title,
                CASE
                    WHEN UPPER(COALESCE(sensitivity_level, '')) = 'PUBLIC' THEN 'Public'
                    WHEN LOWER(COALESCE(category, '')) = 'public' THEN 'Public'
                    ELSE 'Department-wise'
                END,
                department,
                description,
                original_filename,
                stored_filename,
                file_extension,
                file_size,
                mime_type,
                uploaded_by_admin_id,
                created_at
            FROM files;

            DROP TABLE files;
            ALTER TABLE files_new RENAME TO files;
            CREATE INDEX IF NOT EXISTS idx_files_category_dept ON files(category, department);
            """
        )
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def init_db(db_path: str | Path | None = None) -> None:
    """Initialize SQLite schema safely without creating default credentials."""
    target = Path(db_path or DEFAULT_DB_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")

    with db_transaction(target) as conn:
        conn.executescript(schema_sql)
        _migrate_files_remove_sensitivity(conn)


def has_admin_account(db_path: str | Path | None = None) -> bool:
    """Return True if at least one administrator account exists in SQLite."""
    conn = get_connection(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0]
        return count > 0
    finally:
        conn.close()
