
import sqlite3
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "app" / "database" / "uniplan_test.db"

LEGACY_CODES = [
    "CSAI 101",
    "CSAI 102",
    "CSAI 203",
    "CSAI 204",
    "CSAI 205",
    "CSAI 210",
    "CSAI 299",
    "DSAI 201",
    "DSAI 202",
    "MATH 103",
    "MATH 104",
]


def heading(title):
    print("\n" + "=" * 100)
    print(title)
    print("=" * 100)


def normalize(value):
    if value is None:
        return ""

    value = str(value).lower().strip()
    value = re.sub(r"[^a-z0-9]+", " ", value)

    return " ".join(value.split())


def quote_identifier(name):
    return '"' + str(name).replace('"', '""') + '"'


def get_tables(conn):
    rows = conn.execute("""
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name NOT LIKE 'sqlite_%'
        ORDER BY name
    """).fetchall()

    return [row["name"] for row in rows]


def get_columns(conn, table):
    return [
        row["name"]
        for row in conn.execute(
            f"PRAGMA table_info({quote_identifier(table)})"
        ).fetchall()
    ]


def get_course_title(course):
    return course["title"]


def get_course(conn, code):
    return conn.execute("""
        SELECT *
        FROM COURSE
        WHERE UPPER(TRIM(course_code)) = UPPER(TRIM(?))
        LIMIT 1
    """, (code,)).fetchone()


def get_course_by_id(conn, course_id):
    return conn.execute("""
        SELECT *
        FROM COURSE
        WHERE course_id = ?
    """, (course_id,)).fetchone()


def print_row(row, indent="  "):
    if row is None:
        print(indent + "(none)")
        return

    for key in row.keys():
        print(f"{indent}{key}: {row[key]}")


def find_similar_courses(conn, course):
    target_title = normalize(get_course_title(course))

    rows = conn.execute("""
        SELECT *
        FROM COURSE
        WHERE course_id != ?
        ORDER BY course_code
    """, (course["course_id"],)).fetchall()

    exact = []
    partial = []

    for candidate in rows:
        candidate_title = normalize(get_course_title(candidate))

        if candidate_title == target_title:
            exact.append(candidate)

        elif (
            target_title in candidate_title
            or candidate_title in target_title
        ):
            partial.append(candidate)

    return exact, partial


def get_major_mappings(conn, course_id):
    if "MAJOR_COURSE" not in get_tables(conn):
        return []

    columns = get_columns(conn, "MAJOR_COURSE")

    if "course_id" not in columns:
        return []

    rows = conn.execute("""
        SELECT *
        FROM MAJOR_COURSE
        WHERE course_id = ?
    """, (course_id,)).fetchall()

    results = []

    for row in rows:
        item = dict(row)

        if "major_id" in columns and "MAJOR" in get_tables(conn):
            major_columns = get_columns(conn, "MAJOR")

            if "major_id" in major_columns:
                major = conn.execute("""
                    SELECT *
                    FROM MAJOR
                    WHERE major_id = ?
                """, (row["major_id"],)).fetchone()

                item["major_details"] = (
                    dict(major) if major else None
                )

        results.append(item)

    return results


def get_components(conn, course_id):
    if "COURSE_COMPONENT" not in get_tables(conn):
        return []

    columns = get_columns(conn, "COURSE_COMPONENT")

    if "course_id" not in columns:
        return []

    return conn.execute("""
        SELECT *
        FROM COURSE_COMPONENT
        WHERE course_id = ?
        ORDER BY component_id
    """, (course_id,)).fetchall()


def get_sections(conn, course_id):
    if "SECTION" not in get_tables(conn):
        return []

    columns = get_columns(conn, "SECTION")

    if "course_id" not in columns:
        return []

    return conn.execute("""
        SELECT *
        FROM SECTION
        WHERE course_id = ?
        ORDER BY section_id
    """, (course_id,)).fetchall()


def get_prerequisites(conn, course_id):
    if "COURSE_PREREQUISITE" not in get_tables(conn):
        return [], []

    columns = get_columns(conn, "COURSE_PREREQUISITE")

    required_columns = {
        "course_id",
        "prerequisite_course_id"
    }

    if not required_columns.issubset(set(columns)):
        return [], []

    requires = conn.execute("""
        SELECT
            cp.course_id,
            cp.prerequisite_course_id,
            c.course_code AS dependent_code,
            c.title AS dependent_title
        FROM COURSE_PREREQUISITE cp
        LEFT JOIN COURSE c
            ON c.course_id = cp.course_id
        WHERE cp.course_id = ?
        ORDER BY cp.prerequisite_course_id
    """, (course_id,)).fetchall()

    required_by = conn.execute("""
        SELECT
            cp.course_id,
            cp.prerequisite_course_id,
            c.course_code AS prerequisite_code,
            c.title AS prerequisite_title
        FROM COURSE_PREREQUISITE cp
        LEFT JOIN COURSE c
            ON c.course_id = cp.prerequisite_course_id
        WHERE cp.prerequisite_course_id = ?
        ORDER BY cp.course_id
    """, (course_id,)).fetchall()

    return requires, required_by


def get_section_children(conn, section_ids):
    results = []

    if not section_ids:
        return results

    for table in get_tables(conn):
        if table == "SECTION":
            continue

        columns = get_columns(conn, table)

        if "section_id" not in columns:
            continue

        placeholders = ",".join("?" for _ in section_ids)

        rows = conn.execute(
            f"""
            SELECT *
            FROM {quote_identifier(table)}
            WHERE section_id IN ({placeholders})
            """,
            section_ids
        ).fetchall()

        if rows:
            results.append((table, rows))

    return results


def get_other_course_references(conn, course_id):
    results = []

    for table in get_tables(conn):
        if table in ("COURSE", "COURSE_PREREQUISITE"):
            continue

        columns = get_columns(conn, table)

        for column in columns:
            if column not in (
                "course_id",
                "prerequisite_course_id"
            ):
                continue

            rows = conn.execute(
                f"""
                SELECT *
                FROM {quote_identifier(table)}
                WHERE {quote_identifier(column)} = ?
                """,
                (course_id,)
            ).fetchall()

            if rows:
                results.append((table, column, rows))

    return results


def analyze_course(conn, code):
    course = get_course(conn, code)

    heading(f"LEGACY COURSE: {code}")

    if course is None:
        print("STATUS: Course code not found.")
        return

    course_id = course["course_id"]

    print("\n[1] COURSE DETAILS")
    print_row(course)

    exact, partial = find_similar_courses(conn, course)

    print("\n[2] EXACT TITLE MATCHES")

    if not exact:
        print("No exact title matches.")
    else:
        for candidate in exact:
            print("\nCandidate:")
            print_row(candidate)

            print(
                "  Major mappings:",
                len(get_major_mappings(conn, candidate["course_id"]))
            )

            print(
                "  Components:",
                len(get_components(conn, candidate["course_id"]))
            )

            print(
                "  Sections:",
                len(get_sections(conn, candidate["course_id"]))
            )

    print("\n[3] PARTIAL TITLE MATCHES")

    if not partial:
        print("No partial title matches.")
    else:
        for candidate in partial:
            print(
                f"  {candidate['course_code']} | "
                f"{get_course_title(candidate)} | "
                f"ID={candidate['course_id']}"
            )

    mappings = get_major_mappings(conn, course_id)

    print(f"\n[4] MAJOR CURRICULUM MAPPINGS: {len(mappings)}")

    for mapping in mappings:
        print("  ", mapping)

    components = get_components(conn, course_id)

    print(f"\n[5] COMPONENTS: {len(components)}")

    for component in components:
        print_row(component)

    sections = get_sections(conn, course_id)

    print(f"\n[6] SECTIONS: {len(sections)}")

    section_ids = []

    for section in sections:
        print_row(section)
        section_ids.append(section["section_id"])

    children = get_section_children(conn, section_ids)

    print("\n[7] SECTION-RELATED RECORDS")

    if not children:
        print("No child records found.")
    else:
        for table, rows in children:
            print(f"\n{table}: {len(rows)} record(s)")

            for row in rows:
                print_row(row)

    requires, required_by = get_prerequisites(conn, course_id)

    print(
        "\n[8] PREREQUISITES REQUIRED BY THIS COURSE: "
        f"{len(requires)}"
    )

    for row in requires:
        print_row(row)

    print(
        "\n[9] COURSES THAT REQUIRE THIS COURSE: "
        f"{len(required_by)}"
    )

    for row in required_by:
        print_row(row)

    references = get_other_course_references(conn, course_id)

    print("\n[10] OTHER DIRECT COURSE REFERENCES")

    if not references:
        print("No other direct references found.")
    else:
        for table, column, rows in references:
            print(f"\n{table}.{column}: {len(rows)} record(s)")

            for row in rows:
                print_row(row)

    print("\n[11] PRELIMINARY CLASSIFICATION")

    if sections or requires or required_by or references:
        print("KEEP / REVIEW")
        print(
            "Reason: Existing operational or academic "
            "relationships exist."
        )

    elif mappings and exact:
        print("MERGE CANDIDATE - REVIEW REQUIRED")
        print(
            "Reason: Exact-title candidate and curriculum "
            "mappings exist."
        )

    elif exact:
        print("REVIEW")
        print(
            "Reason: Exact-title candidate exists, "
            "but equivalence is unverified."
        )

    else:
        print("REVIEW")
        print(
            "Reason: No safe replacement has been established."
        )


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DB_PATH}"
        )

    conn = sqlite3.connect(
        f"file:{DB_PATH.as_posix()}?mode=ro",
        uri=True
    )

    conn.row_factory = sqlite3.Row

    try:
        heading("UNIPLAN - LEGACY COURSE MIGRATION ANALYSIS")

        print(f"Database: {DB_PATH}")
        print("Mode: READ ONLY")
        print("No database records will be modified.")

        course_columns = get_columns(conn, "COURSE")

        required_columns = {
            "course_id",
            "course_code",
            "title"
        }

        missing = required_columns - set(course_columns)

        if missing:
            raise RuntimeError(
                "COURSE table is missing required columns: "
                + ", ".join(sorted(missing))
            )

        print("\nCOURSE columns:", ", ".join(course_columns))

        for code in LEGACY_CODES:
            analyze_course(conn, code)

        heading("FINAL DATABASE INTEGRITY")

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        foreign_keys = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print("Integrity check:", integrity)
        print("Foreign key violations:", len(foreign_keys))

        for violation in foreign_keys:
            print(dict(violation))

        heading("ANALYSIS COMPLETED")

        print("READ ONLY: no data was modified.")
        print("Original uniplan.db was not accessed.")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
