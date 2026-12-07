PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_code TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL,
    role TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    registration_status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK(registration_status IN ('PENDING', 'APPROVED', 'REJECTED')),
    is_active INTEGER NOT NULL DEFAULT 0
        CHECK(is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    approved_at TEXT
);

CREATE TABLE IF NOT EXISTS files (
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

CREATE TABLE IF NOT EXISTS actual_permissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    has_access INTEGER NOT NULL DEFAULT 0 CHECK(has_access IN (0, 1)),
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(employee_id, file_id)
);

CREATE TABLE IF NOT EXISTS expected_permissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    has_access INTEGER NOT NULL DEFAULT 0 CHECK(has_access IN (0, 1)),
    policy_note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(employee_id, file_id)
);

CREATE TABLE IF NOT EXISTS permission_change_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id INTEGER REFERENCES admins(id) ON DELETE SET NULL,
    employee_id INTEGER REFERENCES employees(id) ON DELETE SET NULL,
    employee_code TEXT NOT NULL,
    employee_name TEXT NOT NULL,
    file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
    file_code TEXT NOT NULL,
    file_title TEXT NOT NULL,
    permission_type TEXT NOT NULL CHECK(permission_type IN ('ACTUAL', 'EXPECTED')),
    previous_value INTEGER NOT NULL CHECK(previous_value IN (0, 1)),
    new_value INTEGER NOT NULL CHECK(new_value IN (0, 1)),
    note TEXT NOT NULL DEFAULT '',
    changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_employees_status ON employees(registration_status, is_active);
CREATE INDEX IF NOT EXISTS idx_files_category_dept ON files(category, department);
CREATE INDEX IF NOT EXISTS idx_actual_perm_emp_file ON actual_permissions(employee_id, file_id);
CREATE INDEX IF NOT EXISTS idx_expected_perm_emp_file ON expected_permissions(employee_id, file_id);
CREATE INDEX IF NOT EXISTS idx_change_history_time ON permission_change_history(changed_at DESC, id DESC);
