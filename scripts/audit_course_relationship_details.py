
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


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def connect_read_only():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(DATABASE_PATH)

    uri = DATABASE_PATH.as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    return connection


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
        f"PRAGMA table_info({quote(table)})"
    ).fetchall()


def print_section(title):
    print("\n" + "=" * 85)
    print(title)
    print("=" * 85)


def print_records(records):
    if not records:
        print("No records found.")
        return

    for index, record in enumerate(records, start=1):
        print(f"\nRecord {index}:")
        for key, value in dict(record).items():
            print(f"  {key}: {value}")


def get_course(connection, code):
    return connection.execute(
        """
        SELECT *
        FROM COURSE
        WHERE UPPER(TRIM(course_code)) = UPPER(?)
        """,
        (code,)
    ).fetchone()


def main():
    print("=" * 85)
    print("UNIPLAN - COURSE RELATIONSHIP DETAILS AUDIT")
    print("=" * 85)
    print(f"Database: {DATABASE_PATH}")
    print("Mode: READ ONLY")
    print("No records will be modified.")

    connection = connect_read_only()

    try:
        tables = get_tables(connection)

        courses = {}

        print_section("1. TARGET COURSES")

        for code in TARGET_CODES:
            course = get_course(connection, code)

            if course is None:
                print(f"{code}: NOT FOUND")
                continue

            courses[code] = dict(course)

            print(
                f'{code}: ID={course["course_id"]}, '
                f'Title={course["title"]}'
            )

        # ----------------------------------------------------
        # 2. SECTION records
        # ----------------------------------------------------

        section_ids = set()

        print_section("2. SECTIONS LINKED TO TARGET COURSES")

        for code, course in courses.items():
            course_id = course["course_id"]

            rows = connection.execute(
                """
                SELECT *
                FROM SECTION
                WHERE course_id = ?
                """,
                (course_id,)
            ).fetchall()

            print(f"\n{code}: {len(rows)} section(s)")

            for row in rows:
                record = dict(row)
                print(record)

                if "section_id" in record:
                    section_ids.add(record["section_id"])

        # ----------------------------------------------------
        # 3. SECTION-related records
        # ----------------------------------------------------

        print_section("3. RECORDS CONNECTED TO THESE SECTIONS")

        if not section_ids:
            print("No section IDs were found.")
        else:
            for table in tables:
                if table == "SECTION":
                    continue

                columns = get_columns(connection, table)

                section_column = next(
                    (
                        column["name"]
                        for column in columns
                        if column["name"].lower() == "section_id"
                    ),
                    None
                )

                if not section_column:
                    continue

                placeholders = ", ".join(
                    "?" for _ in section_ids
                )

                query = (
                    f"SELECT * FROM {quote(table)} "
                    f"WHERE {quote(section_column)} "
                    f"IN ({placeholders})"
                )

                rows = connection.execute(
                    query,
                    tuple(section_ids)
                ).fetchall()

                if rows:
                    print(
                        f"\n{table}: {len(rows)} related record(s)"
                    )
                    print_records(rows)

        # ----------------------------------------------------
        # 4. Prerequisite relationships
        # ----------------------------------------------------

        print_section("4. PREREQUISITE RELATIONSHIPS")

        target_ids = {
            course["course_id"]
            for course in courses.values()
        }

        if "COURSE_PREREQUISITE" not in tables:
            print("COURSE_PREREQUISITE table not found.")
        else:
            prerequisite_rows = connection.execute(
                """
                SELECT
                    cp.*,
                    c1.course_code AS course_code,
                    c1.title AS course_title,
                    c2.course_code AS prerequisite_code,
                    c2.title AS prerequisite_title
                FROM COURSE_PREREQUISITE cp
                LEFT JOIN COURSE c1
                    ON c1.course_id = cp.course_id
                LEFT JOIN COURSE c2
                    ON c2.course_id = cp.prerequisite_course_id
                WHERE cp.course_id IN (
                    SELECT course_id
                    FROM COURSE
                    WHERE UPPER(TRIM(course_code)) IN (
                        'CSAI 101',
                        'FCAI-101',
                        'CSAI 204',
                        'FCAI-103',
                        'DSAI 202',
                        'DS-101'
                    )
                )
                OR cp.prerequisite_course_id IN (
                    SELECT course_id
                    FROM COURSE
                    WHERE UPPER(TRIM(course_code)) IN (
                        'CSAI 101',
                        'FCAI-101',
                        'CSAI 204',
                        'FCAI-103',
                        'DSAI 202',
                        'DS-101'
                    )
                )
                ORDER BY cp.course_id, cp.prerequisite_course_id
                """
            ).fetchall()

            print(
                f"Total related prerequisite records: "
                f"{len(prerequisite_rows)}"
            )

            print_records(prerequisite_rows)

        # ----------------------------------------------------
        # 5. Other course-related tables
        # ----------------------------------------------------

        print_section("5. OTHER DIRECT COURSE REFERENCES")

        ignored_tables = {
            "COURSE",
            "COURSE_PREREQUISITE",
            "SECTION",
            "COURSE_COMPONENT",
            "MAJOR_COURSE",
        }

        for table in tables:
            if table in ignored_tables:
                continue

            columns = get_columns(connection, table)

            course_column = next(
                (
                    column["name"]
                    for column in columns
                    if column["name"].lower() == "course_id"
                ),
                None
            )

            if not course_column:
                continue

            placeholders = ", ".join(
                "?" for _ in target_ids
            )

            query = (
                f"SELECT * FROM {quote(table)} "
                f"WHERE {quote(course_column)} "
                f"IN ({placeholders})"
            )

            rows = connection.execute(
                query,
                tuple(target_ids)
            ).fetchall()

            if rows:
                print(
                    f"\n{table}: {len(rows)} related record(s)"
                )
                print_records(rows)

        # ----------------------------------------------------
        # 6. Final checks
        # ----------------------------------------------------

        print_section("6. DATABASE INTEGRITY")

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        for row in integrity:
            print(row[0])

        foreign_keys = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print(
            f"Foreign key violations: {len(foreign_keys)}"
        )

        print_section("AUDIT COMPLETED")

        print("READ ONLY: no data was modified.")
        print("Original uniplan.db was not accessed.")

    finally:
        connection.close()


if __name__ == "__main__":
    main()
