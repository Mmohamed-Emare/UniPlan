
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
import sys


# Add the project root to Python's module search path.
PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from app import create_app
from app.database.connection import get_db
from werkzeug.security import generate_password_hash


EXPECTED_DATABASE = (
    PROJECT_ROOT / "app" / "database" / "uniplan_test.db"
)


def main():
    app = create_app()

    with app.app_context():

        # Safety check: never create the admin in the original database.
        configured_database = Path(
            app.config["DATABASE_PATH"]
        ).expanduser().resolve()

        expected_database = EXPECTED_DATABASE.resolve()

        if configured_database != expected_database:
            raise RuntimeError(
                "Safety check failed.\n"
                f"Expected database: {expected_database}\n"
                f"Configured database: {configured_database}\n"
                "No account was created."
            )

        db = get_db()

        print("=" * 55)
        print("UniPlan - Initial Administrator Setup")
        print("=" * 55)
        print(f"Database: {configured_database}")
        print()

        full_name = input("Administrator full name: ").strip()
        email = input("Administrator email: ").strip().lower()

        if not full_name or not email or "@" not in email:
            print("Error: Please enter a valid name and email.")
            return 1

        password = getpass("Administrator password: ")
        confirm_password = getpass("Confirm password: ")

        if len(password) < 8:
            print("Error: Password must contain at least 8 characters.")
            return 1

        if password != confirm_password:
            print("Error: Passwords do not match.")
            return 1

        try:
            db.execute("BEGIN IMMEDIATE")

            existing_admin = db.execute(
                """
                SELECT user_id
                FROM USER
                WHERE role = 'ADMIN'
                LIMIT 1
                """
            ).fetchone()

            if existing_admin:
                db.rollback()
                print(
                    "Setup stopped: An Administrator account "
                    "already exists."
                )
                print("Use the existing Administrator account.")
                return 1

            existing_email = db.execute(
                """
                SELECT user_id
                FROM USER
                WHERE email = ?
                """,
                (email,)
            ).fetchone()

            if existing_email:
                db.rollback()
                print("Error: This email is already registered.")
                return 1

            created_at = datetime.now(timezone.utc).isoformat()
            password_hash = generate_password_hash(password)

            cursor = db.execute(
                """
                INSERT INTO USER (
                    email,
                    password_hash,
                    full_name,
                    role,
                    is_active,
                    created_at
                )
                VALUES (?, ?, ?, 'ADMIN', 1, ?)
                """,
                (
                    email,
                    password_hash,
                    full_name,
                    created_at
                )
            )

            admin_id = cursor.lastrowid

            db.commit()

            print("\nAdministrator account created successfully.")
            print(f"User ID: {admin_id}")
            print(f"Email: {email}")
            print("Role: ADMIN")
            print("\nUse the regular UniPlan Login page to sign in.")

            return 0

        except Exception:
            db.rollback()
            raise


if __name__ == "__main__":
    raise SystemExit(main())
