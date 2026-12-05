import sqlite3
import re
from pathlib import Path
from difflib import SequenceMatcher
from collections import Counter

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "app" / "database" / "uniplan_test.db"

LEGACY_CODES = [
    "CSAI 101", "CSAI 102", "CSAI 203", "CSAI 204",
    "CSAI 205", "CSAI 210", "CSAI 299",
    "DSAI 201", "DSAI 202", "MATH 103", "MATH 104",
]

TOP_CANDIDATES = 12


def heading(text):
    print("\n" + "=" * 110)
    print(text)
    print("=" * 110)


def normalize(value):
    if value is None:
        return ""
    value = str(value).lower().strip()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def tokens(value):
    ignored = {
        "introduction", "fundamentals", "principles",
        "basic", "basics", "of", "and", "the", "in",
        "to", "for", "with", "an", "a"
    }
    return {
        word for word in normalize(value).split()
        if word not in ignored
    }


def similarity(a, b):
    na, nb = normalize(a), normalize(b)

    if not na or not nb:
        return 0.0

    sequence_score = SequenceMatcher(None, na, nb).ratio()

    ta, tb = tokens(a), tokens(b)

    if ta and tb:
        overlap = len(ta & tb) / len(ta | tb)
    else:
        overlap = 0.0

    return round((sequence_score * 0.55 + overlap * 0.45) * 100, 1)


def quote(name):
    return '"' + str(name).replace('"', '""') + '"'


def tables(conn):
    return [
        row["name"]
        for row in conn.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """)
    ]


def columns(conn, table):
    return [
        row["name"]
        for row in conn.execute(
            f"PRAGMA table_info({quote(table)})"
        )
    ]


def get_rows(conn, table):
    return conn.execute(
        f"SELECT * FROM {quote(table)}"
    ).fetchall()


def get_course_department(conn, course):
    department_id = course["department_id"]

    if department_id is not None and "DEPARTMENT" in tables(conn):
        dept_columns = columns(conn, "DEPARTMENT")

        if "department_id" in dept_columns:
            row = conn.execute("""
                SELECT *
                FROM DEPARTMENT
                WHERE department_id = ?
            """, (department_id,)).fetchone()

            if row:
                return dict(row)

    return None


def get_faculty_for_department(conn, department):
    if not department or "FACULTY" not in tables(conn):
        return None

    dept_columns = columns(conn, "DEPARTMENT")
    faculty_columns = columns(conn, "FACULTY")

    faculty_id = department.get("faculty_id")

    if faculty_id is None or "faculty_id" not in faculty_columns:
        return None

    row = conn.execute("""
        SELECT *
        FROM FACULTY
        WHERE faculty_id = ?
    """, (faculty_id,)).fetchone()

    return dict(row) if row else None


def get_mappings(conn, course_id):
    if "MAJOR_COURSE" not in tables(conn):
        return []

    mc_columns = columns(conn, "MAJOR_COURSE")

    if "course_id" not in mc_columns:
        return []

    rows = conn.execute("""
        SELECT *
        FROM MAJOR_COURSE
        WHERE course_id = ?
    """, (course_id,)).fetchall()

    results = []

    major_columns = (
        columns(conn, "MAJOR")
        if "MAJOR" in tables(conn)
        else []
    )

    for row in rows:
        item = dict(row)

        if "major_id" in mc_columns and "major_id" in major_columns:
            major = conn.execute("""
                SELECT *
                FROM MAJOR
                WHERE major_id = ?
            """, (row["major_id"],)).fetchone()

            item["major_details"] = dict(major) if major else None

        results.append(item)

    return results


def get_components(conn, course_id):
    if "COURSE_COMPONENT" not in tables(conn):
        return []

    component_columns = columns(conn, "COURSE_COMPONENT")

    if "course_id" not in component_columns:
        return []

    return [
        dict(row)
        for row in conn.execute("""
            SELECT *
            FROM COURSE_COMPONENT
            WHERE course_id = ?
            ORDER BY component_id
        """, (course_id,))
    ]


def get_prerequisites(conn, course_id):
    if "COURSE_PREREQUISITE" not in tables(conn):
        return [], []

    cp_columns = columns(conn, "COURSE_PREREQUISITE")

    if not {
        "course_id", "prerequisite_course_id"
    }.issubset(set(cp_columns)):
        return [], []

    requires = conn.execute("""
        SELECT
            c.course_code,
            c.title,
            c.course_id
        FROM COURSE_PREREQUISITE cp
        JOIN COURSE c
          ON c.course_id = cp.prerequisite_course_id
        WHERE cp.course_id = ?
        ORDER BY c.course_code
    """, (course_id,)).fetchall()

    required_by = conn.execute("""
        SELECT
            c.course_code,
            c.title,
            c.course_id
        FROM COURSE_PREREQUISITE cp
        JOIN COURSE c
          ON c.course_id = cp.course_id
        WHERE cp.prerequisite_course_id = ?
        ORDER BY c.course_code
    """, (course_id,)).fetchall()

    return [dict(r) for r in requires], [dict(r) for r in required_by]


def get_sections(conn, course_id):
    if "SECTION" not in tables(conn):
        return []

    if "course_id" not in columns(conn, "SECTION"):
        return []

    return [
        dict(row)
        for row in conn.execute("""
            SELECT *
            FROM SECTION
            WHERE course_id = ?
            ORDER BY section_id
        """, (course_id,))
    ]


def get_major_names(mapping_rows):
    names = []

    for item in mapping_rows:
        major = item.get("major_details")

        if not major:
            names.append(
                f"major_id={item.get('major_id', 'unknown')}"
            )
            continue

        name = (
            major.get("major_name")
            or major.get("name")
            or major.get("title")
            or str(major.get("major_id"))
        )

        names.append(str(name))

    return names


def course_summary(conn, course):
    department = get_course_department(conn, course)
    faculty = get_faculty_for_department(conn, department)

    mappings = get_mappings(conn, course["course_id"])
    components = get_components(conn, course["course_id"])
    sections = get_sections(conn, course["course_id"])
    requires, required_by = get_prerequisites(
        conn, course["course_id"]
    )

    return {
        "course": dict(course),
        "department_details": department,
        "faculty_details": faculty,
        "mappings": mappings,
        "components": components,
        "sections": sections,
        "requires": requires,
        "required_by": required_by,
    }


def score_candidate(legacy, candidate):
    title_score = similarity(
        legacy["title"], candidate["title"]
    )

    credit_match = (
        legacy["credits"] == candidate["credits"]
    )

    old_department = normalize(legacy["department"])
    new_department = normalize(candidate["department"])

    department_match = (
        bool(old_department)
        and bool(new_department)
        and (
            old_department == new_department
            or old_department in new_department
            or new_department in old_department
        )
    )

    # This is a ranking aid, not an academic equivalence decision.
    total = title_score

    if credit_match:
        total += 12

    if department_match:
        total += 8

    return {
        "score": round(total, 1),
        "title_score": title_score,
        "credit_match": credit_match,
        "department_match": department_match,
    }


def print_course_details(data, prefix=""):
    course = data["course"]

    print(
        f"{prefix}{course['course_code']} | "
        f"{course['title']} | "
        f"Credits: {course['credits']} | "
        f"Department: {course['department']} | "
        f"Department ID: {course['department_id']}"
    )

    department = data["department_details"]
    faculty = data["faculty_details"]

    if department:
        print(
            f"{prefix}  Department record: "
            f"{department}"
        )

    if faculty:
        print(
            f"{prefix}  Faculty record: "
            f"{faculty}"
        )

    print(
        f"{prefix}  Major mappings: "
        f"{len(data['mappings'])}"
    )

    major_names = get_major_names(data["mappings"])

    if major_names:
        print(f"{prefix}  Majors: {', '.join(major_names)}")

    print(
        f"{prefix}  Components: "
        f"{len(data['components'])}"
    )

    for component in data["components"]:
        print(f"{prefix}    {component}")

    print(
        f"{prefix}  Sections: "
        f"{len(data['sections'])}"
    )

    print(
        f"{prefix}  Prerequisites: "
        f"{len(data['requires'])}"
    )

    for item in data["requires"]:
        print(
            f"{prefix}    Requires: "
            f"{item['course_code']} - {item['title']}"
        )

    print(
        f"{prefix}  Required by: "
        f"{len(data['required_by'])}"
    )

    for item in data["required_by"]:
        print(
            f"{prefix}    Required by: "
            f"{item['course_code']} - {item['title']}"
        )


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(DB_PATH)

    conn = sqlite3.connect(
        f"file:{DB_PATH.as_posix()}?mode=ro",
        uri=True
    )
    conn.row_factory = sqlite3.Row

    try:
        heading("UNIPLAN - LEGACY VS UNIVERSITY CATALOG COMPARISON")

        print(f"Database: {DB_PATH}")
        print("Mode: READ ONLY")
        print("No database records will be modified.")

        course_columns = columns(conn, "COURSE")

        required = {
            "course_id", "course_code", "title",
            "credits", "department", "is_active"
        }

        missing = required - set(course_columns)

        if missing:
            raise RuntimeError(
                "Missing COURSE columns: "
                + ", ".join(sorted(missing))
            )

        all_courses = conn.execute("""
            SELECT *
            FROM COURSE
            ORDER BY course_code
        """).fetchall()

        legacy_courses = []
        for code in LEGACY_CODES:
            row = conn.execute("""
                SELECT *
                FROM COURSE
                WHERE UPPER(TRIM(course_code)) = UPPER(TRIM(?))
                LIMIT 1
            """, (code,)).fetchone()

            if row:
                legacy_courses.append(row)

        legacy_ids = {
            row["course_id"] for row in legacy_courses
        }

        generated_courses = [
            row for row in all_courses
            if row["course_id"] not in legacy_ids
            and row["is_active"] == 1
        ]

        print(f"\nTotal active courses: {sum(1 for c in all_courses if c['is_active'] == 1)}")
        print(f"Legacy courses found: {len(legacy_courses)}")
        print(f"Other active catalog courses: {len(generated_courses)}")

        heading("CATALOG OVERVIEW")

        component_counts = Counter()
        for row in conn.execute("""
            SELECT *
            FROM COURSE_COMPONENT
        """) if "COURSE_COMPONENT" in tables(conn) else []:
            component_columns = row.keys()
            type_column = next(
                (
                    col for col in (
                        "component_type", "component_name",
                        "type", "name"
                    )
                    if col in component_columns
                ),
                None
            )

            if type_column:
                component_counts[str(row[type_column])] += 1

        print("Component type counts:")
        for name, count in component_counts.most_common():
            print(f"  {name}: {count}")

        heading("LEGACY COURSE COMPARISONS")

        for legacy_row in legacy_courses:
            legacy = dict(legacy_row)
            legacy_data = course_summary(conn, legacy_row)

            heading(
                f"{legacy['course_code']} - {legacy['title']}"
            )

            print("\n[1] LEGACY COURSE PROFILE")
            print_course_details(legacy_data, "  ")

            ranked = []

            for candidate_row in generated_courses:
                candidate = dict(candidate_row)
                scores = score_candidate(legacy, candidate)
                data = course_summary(conn, candidate_row)

                ranked.append({
                    "candidate": candidate,
                    "scores": scores,
                    "data": data,
                })

            ranked.sort(
                key=lambda item: (
                    item["scores"]["score"],
                    item["scores"]["title_score"],
                    item["scores"]["credit_match"],
                    item["scores"]["department_match"],
                ),
                reverse=True
            )

            print(
                f"\n[2] TOP {min(TOP_CANDIDATES, len(ranked))} "
                "POTENTIAL CANDIDATES"
            )

            if not ranked:
                print("No active generated catalog courses found.")
                continue

            for index, item in enumerate(
                ranked[:TOP_CANDIDATES], start=1
            ):
                candidate = item["candidate"]
                scores = item["scores"]

                print(f"\n  Candidate #{index}")
                print(
                    f"  Ranking score: {scores['score']} "
                    f"(not an equivalence probability)"
                )
                print(
                    f"  Title similarity: "
                    f"{scores['title_score']}%"
                )
                print(
                    f"  Same credits: "
                    f"{'YES' if scores['credit_match'] else 'NO'}"
                )
                print(
                    f"  Similar department text: "
                    f"{'YES' if scores['department_match'] else 'NO'}"
                )

                print_course_details(item["data"], "    ")

            print("\n[3] EXACT TITLE MATCHES")

            exact = [
                item for item in ranked
                if item["scores"]["title_score"] == 100
            ]

            if not exact:
                print("No exact title matches.")
            else:
                for item in exact:
                    c = item["candidate"]
                    print(
                        f"  {c['course_code']} | "
                        f"{c['title']} | "
                        f"Credits: {c['credits']}"
                    )

            print("\n[4] SAME-CREDIT CANDIDATES")

            same_credit = [
                item for item in ranked
                if item["scores"]["credit_match"]
            ]

            print(
                f"Number of active generated courses "
                f"with {legacy['credits']} credits: "
                f"{len(same_credit)}"
            )

            for item in same_credit[:10]:
                c = item["candidate"]
                print(
                    f"  {c['course_code']} | {c['title']} | "
                    f"Title similarity: "
                    f"{item['scores']['title_score']}%"
                )

            print("\n[5] ANALYSIS LIMITATION")
            print(
                "Text similarity and matching credits/departments "
                "cannot prove academic equivalence."
            )
            print(
                "Course descriptions, learning outcomes, syllabi "
                "and instructor review are needed before merging."
            )

        heading("FINAL DATABASE INTEGRITY")

        print(
            "Integrity check:",
            conn.execute("PRAGMA integrity_check").fetchone()[0]
        )

        violations = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print("Foreign key violations:", len(violations))

        for violation in violations:
            print(dict(violation))

        heading("COMPARISON COMPLETED")
        print("READ ONLY: no records were modified.")
        print("Original uniplan.db was not accessed.")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
