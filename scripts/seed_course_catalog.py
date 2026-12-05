
import sqlite3
from pathlib import Path


# =========================================
# DATABASE PATH
# =========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATABASE_PATH = (
    PROJECT_ROOT
    / "app"
    / "database"
    / "uniplan.db"
)


# =========================================
# DEMO COURSES
# =========================================

COURSES = [
    ("CSAI 101", "Introduction to Programming", 3, "Computer Science"),
    ("CSAI 102", "Programming II", 3, "Computer Science"),
    ("CSAI 203", "Introduction to Software Engineering", 3, "Computer Science"),
    ("CSAI 204", "Data Structures", 3, "Computer Science"),
    ("CSAI 205", "Fundamentals of Circuits", 3, "Electrical Engineering"),
    ("DSAI 201", "Data Integration and Visualization", 3, "Data Science"),
    ("DSAI 202", "Introduction to Data Science", 3, "Data Science"),
    ("MATH 103", "Calculus I", 4, "Mathematics"),
    ("MATH 104", "Linear Algebra", 3, "Mathematics"),
    ("CSAI 210", "Web Development", 3, "Computer Science"),
    ("CSAI 299", "Special Topics in Computing", 2, "Computer Science"),
]


# =========================================
# COURSE PREREQUISITES
# =========================================

PREREQUISITES = [
    ("CSAI 102", "CSAI 101"),
    ("CSAI 203", "CSAI 102"),
    ("CSAI 204", "CSAI 102"),
    ("DSAI 201", "CSAI 101"),
    ("DSAI 202", "CSAI 101"),
    ("DSAI 202", "MATH 103"),
    ("MATH 104", "MATH 103"),
    ("CSAI 210", "CSAI 101"),
]


# =========================================
# DEMO SECTIONS
# =========================================
# Format:
# course_code, section_code, capacity, enrolled_count

SECTIONS = [
    ("CSAI 101", "01", 30, 12),
    ("CSAI 101", "02", 25, 25),

    ("CSAI 102", "01", 30, 18),
    ("CSAI 102", "02", 25, 7),

    ("CSAI 203", "01", 24, 24),
    ("CSAI 203", "02", 24, 15),

    ("CSAI 204", "01", 30, 10),

    ("CSAI 205", "01", 28, 20),
    ("CSAI 205", "02", 28, 28),

    ("DSAI 201", "01", 25, 9),
    ("DSAI 202", "01", 25, 16),

    ("MATH 103", "01", 35, 30),
    ("MATH 103", "02", 35, 21),

    ("MATH 104", "01", 30, 14),

    ("CSAI 210", "01", 20, 5),
]


# =========================================
# SECTION MEETINGS
# =========================================
# Format:
# section_code, day, start_time, end_time, location
#
# Section codes are unique within each course.
# We use the course code together with section code
# when locating the section.

MEETINGS = [
    ("CSAI 101", "01", "SUNDAY", "09:00", "10:30", "Room A101"),
    ("CSAI 101", "01", "TUESDAY", "09:00", "10:30", "Room A101"),

    ("CSAI 101", "02", "MONDAY", "11:00", "12:30", "Room A102"),
    ("CSAI 101", "02", "WEDNESDAY", "11:00", "12:30", "Room A102"),

    ("CSAI 102", "01", "SUNDAY", "11:00", "12:30", "Lab B201"),
    ("CSAI 102", "01", "TUESDAY", "11:00", "12:30", "Lab B201"),

    ("CSAI 102", "02", "MONDAY", "09:00", "10:30", "Lab B202"),
    ("CSAI 102", "02", "WEDNESDAY", "09:00", "10:30", "Lab B202"),

    ("CSAI 203", "01", "SUNDAY", "13:00", "14:30", "Room C101"),
    ("CSAI 203", "01", "TUESDAY", "13:00", "14:30", "Room C101"),

    ("CSAI 203", "02", "MONDAY", "13:00", "14:30", "Room C102"),
    ("CSAI 203", "02", "WEDNESDAY", "13:00", "14:30", "Room C102"),

    ("CSAI 204", "01", "SUNDAY", "15:00", "16:30", "Lab B203"),
    ("CSAI 204", "01", "TUESDAY", "15:00", "16:30", "Lab B203"),

    ("CSAI 205", "01", "MONDAY", "15:00", "16:30", "Lab E101"),
    ("CSAI 205", "01", "WEDNESDAY", "15:00", "16:30", "Lab E101"),

    ("CSAI 205", "02", "TUESDAY", "09:00", "10:30", "Lab E102"),
    ("CSAI 205", "02", "THURSDAY", "09:00", "10:30", "Lab E102"),

    ("DSAI 201", "01", "SUNDAY", "10:00", "11:30", "Lab D101"),
    ("DSAI 201", "01", "TUESDAY", "10:00", "11:30", "Lab D101"),

    ("DSAI 202", "01", "MONDAY", "10:00", "11:30", "Room D201"),
    ("DSAI 202", "01", "WEDNESDAY", "10:00", "11:30", "Room D201"),

    ("MATH 103", "01", "SUNDAY", "08:00", "09:30", "Room M101"),
    ("MATH 103", "01", "TUESDAY", "08:00", "09:30", "Room M101"),

    ("MATH 103", "02", "MONDAY", "08:00", "09:30", "Room M102"),
    ("MATH 103", "02", "WEDNESDAY", "08:00", "09:30", "Room M102"),

    ("MATH 104", "01", "SUNDAY", "12:00", "13:30", "Room M201"),
    ("MATH 104", "01", "TUESDAY", "12:00", "13:30", "Room M201"),

    ("CSAI 210", "01", "MONDAY", "14:00", "15:30", "Lab C201"),
    ("CSAI 210", "01", "WEDNESDAY", "14:00", "15:30", "Lab C201"),
]


# =========================================
# DATABASE HELPERS
# =========================================

def get_course_id(db, course_code):
    row = db.execute(
        """
        SELECT course_id
        FROM COURSE
        WHERE course_code = ?
        """,
        (course_code,)
    ).fetchone()

    if row is None:
        raise ValueError(
            f"Course not found after insertion: {course_code}"
        )

    return row["course_id"]


def get_section_id(db, course_id, semester_id, section_code):
    row = db.execute(
        """
        SELECT section_id
        FROM SECTION
        WHERE course_id = ?
          AND semester_id = ?
          AND section_code = ?
        """,
        (course_id, semester_id, section_code)
    ).fetchone()

    if row is None:
        raise ValueError(
            f"Section not found: {section_code}"
        )

    return row["section_id"]


# =========================================
# SEMESTER
# =========================================

def get_or_create_semester(db):
    current_semester = db.execute(
        """
        SELECT semester_id
        FROM SEMESTER
        WHERE is_current = 1
        LIMIT 1
        """
    ).fetchone()

    if current_semester is not None:
        return current_semester["semester_id"]

    demo_code = "DEMO-2026-FALL"

    existing_demo = db.execute(
        """
        SELECT semester_id
        FROM SEMESTER
        WHERE code = ?
        """,
        (demo_code,)
    ).fetchone()

    if existing_demo is not None:
        semester_id = existing_demo["semester_id"]

        db.execute(
            """
            UPDATE SEMESTER
            SET is_current = 1
            WHERE semester_id = ?
            """,
            (semester_id,)
        )

        return semester_id

    db.execute(
        """
        INSERT INTO SEMESTER (
            code,
            name,
            start_date,
            end_date,
            is_current
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            demo_code,
            "Fall 2026 (Demo)",
            "2026-09-01",
            "2027-01-31",
            1
        )
    )

    row = db.execute(
        """
        SELECT semester_id
        FROM SEMESTER
        WHERE code = ?
        """,
        (demo_code,)
    ).fetchone()

    return row["semester_id"]


# =========================================
# SEED COURSES
# =========================================

def seed_courses(db):
    for course in COURSES:
        db.execute(
            """
            INSERT OR IGNORE INTO COURSE (
                course_code,
                title,
                credits,
                department,
                is_active
            )
            VALUES (?, ?, ?, ?, 1)
            """,
            course
        )


# =========================================
# SEED PREREQUISITES
# =========================================

def seed_prerequisites(db):
    for course_code, prerequisite_code in PREREQUISITES:
        course_id = get_course_id(db, course_code)
        prerequisite_id = get_course_id(db, prerequisite_code)

        db.execute(
            """
            INSERT OR IGNORE INTO COURSE_PREREQUISITE (
                course_id,
                prerequisite_course_id
            )
            VALUES (?, ?)
            """,
            (course_id, prerequisite_id)
        )


# =========================================
# SEED SECTIONS
# =========================================

def seed_sections(db, semester_id):
    for course_code, section_code, capacity, enrolled_count in SECTIONS:
        course_id = get_course_id(db, course_code)

        db.execute(
            """
            INSERT OR IGNORE INTO SECTION (
                course_id,
                semester_id,
                section_code,
                capacity,
                enrolled_count,
                is_active
            )
            VALUES (?, ?, ?, ?, ?, 1)
            """,
            (
                course_id,
                semester_id,
                section_code,
                capacity,
                enrolled_count
            )
        )


# =========================================
# SEED SECTION MEETINGS
# =========================================

def seed_meetings(db, semester_id):
    for meeting in MEETINGS:
        (
            course_code,
            section_code,
            day,
            start_time,
            end_time,
            location
        ) = meeting

        course_id = get_course_id(db, course_code)

        section_id = get_section_id(
            db,
            course_id,
            semester_id,
            section_code
        )

        existing_meeting = db.execute(
            """
            SELECT meeting_id
            FROM SECTION_MEETING
            WHERE section_id = ?
              AND day_of_week = ?
              AND start_time = ?
              AND end_time = ?
              AND location = ?
            LIMIT 1
            """,
            (
                section_id,
                day,
                start_time,
                end_time,
                location
            )
        ).fetchone()

        if existing_meeting is None:
            db.execute(
                """
                INSERT INTO SECTION_MEETING (
                    section_id,
                    day_of_week,
                    start_time,
                    end_time,
                    location
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    section_id,
                    day,
                    start_time,
                    end_time,
                    location
                )
            )


# =========================================
# MAIN
# =========================================

def main():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Database file does not exist: {DATABASE_PATH}"
        )

    db = sqlite3.connect(DATABASE_PATH)
    db.row_factory = sqlite3.Row

    db.execute("PRAGMA foreign_keys = ON")

    try:
        required_tables = {
            "COURSE",
            "SEMESTER",
            "SECTION",
            "SECTION_MEETING",
            "COURSE_PREREQUISITE",
        }

        existing_tables = {
            row["name"]
            for row in db.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()
        }

        missing_tables = required_tables - existing_tables

        if missing_tables:
            raise RuntimeError(
                "Required database tables are missing: "
                + ", ".join(sorted(missing_tables))
            )

        with db:
            semester_id = get_or_create_semester(db)

            seed_courses(db)
            seed_prerequisites(db)
            seed_sections(db, semester_id)
            seed_meetings(db, semester_id)

        print("Course Catalog demo data added successfully.")
        print(f"Database: {DATABASE_PATH}")

        course_count = db.execute(
            """
            SELECT COUNT(*)
            FROM COURSE
            WHERE is_active = 1
            """
        ).fetchone()[0]

        section_count = db.execute(
            """
            SELECT COUNT(*)
            FROM SECTION
            WHERE semester_id = ?
              AND is_active = 1
            """,
            (semester_id,)
        ).fetchone()[0]

        meeting_count = db.execute(
            """
            SELECT COUNT(*)
            FROM SECTION_MEETING sm
            JOIN SECTION s
                ON s.section_id = sm.section_id
            WHERE s.semester_id = ?
            """,
            (semester_id,)
        ).fetchone()[0]

        prerequisite_count = db.execute(
            """
            SELECT COUNT(*)
            FROM COURSE_PREREQUISITE
            """
        ).fetchone()[0]

        print(f"Active courses in database: {course_count}")
        print(f"Sections in selected semester: {section_count}")
        print(f"Section meetings: {meeting_count}")
        print(f"Prerequisite relationships: {prerequisite_count}")

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    main()
