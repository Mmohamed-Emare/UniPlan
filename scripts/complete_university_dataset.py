from pathlib import Path
from datetime import datetime, timezone
import math
import os
import sqlite3
import sys

from werkzeug.security import generate_password_hash


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATABASE_PATH = (
    PROJECT_ROOT / "app" / "database" / "uniplan_test.db"
)

BACKUP_PATH = (
    PROJECT_ROOT
    / "app"
    / "database"
    / "uniplan_test_before_dataset_completion.db"
)

SECTIONS_PER_COMPONENT = 2
SLOTS_PER_WEEK = 40
ROOMS_PER_TYPE_EXTRA = 2

# Set UNIPLAN_DEMO_PASSWORD in the environment before running this script.
# No demo password is stored in source code or printed to the terminal.
DEMO_PASSWORD = os.environ.get("UNIPLAN_DEMO_PASSWORD", "").strip()

DAYS = [
    "SUNDAY",
    "MONDAY",
    "TUESDAY",
    "WEDNESDAY",
    "THURSDAY",
]

START_TIMES = [
    ("08:00", "09:30"),
    ("09:45", "11:15"),
    ("11:30", "13:00"),
    ("13:15", "14:45"),
    ("15:00", "16:30"),
    ("16:45", "18:15"),
    ("18:30", "20:00"),
    ("20:15", "21:45"),
]

ROOM_TYPES = [
    "CLASSROOM",
    "LAB",
    "COMPUTER_LAB",
    "CLINICAL",
]


def get_id(connection, table, key_column, key_value, id_column):
    row = connection.execute(
        f"""
        SELECT "{id_column}"
        FROM "{table}"
        WHERE "{key_column}" = ?
        """,
        (key_value,),
    ).fetchone()

    if row is None:
        raise RuntimeError(
            f"Missing record: {table}.{key_column}={key_value}"
        )

    return row[0]


def create_backup(connection):
    if BACKUP_PATH.exists():
        print(f"Existing backup preserved: {BACKUP_PATH.name}")
        return

    backup_connection = sqlite3.connect(BACKUP_PATH)

    try:
        connection.backup(backup_connection)
    finally:
        backup_connection.close()

    print(f"Backup created: {BACKUP_PATH.name}")


def upsert_component(
    connection,
    course_id,
    code,
    component_type,
    name,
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
            code,
            component_type,
            name,
            display_order,
        ),
    )


def ensure_course_components(connection):
    courses = connection.execute(
        """
        SELECT
            c.course_id,
            c.course_code,
            c.title
        FROM COURSE c
        WHERE c.is_active = 1
          AND NOT EXISTS (
              SELECT 1
              FROM COURSE_COMPONENT cc
              WHERE cc.course_id = c.course_id
          )
        ORDER BY c.course_code
        """
    ).fetchall()

    created = 0

    for course_id, course_code, title in courses:
        upsert_component(
            connection,
            course_id,
            "LEC",
            "LECTURE",
            f"{title} - Lecture",
            1,
        )
        created += 1

    print(f"Missing lecture components added: {created}")


def rebuild_major_curricula(connection):
    """
    Reorganizes the existing 24-course curriculum.

    Every major gets:
    - One university course in each semester.
    - One faculty course in the first four semesters.
    - One department course in the first four semesters.
    - Two department courses in the last four semesters.

    Existing MAJOR_COURSE records are updated, not deleted.
    """

    university_courses = connection.execute(
        """
        SELECT course_id
        FROM COURSE
        WHERE course_code LIKE 'UNI-%'
        ORDER BY course_code
        """
    ).fetchall()

    university_ids = [row[0] for row in university_courses]

    if len(university_ids) != 8:
        raise RuntimeError(
            f"Expected 8 university courses, found {len(university_ids)}"
        )

    faculty_rows = connection.execute(
        """
        SELECT
            f.faculty_code,
            c.course_id
        FROM FACULTY f
        JOIN COURSE c
            ON c.course_code LIKE f.faculty_code || '-%'
        ORDER BY f.faculty_code, c.course_code
        """
    ).fetchall()

    faculty_courses = {}

    for faculty_code, course_id in faculty_rows:
        faculty_courses.setdefault(faculty_code, []).append(course_id)

    department_rows = connection.execute(
        """
        SELECT
            d.department_code,
            c.course_id
        FROM DEPARTMENT d
        JOIN COURSE c
            ON c.department_id = d.department_id
        ORDER BY d.department_code, c.course_code
        """
    ).fetchall()

    department_courses = {}

    for department_code, course_id in department_rows:
        department_courses.setdefault(
            department_code, []
        ).append(course_id)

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
        WHERE m.is_active = 1
        ORDER BY m.major_code
        """
    ).fetchall()

    updated = 0

    for major_id, major_code, department_code, faculty_code in majors:
        faculty_ids = faculty_courses.get(faculty_code, [])
        department_ids = department_courses.get(
            department_code, []
        )

        if len(faculty_ids) != 4:
            raise RuntimeError(
                f"{major_code}: expected 4 faculty courses, "
                f"found {len(faculty_ids)}"
            )

        if len(department_ids) != 12:
            raise RuntimeError(
                f"{major_code}: expected 12 department courses, "
                f"found {len(department_ids)}"
            )

        position = 0

        for term_index in range(8):
            academic_year = term_index // 2 + 1

            recommended_term = (
                "FALL" if term_index % 2 == 0 else "SPRING"
            )

            courses_for_term = [
                (
                    university_ids[term_index],
                    "UNIVERSITY_REQUIREMENT",
                )
            ]

            if term_index < 4:
                courses_for_term.append(
                    (
                        faculty_ids[term_index],
                        "COLLEGE_REQUIREMENT",
                    )
                )

                courses_for_term.append(
                    (
                        department_ids[term_index],
                        "MAJOR_REQUIREMENT",
                    )
                )
            else:
                department_index = 4 + (term_index - 4) * 2

                courses_for_term.append(
                    (
                        department_ids[department_index],
                        "MAJOR_REQUIREMENT",
                    )
                )

                courses_for_term.append(
                    (
                        department_ids[department_index + 1],
                        "MAJOR_REQUIREMENT",
                    )
                )

            for course_id, category in courses_for_term:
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
                    VALUES (?, ?, ?, ?, ?, 1, NULL)
                    ON CONFLICT(major_id, course_id)
                    DO UPDATE SET
                        academic_year = excluded.academic_year,
                        recommended_term = excluded.recommended_term,
                        course_category = excluded.course_category,
                        is_required = 1,
                        elective_group = NULL
                    """,
                    (
                        major_id,
                        course_id,
                        academic_year,
                        recommended_term,
                        category,
                    ),
                )

                position += 1

        if position != 24:
            raise RuntimeError(
                f"{major_code}: expected 24 curriculum courses, "
                f"got {position}"
            )

        updated += 1

    print(f"Major curricula reorganized: {updated}")


def create_buildings_and_rooms(connection, room_blocks):
    building_names = [
        ("BLD-ENG", "Engineering and Technology Building"),
        ("BLD-COMP", "Computing and AI Building"),
        ("BLD-MED", "Medical Sciences Building"),
        ("BLD-SCI", "Science Building"),
        ("BLD-BUS", "Business School Building"),
        ("BLD-HUM", "Humanities Building"),
        ("BLD-CENTRAL", "Central Academic Building"),
        ("BLD-RESEARCH", "Research and Innovation Building"),
    ]

    for code, name in building_names:
        connection.execute(
            """
            INSERT INTO BUILDING (
                building_code,
                building_name,
                campus_name,
                description,
                is_active
            )
            VALUES (?, ?, 'Main Campus', ?, 1)
            ON CONFLICT(building_code)
            DO UPDATE SET
                building_name = excluded.building_name,
                is_active = 1
            """,
            (
                code,
                name,
                f"Academic facilities for {name}.",
            ),
        )

    buildings = connection.execute(
        """
        SELECT building_id
        FROM BUILDING
        WHERE is_active = 1
        ORDER BY building_code
        """
    ).fetchall()

    building_ids = [row[0] for row in buildings]

    if not building_ids:
        raise RuntimeError("No active buildings available.")

    room_capacities = {
        "CLASSROOM": 40,
        "LAB": 24,
        "COMPUTER_LAB": 30,
        "CLINICAL": 20,
    }

    for room_type in ROOM_TYPES:
        for index in range(room_blocks + ROOMS_PER_TYPE_EXTRA):
            building_id = building_ids[index % len(building_ids)]
            room_number = f"{room_type[:3]}-{index + 1:03d}"

            connection.execute(
                """
                INSERT INTO ROOM (
                    building_id,
                    room_number,
                    room_name,
                    room_type,
                    capacity,
                    is_active
                )
                VALUES (?, ?, ?, ?, ?, 1)
                ON CONFLICT(building_id, room_number)
                DO UPDATE SET
                    room_name = excluded.room_name,
                    room_type = excluded.room_type,
                    capacity = excluded.capacity,
                    is_active = 1
                """,
                (
                    building_id,
                    room_number,
                    f"{room_type.replace('_', ' ').title()} {index + 1}",
                    room_type,
                    room_capacities[room_type],
                ),
            )

    room_pools = {}

    for room_type in ROOM_TYPES:
        room_pools[room_type] = connection.execute(
            """
            SELECT room_id, capacity
            FROM ROOM
            WHERE room_type = ?
              AND is_active = 1
            ORDER BY room_id
            LIMIT ?
            """,
            (
                room_type,
                room_blocks + ROOMS_PER_TYPE_EXTRA,
            ),
        ).fetchall()

        if len(room_pools[room_type]) < room_blocks:
            raise RuntimeError(
                f"Not enough rooms of type {room_type}"
            )

    print(f"Buildings available: {len(building_ids)}")
    print(
        "Rooms available: "
        + str(
            connection.execute(
                "SELECT COUNT(*) FROM ROOM WHERE is_active = 1"
            ).fetchone()[0]
        )
    )

    return room_pools


def ensure_staff_users(connection, staff_count):
    now = datetime.now(timezone.utc).isoformat()
    password_hash = generate_password_hash(DEMO_PASSWORD)

    instructor_ids = []
    ta_ids = []

    for index in range(1, staff_count + 1):
        email = f"instructor{index:03d}@uniplan.demo"
        full_name = f"Demo Instructor {index:03d}"

        connection.execute(
            """
            INSERT OR IGNORE INTO USER (
                email,
                password_hash,
                full_name,
                role,
                is_active,
                created_at
            )
            VALUES (?, ?, ?, 'INSTRUCTOR', 1, ?)
            """,
            (email, password_hash, full_name, now),
        )

        row = connection.execute(
            """
            SELECT user_id, role
            FROM USER
            WHERE email = ?
            """,
            (email,),
        ).fetchone()

        if row is None or row[1] != "INSTRUCTOR":
            raise RuntimeError(
                f"Could not create instructor account: {email}"
            )

        instructor_ids.append(row[0])

        email = f"ta{index:03d}@uniplan.demo"
        full_name = f"Demo Teaching Assistant {index:03d}"

        connection.execute(
            """
            INSERT OR IGNORE INTO USER (
                email,
                password_hash,
                full_name,
                role,
                is_active,
                created_at
            )
            VALUES (?, ?, ?, 'TA', 1, ?)
            """,
            (email, password_hash, full_name, now),
        )

        row = connection.execute(
            """
            SELECT user_id, role
            FROM USER
            WHERE email = ?
            """,
            (email,),
        ).fetchone()

        if row is None or row[1] != "TA":
            raise RuntimeError(
                f"Could not create TA account: {email}"
            )

        ta_ids.append(row[0])

    print(f"Demo instructors available: {len(instructor_ids)}")
    print(f"Demo TAs available: {len(ta_ids)}")

    return instructor_ids, ta_ids


def get_room_type(course_code, course_title, component_type):
    if component_type == "LECTURE":
        return "CLASSROOM"

    text = f"{course_code} {course_title}".upper()

    if any(code in text for code in ("CS-", "DS-", "AI-", "CYB-")):
        return "COMPUTER_LAB"

    if any(word in text for word in (
        "CLINICAL",
        "SURGERY",
        "DENTAL",
        "PATIENT",
    )):
        return "CLINICAL"

    return "LAB"


def create_missing_sections(
    connection,
    semester_id,
    instructor_ids,
    ta_ids,
    room_pools,
):
    components = connection.execute(
        """
        SELECT
            cc.component_id,
            cc.course_id,
            cc.component_code,
            cc.component_type,
            c.course_code,
            c.title
        FROM COURSE_COMPONENT cc
        JOIN COURSE c
            ON c.course_id = cc.course_id
        WHERE c.is_active = 1
        ORDER BY c.course_code, cc.display_order, cc.component_code
        """
    ).fetchall()

    pending = []

    for component in components:
        (
            component_id,
            course_id,
            component_code,
            component_type,
            course_code,
            title,
        ) = component

        for section_number in range(1, SECTIONS_PER_COMPONENT + 1):
            section_code = f"{component_code}-{section_number:02d}"

            exists = connection.execute(
                """
                SELECT section_id
                FROM SECTION
                WHERE course_id = ?
                  AND semester_id = ?
                  AND section_code = ?
                """,
                (
                    course_id,
                    semester_id,
                    section_code,
                ),
            ).fetchone()

            if exists:
                continue

            room_type = get_room_type(
                course_code,
                title,
                component_type,
            )

            pending.append(
                (
                    component_id,
                    course_id,
                    component_code,
                    component_type,
                    course_code,
                    title,
                    section_code,
                    room_type,
                )
            )

    if not pending:
        print("New sections required: 0")
        return 0

    blocks = math.ceil(len(pending) / SLOTS_PER_WEEK)

    if blocks > len(instructor_ids):
        raise RuntimeError(
            "Insufficient instructor accounts for generated sections."
        )

    if blocks > len(ta_ids):
        raise RuntimeError(
            "Insufficient TA accounts for generated sections."
        )

    created = 0

    for index, item in enumerate(pending):
        (
            component_id,
            course_id,
            component_code,
            component_type,
            course_code,
            title,
            section_code,
            room_type,
        ) = item

        block_index = index // SLOTS_PER_WEEK
        slot_index = index % SLOTS_PER_WEEK

        day_index = slot_index // len(START_TIMES)
        time_index = slot_index % len(START_TIMES)

        day = DAYS[day_index]
        start_time, end_time = START_TIMES[time_index]

        room_pool = room_pools[room_type]
        room_id, room_capacity = room_pool[block_index]

        capacity = min(30, room_capacity)

        cursor = connection.execute(
            """
            INSERT INTO SECTION (
                course_id,
                semester_id,
                section_code,
                capacity,
                enrolled_count,
                is_active,
                component_id
            )
            VALUES (?, ?, ?, ?, 0, 1, ?)
            """,
            (
                course_id,
                semester_id,
                section_code,
                capacity,
                component_id,
            ),
        )

        section_id = cursor.lastrowid

        connection.execute(
            """
            INSERT INTO SECTION_MEETING (
                section_id,
                day_of_week,
                start_time,
                end_time,
                location,
                room_id
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                section_id,
                day,
                start_time,
                end_time,
                f"{room_type.replace('_', ' ').title()}",
                room_id,
            ),
        )

        instructor_id = instructor_ids[block_index]
        ta_id = ta_ids[block_index]

        connection.execute(
            """
            INSERT OR IGNORE INTO SECTION_STAFF_ASSIGNMENT (
                section_id,
                user_id,
                staff_role,
                is_primary
            )
            VALUES (?, ?, 'INSTRUCTOR', 1)
            """,
            (section_id, instructor_id),
        )

        if component_type in ("LAB", "TUTORIAL"):
            connection.execute(
                """
                INSERT OR IGNORE INTO SECTION_STAFF_ASSIGNMENT (
                    section_id,
                    user_id,
                    staff_role,
                    is_primary
                )
                VALUES (?, ?, 'TA', 1)
                """,
                (section_id, ta_id),
            )

        created += 1

    print(f"New sections created: {created}")
    print(f"New section meetings created: {created}")

    return created


def validate_database(connection):
    integrity = connection.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]

    if integrity != "ok":
        raise RuntimeError(
            f"Database integrity check failed: {integrity}"
        )

    foreign_key_errors = connection.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    if foreign_key_errors:
        raise RuntimeError(
            f"Foreign key violations detected: {foreign_key_errors[:10]}"
        )

    invalid_curricula = connection.execute(
        """
        SELECT
            m.major_code,
            COUNT(mc.course_id)
        FROM MAJOR m
        LEFT JOIN MAJOR_COURSE mc
            ON mc.major_id = m.major_id
        WHERE m.is_active = 1
        GROUP BY m.major_id
        HAVING COUNT(mc.course_id) != 24
        """
    ).fetchall()

    if invalid_curricula:
        raise RuntimeError(
            f"Invalid curriculum sizes: {invalid_curricula[:10]}"
        )

    missing_sections = connection.execute(
        """
        SELECT COUNT(*)
        FROM COURSE_COMPONENT cc
        JOIN COURSE c
            ON c.course_id = cc.course_id
        WHERE c.is_active = 1
          AND NOT EXISTS (
              SELECT 1
              FROM SECTION s
              WHERE s.component_id = cc.component_id
                AND s.semester_id = (
                    SELECT semester_id
                    FROM SEMESTER
                    WHERE is_current = 1
                    LIMIT 1
                )
                AND s.is_active = 1
          )
        """
    ).fetchone()[0]

    if missing_sections:
        raise RuntimeError(
            f"{missing_sections} components have no active sections."
        )

    print("Database integrity: OK")
    print("Foreign keys: OK")
    print("Major curriculum sizes: OK")
    print("Active component sections: OK")


def print_summary(connection):
    queries = {
        "Faculties": "SELECT COUNT(*) FROM FACULTY WHERE is_active = 1",
        "Departments": "SELECT COUNT(*) FROM DEPARTMENT WHERE is_active = 1",
        "Majors": "SELECT COUNT(*) FROM MAJOR WHERE is_active = 1",
        "Active courses": "SELECT COUNT(*) FROM COURSE WHERE is_active = 1",
        "Course components": "SELECT COUNT(*) FROM COURSE_COMPONENT",
        "Major curriculum mappings": "SELECT COUNT(*) FROM MAJOR_COURSE",
        "Prerequisites": "SELECT COUNT(*) FROM COURSE_PREREQUISITE",
        "Buildings": "SELECT COUNT(*) FROM BUILDING WHERE is_active = 1",
        "Rooms": "SELECT COUNT(*) FROM ROOM WHERE is_active = 1",
        "Active sections": "SELECT COUNT(*) FROM SECTION WHERE is_active = 1",
        "Section meetings": "SELECT COUNT(*) FROM SECTION_MEETING",
        "Section staff assignments": (
            "SELECT COUNT(*) FROM SECTION_STAFF_ASSIGNMENT"
        ),
        "Instructors": (
            "SELECT COUNT(*) FROM USER "
            "WHERE role = 'INSTRUCTOR' AND is_active = 1"
        ),
        "Teaching assistants": (
            "SELECT COUNT(*) FROM USER "
            "WHERE role = 'TA' AND is_active = 1"
        ),
    }

    print("\n========== DATASET SUMMARY ==========")

    for label, query in queries.items():
        count = connection.execute(query).fetchone()[0]
        print(f"{label}: {count}")

    print("=====================================")


def main():
    if not DEMO_PASSWORD:
        raise RuntimeError(
            "Set the UNIPLAN_DEMO_PASSWORD environment variable "
            "before running this script."
        )

    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Test database not found: {DATABASE_PATH}"
        )

    connection = sqlite3.connect(DATABASE_PATH)
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        current_semester = connection.execute(
            """
            SELECT semester_id, code
            FROM SEMESTER
            WHERE is_current = 1
            ORDER BY semester_id
            LIMIT 1
            """
        ).fetchone()

        if current_semester is None:
            raise RuntimeError(
                "No current semester exists in the test database."
            )

        semester_id, semester_code = current_semester

        create_backup(connection)

        connection.execute("BEGIN IMMEDIATE")

        ensure_course_components(connection)

        rebuild_major_curricula(connection)

        # Count the sections that will actually be created.
        components = connection.execute(
            """
            SELECT
                cc.component_id,
                cc.course_id,
                cc.component_code
            FROM COURSE_COMPONENT cc
            JOIN COURSE c
                ON c.course_id = cc.course_id
            WHERE c.is_active = 1
            """
        ).fetchall()

        pending_count = 0

        for component_id, course_id, component_code in components:
            for number in range(1, SECTIONS_PER_COMPONENT + 1):
                section_code = f"{component_code}-{number:02d}"

                exists = connection.execute(
                    """
                    SELECT 1
                    FROM SECTION
                    WHERE course_id = ?
                      AND semester_id = ?
                      AND section_code = ?
                    """,
                    (course_id, semester_id, section_code),
                ).fetchone()

                if not exists:
                    pending_count += 1

        staff_count = max(
            1,
            math.ceil(pending_count / SLOTS_PER_WEEK),
        )

        room_pools = create_buildings_and_rooms(
            connection,
            staff_count,
        )

        instructor_ids, ta_ids = ensure_staff_users(
            connection,
            staff_count,
        )

        print(f"\nCurrent semester: {semester_code}")
        print(f"Sections to generate: {pending_count}")

        create_missing_sections(
            connection,
            semester_id,
            instructor_ids,
            ta_ids,
            room_pools,
        )

        validate_database(connection)

        connection.commit()

        print("\nUniversity dataset completion succeeded.")
        print_summary(connection)

        print("Instructor accounts: instructor001@uniplan.demo, etc.")
        print("TA accounts: ta001@uniplan.demo, etc.")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\nDataset completion failed: {error}")
        sys.exit(1)
