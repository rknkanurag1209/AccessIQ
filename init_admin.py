"""Secure CLI tool to initialize the database and create the first administrator."""

import getpass
import sys

from werkzeug.security import generate_password_hash

from db import DEFAULT_DB_PATH, db_transaction, has_admin_account, init_db
from utils.security import validate_code, validate_email


def main() -> int:
    init_db(DEFAULT_DB_PATH)
    if has_admin_account(DEFAULT_DB_PATH):
        print("An administrator account already exists in accessiq.db.")
        return 1

    print("=== AccessIQ First-Time Administrator Setup ===")
    username = input("Administrator Username: ").strip()
    full_name = input("Full Name: ").strip()
    email = input("Email: ").strip().lower()
    password = getpass.getpass("Password (min 8 chars): ")
    confirm = getpass.getpass("Confirm Password: ")

    if not all([username, full_name, email, password]):
        print("Error: All fields are required.")
        return 1
    if not validate_code(username):
        print("Error: Username must be 2-32 alphanumeric/'-'/'_' characters.")
        return 1
    if not validate_email(email):
        print("Error: Invalid email format.")
        return 1
    if len(password) < 8:
        print("Error: Password must be at least 8 characters.")
        return 1
    if password != confirm:
        print("Error: Passwords do not match.")
        return 1

    with db_transaction(DEFAULT_DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO admins (username, full_name, email, password_hash)
            VALUES (?, ?, ?, ?)
            """,
            (username, full_name, email, generate_password_hash(password)),
        )

    print(f"Administrator account '{username}' created successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
