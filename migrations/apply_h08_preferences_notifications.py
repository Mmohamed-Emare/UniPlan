import argparse
from datetime import datetime
from pathlib import Path
import sqlite3
import sys


MIGRATION_ID = "002_h08_preferences_notifications"

MIGRATION_FILE = (
    Path(__file__).resolve().parent
    / "002_h08_preferences_notifications.sql"
)

REQUIRED_PARENT_TABLES = {
    "STUDENT_PROFILE",
    "COURSE",
}

H08_TABLES = {
    "STUDENT_PREFERENCE",
    "STUDENT_AVAILABILITY",
    "STUDENT_COURSE_PROFILE",
    "NOTIFICATION",
}

H08_INDEXES = {
    "idx_student_availability_student_day",
    "idx_notification_student_status_time",
}


def get_objects(connection, object_type):
    return {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = ?",
            (object_type,),
        )
    }


def validate_integrity(connection):
    integrity = connection.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]

    if integrity != "ok":
        raise RuntimeError(
            f"Database integrity check failed: {integrity}"
        )

    violations = connection.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    if violations:
        raise RuntimeError(
            "Foreign key violations detected: "
            + repr(violations[:10])
        )


def backup_database(connection, backup_path):
    if backup_path.exists():
        raise FileExistsError(
            f"Backup already exists; refusing to overwrite it: {backup_path}"
        )

    backup_path.parent.mkdir(parents=True, exist_ok=True)

    destination = None

    try:
        destination = sqlite3.connect(str(backup_path))
        connection.backup(destination)

        integrity = destination.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        violations = destination.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if integrity != "ok" or violations:
            raise RuntimeError(
                "The backup failed its integrity validation."
            )

    except Exception:
        if destination is not None:
            destination.close()
            destination = None

        backup_path.unlink(missing_ok=True)
        raise

    finally:
        if destination is not None:
            destination.close()


def migration_is_applied(connection, tables):
    if "schema_migrations" not in tables:
        return False

    columns = {
        row[1]
        for row in connection.execute(
            "PRAGMA table_info(schema_migrations)"
        )
    }

    if "migration_id" not in columns:
        raise RuntimeError(
            "schema_migrations exists but has no migration_id column."
        )

    return connection.execute(
        """
        SELECT 1
        FROM schema_migrations
        WHERE migration_id = ?
        """,
        (MIGRATION_ID,),
    ).fetchone() is not None


def validate_applied_migration(connection):
    tables = get_objects(connection, "table")
    indexes = get_objects(connection, "index")

    missing_tables = H08_TABLES - tables
    missing_indexes = H08_INDEXES - indexes

    if missing_tables or missing_indexes:
        raise RuntimeError(
            "Migration is recorded as applied, but its schema is incomplete. "
            f"Missing tables: {sorted(missing_tables)}. "
            f"Missing indexes: {sorted(missing_indexes)}."
        )

    validate_integrity(connection)


def apply_migration(database_path, backup_path):
    if not database_path.is_file():
        raise FileNotFoundError(
            f"Database file does not exist: {database_path}"
        )

    if not MIGRATION_FILE.is_file():
        raise FileNotFoundError(
            f"Migration SQL file does not exist: {MIGRATION_FILE}"
        )

    if database_path == backup_path:
        raise ValueError("Database and backup paths must be different.")

    connection = sqlite3.connect(str(database_path))

    try:
        connection.execute("PRAGMA foreign_keys = ON")

        tables = get_objects(connection, "table")

        missing_parents = REQUIRED_PARENT_TABLES - tables

        if missing_parents:
            raise RuntimeError(
                "Database does not match the required baseline. "
                f"Missing tables: {sorted(missing_parents)}"
            )

        if migration_is_applied(connection, tables):
            validate_applied_migration(connection)
            print(f"Migration already applied: {MIGRATION_ID}")
            print("Existing schema and database integrity: OK")
            return

        existing_h08_tables = H08_TABLES & tables

        if existing_h08_tables:
            raise RuntimeError(
                "Unregistered or partial H-08 schema detected. "
                "No changes were made. Existing tables: "
                f"{sorted(existing_h08_tables)}"
            )

        validate_integrity(connection)

        backup_database(connection, backup_path)
        print(f"Backup created and verified: {backup_path}")

        migration_sql = MIGRATION_FILE.read_text(encoding="utf-8")

        try:
            connection.executescript(migration_sql)
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise

        tables = get_objects(connection, "table")

        if not migration_is_applied(connection, tables):
            raise RuntimeError(
                "Migration completed without recording its migration ID."
            )

        validate_applied_migration(connection)

        print("H-08 migration applied successfully.")
        print(f"Database: {database_path}")
        print(f"Migration: {MIGRATION_ID}")
        print("Required H-08 tables and indexes: OK")
        print("Database integrity: OK")
        print("Foreign key check: OK")

    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(
        description="Safely apply the approved UniPlan H-08 migration."
    )

    parser.add_argument(
        "--database",
        required=True,
        help="Explicit path to the SQLite database to migrate.",
    )

    parser.add_argument(
        "--backup-path",
        help="Optional explicit backup path. Must not already exist.",
    )

    args = parser.parse_args()

    database_path = Path(args.database).expanduser().resolve()

    if args.backup_path:
        backup_path = Path(args.backup_path).expanduser().resolve()
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

        backup_path = database_path.with_name(
            f"{database_path.stem}_before_h08_{timestamp}"
            f"{database_path.suffix}"
        )

    try:
        apply_migration(database_path, backup_path)
        return 0

    except Exception as error:
        print(f"H-08 migration failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
