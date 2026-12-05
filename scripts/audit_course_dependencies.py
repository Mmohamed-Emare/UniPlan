from pathlib import Path
import sqlite3

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATABASE_PATH = (
    PROJECT_ROOT / "app" / "database" / "uniplan_test.db"
)

TARGET_CODES = [
    "CSAI 101",
    "FCAI-101",
    "CSAI 204",
    "FCAI-103",
    "DSAI 202",
    "DS-101",
]

SAMPLE_LIMIT = 10


def connect_read_only():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DATABASE_PATH}"
        )

    uri = DATABASE_PATH.as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def quote_identifier(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def section(title):
    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


def get_tables(connection):
    rows = connection.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()

    return [row["name"] for row in rows]


def get_columns(connection, table):
    return connection.execute(
        f"PRAGMA table_info({quote_identifier(table)})"
    ).fetchall()


def get_foreign_keys(connection, table):
    return connection.execute(
        f"PRAGMA foreign_key_list({quote_identifier(table)})"
    ).fetchall()


def get_course_records(connection):
    rows = connection.execute(
        """
        SELECT *
        FROM COURSE
        WHERE UPPER(TRIM(course_code)) IN (
            'CSAI 101',
            'FCAI-101',
            'CSAI 204',
            'FCAI-103',
            'DSAI 202',
            'DS-101'
        )
        ORDER BY course_code
        """
    ).fetchall()

    return {
        row["course_code"]: dict(row)
        for row in rows
    }


def find_course_id_column(columns):
    for column in columns:
        if column["name"].lower() == "course_id":
            return column["name"]

    return None


def find_primary_key(columns):
    primary_keys = [
        column["name"]
        for column in columns
        if column["pk"] > 0
    ]

    return primary_keys


def main():
    print("=" * 80)
    print("UNIPLAN - COURSE DEPENDENCY AUDIT")
    print("=" * 80)
    print(f"Database: {DATABASE_PATH}")
    print("Mode: READ ONLY")
    print("No database records will be modified.")

    connection = connect_read_only()

    try:
        tables = get_tables(connection)

        if "COURSE" not in tables:
            print("ERROR: COURSE table not found.")
            return

        course_records = get_course_records(connection)

        section("1. TARGET COURSE RECORDS")

        for code in TARGET_CODES:
            record = course_records.get(code)

            if record:
                print(
                    f'{code}: course_id={record.get("course_id")}, '
                    f'title={record.get("title")}'
                )
            else:
                print(f"{code}: NOT FOUND")

        target_ids = {
            code: record["course_id"]
            for code, record in course_records.items()
        }

        section("2. DATABASE TABLES")

        print(f"Total tables: {len(tables)}")

        for table in tables:
            print("-", table)

        # Each dependency contains:
        # table, column, dependency type, referenced column.
        dependencies = []

        for table in tables:
            columns = get_columns(connection, table)
            foreign_keys = get_foreign_keys(connection, table)

            # Detect explicit foreign keys referencing COURSE.
            for fk in foreign_keys:
                if fk["table"].upper() == "COURSE":
                    dependencies.append({
                        "table": table,
                        "column": fk["from"],
                        "type": "FOREIGN KEY",
                        "referenced_column": fk["to"],
                    })

            # Also detect course_id columns without an FK.
            course_id_column = find_course_id_column(columns)

            if course_id_column:
                already_found = any(
                    item["table"] == table
                    and item["column"] == course_id_column
                    for item in dependencies
                )

                if not already_found:
                    dependencies.append({
                        "table": table,
                        "column": course_id_column,
                        "type": "COURSE_ID COLUMN (NO FK FOUND)",
                        "referenced_column": "course_id",
                    })

        section("3. DETECTED COURSE DEPENDENCIES")

        if not dependencies:
            print("No course dependencies detected.")
        else:
            for item in dependencies:
                print(
                    f'{item["table"]}.{item["column"]} '
                    f'[{item["type"]}]'
                )

        section("4. RECORD COUNTS FOR EACH TARGET COURSE")

        for code in TARGET_CODES:
            course_id = target_ids.get(code)

            print(f"\n--- {code} ---")

            if course_id is None:
                print("Course not found; skipped.")
                continue

            print(f"course_id: {course_id}")

            found_any = False

            for item in dependencies:
                table = item["table"]
                column = item["column"]

                table_q = quote_identifier(table)
                column_q = quote_identifier(column)

                try:
                    count = connection.execute(
                        f"""
                        SELECT COUNT(*)
                        FROM {table_q}
                        WHERE {column_q} = ?
                        """,
                        (course_id,)
                    ).fetchone()[0]

                    if count == 0:
                        continue

                    found_any = True

                    columns = get_columns(connection, table)
                    primary_keys = find_primary_key(columns)

                    select_columns = primary_keys[:3]

                    if not select_columns:
                        select_columns = [column]

                    select_sql = ", ".join(
                        quote_identifier(name)
                        for name in select_columns
                    )

                    samples = connection.execute(
                        f"""
                        SELECT {select_sql}
                        FROM {table_q}
                        WHERE {column_q} = ?
                        LIMIT ?
                        """,
                        (course_id, SAMPLE_LIMIT)
                    ).fetchall()

                    sample_values = [
                        tuple(row)
                        for row in samples
                    ]

                    print(
                        f'{table}.{column}: {count} record(s) '
                        f'[{item["type"]}]'
                    )
                    print(f"  Sample IDs: {sample_values}")

                except sqlite3.Error as error:
                    print(
                        f"Could not inspect {table}.{column}: {error}"
                    )

            if not found_any:
                print("No matching records found in detected dependencies.")

        section("5. SUMMARY BY TABLE")

        for item in dependencies:
            table = item["table"]
            column = item["column"]

            total = connection.execute(
                f"""
                SELECT COUNT(*)
                FROM {quote_identifier(table)}
                WHERE {quote_identifier(column)} IS NOT NULL
                """
            ).fetchone()[0]

            print(
                f'{table}.{column}: '
                f'{total} non-NULL record(s)'
            )

        section("6. DATABASE INTEGRITY")

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        for row in integrity:
            print(row[0])

        foreign_key_errors = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print(
            f"Foreign key violations: {len(foreign_key_errors)}"
        )

        for row in foreign_key_errors[:SAMPLE_LIMIT]:
            print(tuple(row))

        section("AUDIT COMPLETED")

        print("READ ONLY: no records were changed.")
        print("Original uniplan.db was not accessed.")
        print(
            "Note: columns with names other than course_id "
            "may require a separate manual relationship review."
        )

    finally:
        connection.close()


if __name__ == "__main__":
    main()
