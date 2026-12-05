
from pathlib import Path
import sqlite3
from collections import Counter, defaultdict


# ============================================================
# Configuration
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATABASE_PATH = PROJECT_ROOT / "app" / "database" / "uniplan_test.db"


# ============================================================
# Database helpers
# ============================================================

def connect_read_only():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Test database not found: {DATABASE_PATH}"
        )

    database_uri = DATABASE_PATH.as_uri() + "?mode=ro"

    connection = sqlite3.connect(
        database_uri,
        uri=True
    )
    connection.row_factory = sqlite3.Row

    return connection


def get_columns(connection, table_name):
    rows = connection.execute(
        f'PRAGMA table_info("{table_name}")'
    ).fetchall()

    return {row["name"] for row in rows}


def get_existing_table(connection, table_name):
    row = connection.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name = ?
        """,
        (table_name,)
    ).fetchone()

    return row is not None


def choose_column(columns, candidates):
    for candidate in candidates:
        if candidate in columns:
            return candidate

    return None


def print_section(title):
    print("\n" + "=" * 75)
    print(title)
    print("=" * 75)


def print_rows(rows, limit=30):
    rows = list(rows)

    if not rows:
        print("None found.")
        return

    for row in rows[:limit]:
        print(" | ".join(str(value) for value in row))

    if len(rows) > limit:
        print(f"... and {len(rows) - limit} more.")


# ============================================================
# Main audit
# ============================================================

def main():
    print("=" * 75)
    print("UNIPLAN - CURRICULUM QUALITY AUDIT")
    print("=" * 75)

    print(f"Database: {DATABASE_PATH}")
    print("Mode: READ ONLY")
    print("No database records will be modified.")

    connection = connect_read_only()

    try:
        required_tables = [
            "COURSE",
            "MAJOR",
            "MAJOR_COURSE",
            "COURSE_COMPONENT",
            "DEPARTMENT"
        ]

        print_section("1. DATABASE STRUCTURE")

        for table in required_tables:
            exists = get_existing_table(connection, table)
            print(f"{table}: {'FOUND' if exists else 'MISSING'}")

        missing_tables = [
            table for table in required_tables
            if not get_existing_table(connection, table)
        ]

        if missing_tables:
            print("\nCannot complete audit.")
            print("Missing tables:", ", ".join(missing_tables))
            return

        course_columns = get_columns(connection, "COURSE")
        major_columns = get_columns(connection, "MAJOR")
        mapping_columns = get_columns(connection, "MAJOR_COURSE")
        component_columns = get_columns(
            connection,
            "COURSE_COMPONENT"
        )

        course_id = choose_column(
            course_columns,
            ["course_id", "id"]
        )
        course_code = choose_column(
            course_columns,
            ["course_code", "code"]
        )
        course_title = choose_column(
            course_columns,
            ["title", "course_name", "name"]
        )
        department_id = choose_column(
            course_columns,
            ["department_id"]
        )

        major_id = choose_column(
            major_columns,
            ["major_id", "id"]
        )
        major_name = choose_column(
            major_columns,
            ["major_name", "name"]
        )
        major_code = choose_column(
            major_columns,
            ["major_code", "code"]
        )

        mapping_major_id = choose_column(
            mapping_columns,
            ["major_id"]
        )
        mapping_course_id = choose_column(
            mapping_columns,
            ["course_id"]
        )
        academic_year = choose_column(
            mapping_columns,
            ["academic_year", "year_level", "year"]
        )
        recommended_term = choose_column(
            mapping_columns,
            ["recommended_term", "term", "semester"]
        )
        course_category = choose_column(
            mapping_columns,
            ["course_category", "category"]
        )

        component_course_id = choose_column(
            component_columns,
            ["course_id"]
        )
        component_type = choose_column(
            component_columns,
            ["component_type", "type"]
        )

        required_columns = {
            "COURSE ID": course_id,
            "COURSE CODE": course_code,
            "COURSE TITLE": course_title,
            "MAJOR ID": major_id,
            "MAJOR NAME": major_name,
            "MAJOR_COURSE major_id": mapping_major_id,
            "MAJOR_COURSE course_id": mapping_course_id,
            "COURSE_COMPONENT course_id": component_course_id,
            "COURSE_COMPONENT component_type": component_type
        }

        missing_columns = [
            name for name, value in required_columns.items()
            if value is None
        ]

        if missing_columns:
            print("\nCannot complete all audit checks.")
            print("Missing expected columns:")
            for name in missing_columns:
                print(f"- {name}")
            return

        # ----------------------------------------------------
        # 2. General statistics
        # ----------------------------------------------------

        print_section("2. GENERAL CATALOG STATISTICS")

        total_courses = connection.execute(
            "SELECT COUNT(*) FROM COURSE"
        ).fetchone()[0]

        total_majors = connection.execute(
            "SELECT COUNT(*) FROM MAJOR"
        ).fetchone()[0]

        total_mappings = connection.execute(
            "SELECT COUNT(*) FROM MAJOR_COURSE"
        ).fetchone()[0]

        total_components = connection.execute(
            "SELECT COUNT(*) FROM COURSE_COMPONENT"
        ).fetchone()[0]

        print(f"Courses: {total_courses}")
        print(f"Majors: {total_majors}")
        print(f"Major-course mappings: {total_mappings}")
        print(f"Course components: {total_components}")

        # ----------------------------------------------------
        # 3. Duplicate course codes
        # ----------------------------------------------------

        print_section("3. DUPLICATE COURSE CODES")

        query = f"""
            SELECT
                "{course_code}",
                COUNT(*)
            FROM COURSE
            GROUP BY "{course_code}"
            HAVING COUNT(*) > 1
            ORDER BY COUNT(*) DESC
        """

        duplicates = connection.execute(query).fetchall()

        print(f"Duplicate code groups: {len(duplicates)}")
        print_rows(
            [
                (row[0], f"Occurrences: {row[1]}")
                for row in duplicates
            ]
        )

        # ----------------------------------------------------
        # 4. Duplicate course titles
        # ----------------------------------------------------

        print_section("4. DUPLICATE COURSE TITLES")

        query = f"""
            SELECT
                LOWER(TRIM("{course_title}")) AS normalized_title,
                COUNT(*) AS occurrences,
                GROUP_CONCAT("{course_code}", ', ')
            FROM COURSE
            WHERE "{course_title}" IS NOT NULL
              AND TRIM("{course_title}") != ''
            GROUP BY LOWER(TRIM("{course_title}"))
            HAVING COUNT(*) > 1
            ORDER BY occurrences DESC, normalized_title
        """

        duplicate_titles = connection.execute(query).fetchall()

        print(f"Duplicate title groups: {len(duplicate_titles)}")

        print_rows([
            (
                row[0],
                f"Occurrences: {row[1]}",
                f"Codes: {row[2]}"
            )
            for row in duplicate_titles
        ])

        # ----------------------------------------------------
        # 5. Courses shared between majors
        # ----------------------------------------------------

        print_section("5. COURSES SHARED BETWEEN MAJORS")

        query = f"""
            SELECT
                c."{course_code}",
                c."{course_title}",
                COUNT(DISTINCT mc."{mapping_major_id}") AS major_count
            FROM COURSE c
            JOIN MAJOR_COURSE mc
              ON mc."{mapping_course_id}" = c."{course_id}"
            GROUP BY c."{course_id}"
            HAVING COUNT(DISTINCT mc."{mapping_major_id}") > 1
            ORDER BY major_count DESC, c."{course_code}"
        """

        shared_courses = connection.execute(query).fetchall()

        print(f"Courses shared by multiple majors: {len(shared_courses)}")

        print_rows([
            (
                row[0],
                row[1],
                f"Used by {row[2]} majors"
            )
            for row in shared_courses
        ], limit=50)

        # ----------------------------------------------------
        # 6. Curriculum size per major
        # ----------------------------------------------------

        print_section("6. CURRICULUM SIZE PER MAJOR")

        major_query = f"""
            SELECT
                m."{major_id}",
                m."{major_name}",
                COUNT(mc."{mapping_course_id}") AS course_count
            FROM MAJOR m
            LEFT JOIN MAJOR_COURSE mc
              ON mc."{mapping_major_id}" = m."{major_id}"
            GROUP BY m."{major_id}", m."{major_name}"
            ORDER BY course_count, m."{major_name}"
        """

        major_sizes = connection.execute(major_query).fetchall()

        size_distribution = Counter(
            row["course_count"] for row in major_sizes
        )

        print("Course-count distribution:")

        for count, number_of_majors in sorted(
            size_distribution.items()
        ):
            print(
                f"{count} courses: "
                f"{number_of_majors} majors"
            )

        print("\nMajor details:")

        for row in major_sizes:
            print(
                f'{row["major_name"]}: '
                f'{row["course_count"]} courses'
            )

        # ----------------------------------------------------
        # 7. Curriculum structure signatures
        # ----------------------------------------------------

        print_section("7. CURRICULUM STRUCTURE SIMILARITY")

        signature_columns = [
            academic_year,
            recommended_term,
            course_category
        ]

        if all(signature_columns):
            query = f"""
                SELECT
                    m."{major_id}" AS major_id,
                    m."{major_name}" AS major_name,
                    mc."{academic_year}" AS academic_year,
                    mc."{recommended_term}" AS recommended_term,
                    mc."{course_category}" AS course_category,
                    COUNT(*) AS course_count
                FROM MAJOR m
                LEFT JOIN MAJOR_COURSE mc
                  ON mc."{mapping_major_id}" = m."{major_id}"
                GROUP BY
                    m."{major_id}",
                    m."{major_name}",
                    mc."{academic_year}",
                    mc."{recommended_term}",
                    mc."{course_category}"
                ORDER BY m."{major_name}"
            """

            rows = connection.execute(query).fetchall()

            signatures = defaultdict(list)

            for row in rows:
                if row["academic_year"] is None:
                    continue

                key = (
                    str(row["academic_year"]),
                    str(row["recommended_term"]),
                    str(row["course_category"])
                )

                signatures[row["major_id"]].append(
                    (key, row["course_count"])
                )

            normalized_signatures = {}

            for current_major_id, entries in signatures.items():
                normalized_signatures[current_major_id] = tuple(
                    sorted(entries)
                )

            signature_groups = defaultdict(list)

            for current_major_id, signature in (
                normalized_signatures.items()
            ):
                signature_groups[signature].append(current_major_id)

            repeated_groups = [
                group
                for group in signature_groups.values()
                if len(group) > 1
            ]

            print(
                "Majors with identical year/term/category "
                f"distributions: {sum(len(g) for g in repeated_groups)}"
            )

            print(
                "Number of repeated curriculum patterns: "
                f"{len(repeated_groups)}"
            )

            for index, group in enumerate(
                repeated_groups,
                start=1
            ):
                names = []

                for current_major_id in group:
                    result = connection.execute(
                        f"""
                        SELECT "{major_name}"
                        FROM MAJOR
                        WHERE "{major_id}" = ?
                        """,
                        (current_major_id,)
                    ).fetchone()

                    if result:
                        names.append(result[0])

                print(f"\nPattern {index}:")
                for name in names:
                    print(f"- {name}")

            print(
                "\nNote: identical distributions do not prove "
                "that the actual courses are identical."
            )
        else:
            print(
                "Skipped: academic year, term, or category "
                "column was not found."
            )

        # ----------------------------------------------------
        # 8. Courses without department
        # ----------------------------------------------------

        print_section("8. COURSES WITHOUT DEPARTMENT")

        if department_id:
            query = f"""
                SELECT
                    "{course_code}",
                    "{course_title}"
                FROM COURSE
                WHERE "{department_id}" IS NULL
                ORDER BY "{course_code}"
            """

            rows = connection.execute(query).fetchall()

            print(f"Courses without department: {len(rows)}")

            print_rows([
                (row[0], row[1])
                for row in rows
            ], limit=100)
        else:
            print("Skipped: COURSE.department_id does not exist.")

        # ----------------------------------------------------
        # 9. Courses without components
        # ----------------------------------------------------

        print_section("9. COURSES WITHOUT COMPONENTS")

        query = f"""
            SELECT
                c."{course_id}",
                c."{course_code}",
                c."{course_title}"
            FROM COURSE c
            LEFT JOIN COURSE_COMPONENT cc
              ON cc."{component_course_id}" = c."{course_id}"
            WHERE cc."{component_course_id}" IS NULL
            ORDER BY c."{course_code}"
        """

        courses_without_components = connection.execute(
            query
        ).fetchall()

        print(
            "Courses without components: "
            f"{len(courses_without_components)}"
        )

        print_rows([
            (row[1], row[2])
            for row in courses_without_components
        ], limit=100)

        # ----------------------------------------------------
        # 10. Component type distribution
        # ----------------------------------------------------

        print_section("10. COMPONENT TYPE DISTRIBUTION")

        query = f"""
            SELECT
                "{component_type}",
                COUNT(*)
            FROM COURSE_COMPONENT
            GROUP BY "{component_type}"
            ORDER BY COUNT(*) DESC
        """

        component_distribution = connection.execute(
            query
        ).fetchall()

        for row in component_distribution:
            print(f"{row[0]}: {row[1]}")

        # ----------------------------------------------------
        # 11. Courses without a lecture component
        # ----------------------------------------------------

        print_section("11. COURSES WITHOUT A LECTURE COMPONENT")

        query = f"""
            SELECT
                c."{course_id}",
                c."{course_code}",
                c."{course_title}"
            FROM COURSE c
            WHERE NOT EXISTS (
                SELECT 1
                FROM COURSE_COMPONENT cc
                WHERE cc."{component_course_id}" = c."{course_id}"
                  AND UPPER(TRIM(cc."{component_type}")) = 'LECTURE'
            )
            ORDER BY c."{course_code}"
        """

        courses_without_lecture = connection.execute(
            query
        ).fetchall()

        print(
            "Courses without a LECTURE component: "
            f"{len(courses_without_lecture)}"
        )

        print_rows([
            (row[1], row[2])
            for row in courses_without_lecture
        ], limit=100)

        # ----------------------------------------------------
        # 12. Major-course mapping duplicates
        # ----------------------------------------------------

        print_section("12. DUPLICATE MAJOR-COURSE MAPPINGS")

        query = f"""
            SELECT
                "{mapping_major_id}",
                "{mapping_course_id}",
                COUNT(*)
            FROM MAJOR_COURSE
            GROUP BY
                "{mapping_major_id}",
                "{mapping_course_id}"
            HAVING COUNT(*) > 1
        """

        duplicate_mappings = connection.execute(query).fetchall()

        print(
            "Duplicate major-course mapping pairs: "
            f"{len(duplicate_mappings)}"
        )

        print_rows([
            (
                row[0],
                row[1],
                f"Occurrences: {row[2]}"
            )
            for row in duplicate_mappings
        ])

        # ----------------------------------------------------
        # 13. Final database integrity checks
        # ----------------------------------------------------

        print_section("13. DATABASE INTEGRITY")

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        print("Integrity check:")
        for row in integrity:
            print(row[0])

        foreign_keys = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print(f"Foreign key violations: {len(foreign_keys)}")

        print_rows([
            tuple(row)
            for row in foreign_keys
        ])

        # ----------------------------------------------------
        # Final message
        # ----------------------------------------------------

        print_section("AUDIT COMPLETED")

        print("This audit was READ ONLY.")
        print("No records were inserted, updated, or deleted.")
        print("The original uniplan.db was not accessed.")

    finally:
        connection.close()


if __name__ == "__main__":
    main()
