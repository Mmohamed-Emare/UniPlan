
import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

SOURCE_DATABASE = (
    PROJECT_ROOT / "app" / "database" / "uniplan.db"
)

TEST_DATABASE = (
    PROJECT_ROOT / "app" / "database" / "uniplan_test.db"
)


def connect_read_only(path):
    return sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro",
        uri=True
    )


def inspect_database(path):
    db = connect_read_only(path)

    try:
        integrity = db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        foreign_key_errors = db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if integrity != "ok":
            raise RuntimeError(
                f"Integrity check failed for {path.name}: {integrity}"
            )

        if foreign_key_errors:
            raise RuntimeError(
                f"Foreign key violations in {path.name}: "
                f"{foreign_key_errors}"
            )

        tables = [
            row[0]
            for row in db.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                  AND name NOT LIKE 'sqlite_%'
                ORDER BY name
                """
            ).fetchall()
        ]

        row_counts = {}

        for table in tables:
            # Table names come from sqlite_master, not user input.
            row_counts[table] = db.execute(
                f'SELECT COUNT(*) FROM "{table}"'
            ).fetchone()[0]

        schema = db.execute(
            """
            SELECT type, name, tbl_name, sql
            FROM sqlite_master
            WHERE name NOT LIKE 'sqlite_%'
            ORDER BY type, name
            """
        ).fetchall()

        return {
            "tables": tables,
            "row_counts": row_counts,
            "schema": schema,
        }

    finally:
        db.close()


def main():
    if not SOURCE_DATABASE.exists():
        raise FileNotFoundError(
            f"Original database not found: {SOURCE_DATABASE}"
        )

    if not TEST_DATABASE.exists():
        source = sqlite3.connect(
            SOURCE_DATABASE.resolve().as_uri() + "?mode=ro",
            uri=True
        )

        destination = None

        try:
            destination = sqlite3.connect(TEST_DATABASE)
            source.backup(destination)

        except Exception:
            if destination is not None:
                destination.close()

            if TEST_DATABASE.exists():
                TEST_DATABASE.unlink()

            raise

        finally:
            source.close()
            if destination is not None:
                destination.close()

        print("A new test database copy was created.")

    else:
        print("Test database already exists.")
        print("Checking it without overwriting anything.")

    original = inspect_database(SOURCE_DATABASE)
    test = inspect_database(TEST_DATABASE)

    if original["tables"] != test["tables"]:
        raise RuntimeError(
            "The original and test databases have different table lists. "
            "The test database was not modified."
        )

    if original["schema"] != test["schema"]:
        raise RuntimeError(
            "The original and test databases have different schemas. "
            "The test database was not modified."
        )

    if original["row_counts"] != test["row_counts"]:
        differences = []

        for table in original["tables"]:
            source_count = original["row_counts"][table]
            test_count = test["row_counts"][table]

            if source_count != test_count:
                differences.append(
                    f"{table}: original={source_count}, test={test_count}"
                )

        raise RuntimeError(
            "Table row counts do not match:\n"
            + "\n".join(differences)
        )

    print()
    print("Database verification successful.")
    print(f"Original: {SOURCE_DATABASE}")
    print(f"Test:     {TEST_DATABASE}")
    print(f"Tables verified: {len(original['tables'])}")
    print("Schema comparison: MATCH")
    print("Table row counts: MATCH")
    print("Integrity checks: OK")
    print("Foreign key checks: OK")
    print("No existing database was overwritten.")


if __name__ == "__main__":
    main()
