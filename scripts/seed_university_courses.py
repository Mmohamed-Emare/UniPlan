
from pathlib import Path
import sqlite3
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATABASE_PATH = (
    PROJECT_ROOT
    / "app"
    / "database"
    / "uniplan_test.db"
)


# Shared university-level courses.
UNIVERSITY_COURSES = [
    ("UNI-101", "Academic English", 3),
    ("UNI-102", "Communication Skills", 2),
    ("UNI-103", "Critical Thinking", 2),
    ("UNI-104", "Introduction to Research", 3),
    ("UNI-201", "Ethics and Professional Responsibility", 2),
    ("UNI-202", "Entrepreneurship and Innovation", 2),
    ("UNI-301", "Sustainability and Society", 2),
    ("UNI-401", "Graduation Seminar", 2),
]


# Faculty-level shared courses.
FACULTY_COURSES = {
    "FENG": [
        "Engineering Mathematics",
        "Engineering Drawing",
        "Engineering Mechanics",
        "Materials Science",
    ],
    "FCAI": [
        "Introduction to Programming",
        "Discrete Mathematics",
        "Data Structures",
        "Computer Organization",
    ],
    "FMED": [
        "Medical Biology",
        "Human Anatomy",
        "Medical Biochemistry",
        "Medical Ethics",
    ],
    "FSCI": [
        "Scientific Mathematics",
        "General Physics",
        "General Chemistry",
        "Scientific Computing",
    ],
    "FBUS": [
        "Principles of Management",
        "Business Mathematics",
        "Microeconomics",
        "Business Communication",
    ],
    "FHUM": [
        "Academic Writing",
        "Introduction to Social Sciences",
        "Research Methods in Humanities",
        "Communication and Culture",
    ],
}


# Department-specific core course titles.
# Each department gets a progression from introductory
# to advanced and capstone-level study.
DEPARTMENT_COURSE_STAGES = [
    "Introduction to {name}",
    "Fundamentals of {name}",
    "Methods and Techniques in {name}",
    "Applied Principles of {name}",
    "Intermediate Studies in {name}",
    "Analysis in {name}",
    "Advanced Methods in {name}",
    "Applications of {name}",
    "Specialized Topics in {name}",
    "Advanced Applications of {name}",
    "Professional Practice in {name}",
    "Capstone Project in {name}",
]


COURSE_NUMBERS = [
    101, 102, 103,
    201, 202, 203,
    301, 302, 303,
    401, 402, 403,
]


# The course at each higher level depends on the
# corresponding course from the previous level.
PREREQUISITE_PAIRS = [
    (3, 0),
    (4, 1),
    (5, 2),
    (6, 3),
    (7, 4),
    (8, 5),
    (9, 6),
    (10, 7),
    (11, 8),
]


# Departments with practical/laboratory coursework.
LAB_DEPARTMENT_CODES = {
    "ENG-CIV",
    "ENG-MEC",
    "ENG-ELE",
    "ENG-PHE",
    "CS",
    "DS",
    "AI",
    "CYB",
    "MED-BAS",
    "MED-CLI",
    "MED-SUR",
    "MED-DEN",
    "SCI-PHY",
    "SCI-CHE",
    "SCI-BIO",
}


def get_id(connection, table, key_column, key_value, id_column):
    row = connection.execute(
        f"""
        SELECT {id_column}
        FROM {table}
        WHERE {key_column} = ?
        """,
        (key_value,),
    ).fetchone()

    if row is None:
        raise RuntimeError(
            f"Could not find {table}.{key_column}={key_value}"
        )

    return row[0]


def upsert_course(
    connection,
    course_code,
    title,
    credits,
    department_id=None,
    department_name="University Requirements",
):
    connection.execute(
        """
        INSERT INTO COURSE (
            course_code,
            title,
            credits,
            department,
            is_active,
            department_id
        )
        VALUES (?, ?, ?, ?, 1, ?)
        ON CONFLICT(course_code)
        DO UPDATE SET
            title = excluded.title,
            credits = excluded.credits,
            department = excluded.department,
            is_active = 1,
            department_id = excluded.department_id
        """,
        (
            course_code,
            title,
            credits,
            department_name,
            department_id,
        ),
    )

    return get_id(
        connection,
        "COURSE",
        "course_code",
        course_code,
        "course_id",
    )


def upsert_component(
    connection,
    course_id,
    component_code,
    component_type,
    component_name,
    display_order,
):
    connection.execute(
        """
        INSERT INTO COURSE_COMPONENT (
            course_id,
            component_code,
            component_type,
            component_name,
            is_required,
            display_order
        )
        VALUES (?, ?, ?, ?, 1, ?)
        ON CONFLICT(course_id, component_code)
        DO UPDATE SET
            component_type = excluded.component_type,
            component_name = excluded.component_name,
            is_required = 1,
            display_order = excluded.display_order
        """,
        (
            course_id,
            component_code,
            component_type,
            component_name,
            display_order,
        ),
    )


def add_course_components(
    connection,
    course_id,
    title,
    has_lab,
):
    upsert_component(
        connection,
        course_id,
        "LEC",
        "LECTURE",
        f"{title} - Lecture",
        1,
    )

    if has_lab:
        upsert_component(
            connection,
            course_id,
            "LAB",
            "LAB",
            f"{title} - Laboratory",
            2,
        )


def add_prerequisite(
    connection,
    course_id,
    prerequisite_course_id,
):
    if course_id == prerequisite_course_id:
        return

    connection.execute(
        """
        INSERT OR IGNORE INTO COURSE_PREREQUISITE (
            course_id,
            prerequisite_course_id
        )
        VALUES (?, ?)
        """,
        (
            course_id,
            prerequisite_course_id,
        ),
    )


def add_major_course(
    connection,
    major_id,
    course_id,
    academic_year,
    recommended_term,
    course_category,
    is_required=1,
):
    connection.execute(
        """
        INSERT INTO MAJOR_COURSE (
            major_id,
            course_id,
            academic_year,
            recommended_term,
            course_category,
            is_required,
            elective_group
        )
        VALUES (?, ?, ?, ?, ?, ?, NULL)
        ON CONFLICT(major_id, course_id)
        DO UPDATE SET
            academic_year = excluded.academic_year,
            recommended_term = excluded.recommended_term,
            course_category = excluded.course_category,
            is_required = excluded.is_required,
            elective_group = excluded.elective_group
        """,
        (
            major_id,
            course_id,
            academic_year,
            recommended_term,
            course_category,
            is_required,
        ),
    )


def main():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Test database not found:\n{DATABASE_PATH}"
        )

    connection = sqlite3.connect(DATABASE_PATH)
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        connection.execute("BEGIN IMMEDIATE")

        # -------------------------------------------------
        # 1. University-wide courses
        # -------------------------------------------------

        university_course_ids = []

        for code, title, credits in UNIVERSITY_COURSES:
            course_id = upsert_course(
                connection,
                code,
                title,
                credits,
            )

            add_course_components(
                connection,
                course_id,
                title,
                False,
            )

            university_course_ids.append(course_id)

        # -------------------------------------------------
        # 2. Faculty-level courses
        # -------------------------------------------------

        faculty_course_ids = {}

        for faculty_code, titles in FACULTY_COURSES.items():
            faculty_course_ids[faculty_code] = []

            faculty_id = get_id(
                connection,
                "FACULTY",
                "faculty_code",
                faculty_code,
                "faculty_id",
            )

            for index, title in enumerate(titles, start=1):
                course_code = f"{faculty_code}-{100 + index}"

                course_id = upsert_course(
                    connection,
                    course_code,
                    title,
                    3,
                    None,
                    "Faculty Requirements",
                )

                add_course_components(
                    connection,
                    course_id,
                    title,
                    faculty_code in {"FENG", "FCAI", "FSCI"},
                )

                faculty_course_ids[faculty_code].append(
                    course_id
                )

        # -------------------------------------------------
        # 3. Department-level courses
        # -------------------------------------------------

        department_course_ids = {}

        departments = connection.execute(
            """
            SELECT
                d.department_id,
                d.department_code,
                d.department_name,
                f.faculty_code
            FROM DEPARTMENT d
            JOIN FACULTY f
                ON f.faculty_id = d.faculty_id
            ORDER BY d.department_code
            """
        ).fetchall()

        for department in departments:
            department_code = department[1]
            department_name = department[2]
            faculty_code = department[3]
            department_id = department[0]

            department_course_ids[department_code] = []

            for index, stage in enumerate(
                DEPARTMENT_COURSE_STAGES
            ):
                course_number = COURSE_NUMBERS[index]

                course_code = (
                    f"{department_code}-{course_number}"
                )

                title = stage.format(
                    name=department_name
                )

                credits = 2 if index in {10, 11} else 3

                course_id = upsert_course(
                    connection,
                    course_code,
                    title,
                    credits,
                    department_id,
                    department_name,
                )

                has_lab = (
                    department_code in LAB_DEPARTMENT_CODES
                    and index not in {0, 10, 11}
                )

                add_course_components(
                    connection,
                    course_id,
                    title,
                    has_lab,
                )

                department_course_ids[
                    department_code
                ].append(course_id)

            # Add progression prerequisites.
            course_ids = department_course_ids[
                department_code
            ]

            for course_index, prerequisite_index in (
                PREREQUISITE_PAIRS
            ):
                add_prerequisite(
                    connection,
                    course_ids[course_index],
                    course_ids[prerequisite_index],
                )

        # -------------------------------------------------
        # 4. Map courses into each major's curriculum
        # -------------------------------------------------

        majors = connection.execute(
            """
            SELECT
                m.major_id,
                m.major_code,
                d.department_code,
                f.faculty_code
            FROM MAJOR m
            JOIN DEPARTMENT d
                ON d.department_id = m.department_id
            JOIN FACULTY f
                ON f.faculty_id = d.faculty_id
            ORDER BY m.major_code
            """
        ).fetchall()

        for major in majors:
            major_id = major[0]
            department_code = major[2]
            faculty_code = major[3]

            curriculum_courses = (
                university_course_ids
                + faculty_course_ids[faculty_code]
                + department_course_ids[department_code]
            )

            if len(curriculum_courses) != 24:
                raise RuntimeError(
                    f"Expected 24 courses for major "
                    f"{major[1]}, got "
                    f"{len(curriculum_courses)}"
                )

            for position, course_id in enumerate(
                curriculum_courses
            ):
                academic_year = position // 6 + 1
                position_in_year = position % 6

                recommended_term = (
                    "FALL"
                    if position_in_year < 3
                    else "SPRING"
                )

                if position < 8:
                    category = "UNIVERSITY_REQUIREMENT"
                elif position < 12:
                    category = "COLLEGE_REQUIREMENT"
                else:
                    category = "MAJOR_REQUIREMENT"

                add_major_course(
                    connection,
                    major_id,
                    course_id,
                    academic_year,
                    recommended_term,
                    category,
                    1,
                )

        # -------------------------------------------------
        # 5. Validation
        # -------------------------------------------------

        course_count = connection.execute(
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
            """
        ).fetchone()[0]

        component_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM COURSE_COMPONENT
            """
        ).fetchone()[0]

        curriculum_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM MAJOR_COURSE
            """
        ).fetchone()[0]

        prerequisite_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM COURSE_PREREQUISITE
            """
        ).fetchone()[0]

        orphan_courses = connection.execute(
            """
            SELECT COUNT(*)
            FROM MAJOR_COURSE mc
            LEFT JOIN COURSE c
                ON c.course_id = mc.course_id
            LEFT JOIN MAJOR m
                ON m.major_id = mc.major_id
            WHERE c.course_id IS NULL
               OR m.major_id IS NULL
            """
        ).fetchone()[0]

        if orphan_courses:
            raise RuntimeError(
                "Curriculum contains invalid course or major links."
            )

        connection.commit()

        print("\nUniversity course catalog seeded successfully.")
        print(f"Database: {DATABASE_PATH}")
        print(f"Courses in generated catalog: {course_count}")
        print(f"Course components: {component_count}")
        print(f"Major curriculum mappings: {curriculum_count}")
        print(f"Prerequisite relationships: {prerequisite_count}")
        print("Curriculum foreign keys: OK")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\nCourse seeding failed: {error}")
        sys.exit(1)
