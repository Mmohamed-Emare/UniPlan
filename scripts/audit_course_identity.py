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


def connect_read_only():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(DATABASE_PATH)

    uri = DATABASE_PATH.as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def columns(connection, table):
    return {
        row["name"]
        for row in connection.execute(
            f'PRAGMA table_info("{table}")'
        )
    }


def choose(existing, candidates):
    return next(
        (name for name in candidates if name in existing),
        None
    )


def section(title):
    print("\n" + "=" * 75)
    print(title)
    print("=" * 75)


def main():
    print("=" * 75)
    print("UNIPLAN - COURSE IDENTITY AUDIT")
    print("=" * 75)
    print(f"Database: {DATABASE_PATH}")
    print("Mode: READ ONLY")
    print("No database records will be modified.")

    connection = connect_read_only()

    try:
        course_cols = columns(connection, "COURSE")
        mapping_cols = columns(connection, "MAJOR_COURSE")
        major_cols = columns(connection, "MAJOR")
        component_cols = columns(connection, "COURSE_COMPONENT")
        department_cols = columns(connection, "DEPARTMENT")

        course_id = choose(course_cols, ["course_id", "id"])
        code_col = choose(course_cols, ["course_code", "code"])
        title_col = choose(
            course_cols, ["title", "course_name", "name"]
        )
        department_id_col = choose(
            course_cols, ["department_id"]
        )

        mapping_course_id = choose(mapping_cols, ["course_id"])
        mapping_major_id = choose(mapping_cols, ["major_id"])

        major_id = choose(major_cols, ["major_id", "id"])
        major_name = choose(major_cols, ["major_name", "name"])

        component_course_id = choose(
            component_cols, ["course_id"]
        )

        department_id = choose(
            department_cols, ["department_id", "id"]
        )
        department_name = choose(
            department_cols, ["department_name", "name"]
        )

        required = {
            "COURSE.course_id": course_id,
            "COURSE.course_code": code_col,
            "COURSE.title": title_col,
            "MAJOR_COURSE.course_id": mapping_course_id,
            "MAJOR_COURSE.major_id": mapping_major_id,
            "MAJOR.major_id": major_id,
            "MAJOR.major_name": major_name,
            "COURSE_COMPONENT.course_id": component_course_id,
        }

        missing = [key for key, value in required.items() if not value]

        if missing:
            section("SCHEMA CHECK")
            print("Missing expected columns:")
            for item in missing:
                print("-", item)
            return

        section("1. TARGET COURSE RECORDS")

        for code in TARGET_CODES:
            course = connection.execute(
                f"""
                SELECT *
                FROM COURSE
                WHERE UPPER(TRIM("{code_col}")) = UPPER(?)
                """,
                (code,)
            ).fetchone()

            print(f"\n--- {code} ---")

            if course is None:
                print("NOT FOUND")
                continue

            for key in course.keys():
                print(f"{key}: {course[key]}")

            current_id = course[course_id]

            section(f"COMPONENTS: {code}")

            components = connection.execute(
                f"""
                SELECT *
                FROM COURSE_COMPONENT
                WHERE "{component_course_id}" = ?
                """,
                (current_id,)
            ).fetchall()

            if components:
                for component in components:
                    print(dict(component))
            else:
                print("No components")

            section(f"MAJORS USING COURSE: {code}")

            majors = connection.execute(
                f"""
                SELECT m."{major_name}"
                FROM MAJOR m
                JOIN MAJOR_COURSE mc
                  ON mc."{mapping_major_id}" = m."{major_id}"
                WHERE mc."{mapping_course_id}" = ?
                ORDER BY m."{major_name}"
                """,
                (current_id,)
            ).fetchall()

            if majors:
                for major in majors:
                    print("-", major[0])
            else:
                print("Not mapped to any major")

            section(f"DEPARTMENT: {code}")

            if department_id_col:
                dep_id = course[department_id_col]
                print("Department ID:", dep_id)

                if dep_id is not None and department_id and department_name:
                    department = connection.execute(
                        f"""
                        SELECT "{department_name}"
                        FROM DEPARTMENT
                        WHERE "{department_id}" = ?
                        """,
                        (dep_id,)
                    ).fetchone()

                    print(
                        "Department name:",
                        department[0] if department else "Not found"
                    )
                else:
                    print("No department assigned")
            else:
                print("COURSE.department_id column not found")

        section("2. DUPLICATE COURSE TITLES")

        duplicates = connection.execute(
            f"""
            SELECT
                LOWER(TRIM("{title_col}")) AS normalized_title,
                COUNT(*) AS occurrences,
                GROUP_CONCAT("{code_col}", ' | ') AS codes
            FROM COURSE
            WHERE "{title_col}" IS NOT NULL
            GROUP BY LOWER(TRIM("{title_col}"))
            HAVING COUNT(*) > 1
            ORDER BY normalized_title
            """
        ).fetchall()

        if duplicates:
            for row in duplicates:
                print(
                    f'{row["normalized_title"]} | '
                    f'{row["occurrences"]} records | '
                    f'{row["codes"]}'
                )
        else:
            print("No duplicate titles found.")

        section("3. FINAL STATUS")
        print("Course identity audit completed.")
        print("READ ONLY: no records were changed.")
        print("Original uniplan.db was not accessed.")

    finally:
        connection.close()


if __name__ == "__main__":
    main()
