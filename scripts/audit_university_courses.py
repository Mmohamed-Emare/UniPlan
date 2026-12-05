
from pathlib import Path
import sqlite3
import sys
from collections import defaultdict


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATABASE_PATH = (
    PROJECT_ROOT
    / "app"
    / "database"
    / "uniplan_test.db"
)


def section(title):
    print("\n" + "=" * 75)
    print(title)
    print("=" * 75)


def get_scalar(connection, query, parameters=()):
    return connection.execute(
        query,
        parameters,
    ).fetchone()[0]


def audit_academic_structure(connection):
    section("1. ACADEMIC STRUCTURE")

    counts = {
        "Faculties": "FACULTY",
        "Departments": "DEPARTMENT",
        "Majors": "MAJOR",
    }

    for label, table in counts.items():
        count = get_scalar(
            connection,
            f"SELECT COUNT(*) FROM {table}",
        )
        print(f"{label:<20}: {count:,}")


def audit_course_catalog(connection):
    section("2. COURSE CATALOG")

    total_courses = get_scalar(
        connection,
        "SELECT COUNT(*) FROM COURSE",
    )

    generated_courses = get_scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM COURSE
        WHERE course_code LIKE 'UNI-%'
           OR course_code LIKE 'FENG-%'
           OR course_code LIKE 'FCAI-%'
           OR course_code LIKE 'FMED-%'
           OR course_code LIKE 'FSCI-%'
           OR course_code LIKE 'FBUS-%'
           OR course_code LIKE 'FHUM-%'
           OR course_code LIKE 'ENG-%'
           OR course_code LIKE 'CS-%'
           OR course_code LIKE 'DS-%'
           OR course_code LIKE 'AI-%'
           OR course_code LIKE 'CYB-%'
           OR course_code LIKE 'MED-%'
           OR course_code LIKE 'SCI-%'
           OR course_code LIKE 'BUS-%'
           OR course_code LIKE 'HUM-%'
        """,
    )

    total_components = get_scalar(
        connection,
        "SELECT COUNT(*) FROM COURSE_COMPONENT",
    )

    total_curriculum_mappings = get_scalar(
        connection,
        "SELECT COUNT(*) FROM MAJOR_COURSE",
    )

    total_prerequisites = get_scalar(
        connection,
        "SELECT COUNT(*) FROM COURSE_PREREQUISITE",
    )

    print(f"Total courses              : {total_courses:,}")
    print(f"Generated courses          : {generated_courses:,}")
    print(f"Course components          : {total_components:,}")
    print(f"Curriculum mappings        : {total_curriculum_mappings:,}")
    print(f"Prerequisite relationships : {total_prerequisites:,}")


def audit_major_curricula(connection):
    section("3. CURRICULUM DISTRIBUTION")

    rows = connection.execute(
        """
        SELECT
            m.major_code,
            m.major_name,
            mc.academic_year,
            mc.recommended_term,
            mc.course_category,
            COUNT(*) AS course_count
        FROM MAJOR m
        LEFT JOIN MAJOR_COURSE mc
            ON mc.major_id = m.major_id
        GROUP BY
            m.major_id,
            mc.academic_year,
            mc.recommended_term,
            mc.course_category
        ORDER BY
            m.major_code,
            mc.academic_year,
            mc.recommended_term,
            mc.course_category
        """
    ).fetchall()

    current_major = None
    major_totals = defaultdict(int)

    for row in rows:
        major_code = row["major_code"]

        if major_code != current_major:
            current_major = major_code
            print(f"\n{major_code} - {row['major_name']}")

        if row["academic_year"] is None:
            print("  No curriculum courses assigned")
            continue

        key = (
            major_code,
            row["academic_year"],
            row["recommended_term"],
        )

        major_totals[key] += row["course_count"]

        print(
            f"  Year {row['academic_year']} | "
            f"{row['recommended_term']:<6} | "
            f"{row['course_category']:<25} | "
            f"{row['course_count']} courses"
        )

    section("4. CURRICULUM TOTALS PER MAJOR")

    totals = connection.execute(
        """
        SELECT
            m.major_code,
            m.major_name,
            COUNT(mc.major_course_id) AS course_count,
            COUNT(DISTINCT mc.academic_year) AS year_count
        FROM MAJOR m
        LEFT JOIN MAJOR_COURSE mc
            ON mc.major_id = m.major_id
        GROUP BY m.major_id
        ORDER BY m.major_code
        """
    ).fetchall()

    for row in totals:
        print(
            f"{row['major_code']:<8} "
            f"{row['course_count']:>3} courses | "
            f"{row['year_count']} academic years | "
            f"{row['major_name']}"
        )


def audit_course_components(connection):
    section("5. COURSE COMPONENTS")

    rows = connection.execute(
        """
        SELECT
            cc.component_type,
            COUNT(*) AS component_count
        FROM COURSE_COMPONENT cc
        GROUP BY cc.component_type
        ORDER BY cc.component_type
        """
    ).fetchall()

    for row in rows:
        print(
            f"{row['component_type']:<12}: "
            f"{row['component_count']:,}"
        )

    missing = connection.execute(
        """
        SELECT
            c.course_code,
            c.title
        FROM COURSE c
        LEFT JOIN COURSE_COMPONENT cc
            ON cc.course_id = c.course_id
        WHERE c.is_active = 1
        GROUP BY c.course_id
        HAVING COUNT(cc.component_id) = 0
        ORDER BY c.course_code
        """
    ).fetchall()

    print(f"\nActive courses without components: {len(missing)}")

    for row in missing[:30]:
        print(
            f"  {row['course_code']} - {row['title']}"
        )

    if len(missing) > 30:
        print(f"  ... and {len(missing) - 30} more")


def audit_prerequisites(connection):
    section("6. PREREQUISITE VALIDATION")

    self_dependencies = get_scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM COURSE_PREREQUISITE
        WHERE course_id = prerequisite_course_id
        """,
    )

    invalid_courses = connection.execute(
        """
        SELECT
            cp.course_id,
            cp.prerequisite_course_id
        FROM COURSE_PREREQUISITE cp
        LEFT JOIN COURSE c
            ON c.course_id = cp.course_id
        LEFT JOIN COURSE p
            ON p.course_id = cp.prerequisite_course_id
        WHERE c.course_id IS NULL
           OR p.course_id IS NULL
        """
    ).fetchall()

    print(f"Self dependencies : {self_dependencies}")
    print(f"Invalid references: {len(invalid_courses)}")

    if invalid_courses:
        for row in invalid_courses:
            print(
                f"  Course ID {row['course_id']} "
                f"requires missing course "
                f"{row['prerequisite_course_id']}"
            )

    rows = connection.execute(
        """
        SELECT
            c.course_code,
            c.title,
            p.course_code AS prerequisite_code,
            p.title AS prerequisite_title
        FROM COURSE_PREREQUISITE cp
        JOIN COURSE c
            ON c.course_id = cp.course_id
        JOIN COURSE p
            ON p.course_id = cp.prerequisite_course_id
        ORDER BY c.course_code
        """
    ).fetchall()

    print("\nPrerequisite relationships:")

    for row in rows[:50]:
        print(
            f"  {row['course_code']} requires "
            f"{row['prerequisite_code']}"
        )

    if len(rows) > 50:
        print(f"  ... and {len(rows) - 50} more")

    # Detect cycles using depth-first search.
    graph = defaultdict(list)

    for row in connection.execute(
        """
        SELECT course_id, prerequisite_course_id
        FROM COURSE_PREREQUISITE
        """
    ):
        graph[row["course_id"]].append(
            row["prerequisite_course_id"]
        )

    visiting = set()
    visited = set()
    cycles = []

    def visit(course_id, path):
        if course_id in visiting:
            cycle_start = path.index(course_id)
            cycles.append(
                path[cycle_start:] + [course_id]
            )
            return

        if course_id in visited:
            return

        visiting.add(course_id)
        path.append(course_id)

        for prerequisite_id in graph[course_id]:
            visit(prerequisite_id, path)

        path.pop()
        visiting.remove(course_id)
        visited.add(course_id)

    all_course_ids = {
        row["course_id"]
        for row in connection.execute(
            "SELECT course_id FROM COURSE"
        )
    }

    for course_id in all_course_ids:
        if course_id not in visited:
            visit(course_id, [])

    print(f"\nPrerequisite cycles detected: {len(cycles)}")

    for cycle in cycles[:10]:
        codes = []

        for course_id in cycle:
            row = connection.execute(
                """
                SELECT course_code
                FROM COURSE
                WHERE course_id = ?
                """,
                (course_id,),
            ).fetchone()

            codes.append(
                row["course_code"] if row else str(course_id)
            )

        print("  " + " -> ".join(codes))


def audit_course_ownership(connection):
    section("7. COURSE DEPARTMENT OWNERSHIP")

    missing = connection.execute(
        """
        SELECT
            c.course_code,
            c.title,
            c.department
        FROM COURSE c
        LEFT JOIN DEPARTMENT d
            ON d.department_id = c.department_id
        WHERE c.department_id IS NOT NULL
          AND d.department_id IS NULL
        """
    ).fetchall()

    linked = get_scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM COURSE
        WHERE department_id IS NOT NULL
        """,
    )

    unlinked = get_scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM COURSE
        WHERE department_id IS NULL
        """,
    )

    print(f"Courses linked to departments: {linked}")
    print(f"Courses without department link: {unlinked}")
    print(f"Invalid department references: {len(missing)}")


def audit_foreign_keys(connection):
    section("8. DATABASE INTEGRITY")

    integrity = connection.execute(
        "PRAGMA integrity_check"
    ).fetchall()

    foreign_keys = connection.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    print(
        "Integrity check:",
        integrity[0][0] if integrity else "No result",
    )

    print(
        "Foreign key violations:",
        len(foreign_keys),
    )

    for row in foreign_keys[:20]:
        print(f"  {tuple(row)}")


def main():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Test database not found:\n{DATABASE_PATH}"
        )

    # Open in read-only mode to prevent accidental modification.
    connection = sqlite3.connect(
        f"file:{DATABASE_PATH.as_posix()}?mode=ro",
        uri=True,
    )

    connection.row_factory = sqlite3.Row

    try:
        print("UNIPLAN UNIVERSITY DATA AUDIT")
        print(f"Database: {DATABASE_PATH}")
        print("Mode: READ ONLY")

        audit_academic_structure(connection)
        audit_course_catalog(connection)
        audit_major_curricula(connection)
        audit_course_components(connection)
        audit_prerequisites(connection)
        audit_course_ownership(connection)
        audit_foreign_keys(connection)

        section("AUDIT COMPLETED")
        print("No database records were modified.")

    finally:
        connection.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\nAudit failed: {error}")
        sys.exit(1)
