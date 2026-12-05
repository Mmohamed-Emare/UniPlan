
from pathlib import Path
import shutil
import sqlite3
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = (
    PROJECT_ROOT
    / "app"
    / "database"
    / "uniplan_test.db"
)
BACKUP_PATH = (
    PROJECT_ROOT
    / "app"
    / "database"
    / "uniplan_test_before_university_migration.db"
)

MIGRATION_ID = "001_full_university_dataset"


REQUIRED_TABLES = {
    "COURSE",
    "COURSE_PREREQUISITE",
    "SECTION",
    "SECTION_MEETING",
    "SEMESTER",
    "USER",
    "STUDENT_PROFILE",
    "STUDENT_COURSE_PLAN",
    "STUDENT_PLAN_SECTION",
    "TIMETABLE",
    "TIMETABLE_SECTION",
}


def table_exists(connection, table_name):
    row = connection.execute(
        """
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table'
          AND name = ?
        """,
        (table_name,),
    ).fetchone()

    return row is not None


def get_table_columns(connection, table_name):
    rows = connection.execute(
        f'PRAGMA table_info("{table_name}")'
    ).fetchall()

    return {row["name"] for row in rows}


def validate_baseline(connection):
    existing_tables = {
        row["name"]
        for row in connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            """
        ).fetchall()
    }

    missing_tables = REQUIRED_TABLES - existing_tables

    if missing_tables:
        raise RuntimeError(
            "The test database does not match the expected "
            "baseline schema. Missing tables: "
            + ", ".join(sorted(missing_tables))
        )

    course_columns = get_table_columns(
        connection,
        "COURSE",
    )

    section_columns = get_table_columns(
        connection,
        "SECTION",
    )

    meeting_columns = get_table_columns(
        connection,
        "SECTION_MEETING",
    )

    expected_columns = {
        "COURSE": {"course_id", "course_code", "department"},
        "SECTION": {
            "section_id",
            "course_id",
            "semester_id",
            "capacity",
            "enrolled_count",
        },
        "SECTION_MEETING": {
            "meeting_id",
            "section_id",
            "day_of_week",
            "start_time",
            "end_time",
            "location",
        },
    }

    actual_columns = {
        "COURSE": course_columns,
        "SECTION": section_columns,
        "SECTION_MEETING": meeting_columns,
    }

    for table_name, required_columns in expected_columns.items():
        missing = required_columns - actual_columns[table_name]

        if missing:
            raise RuntimeError(
                f"Unexpected schema for {table_name}. "
                f"Missing columns: {', '.join(sorted(missing))}"
            )


def apply_migration(connection):
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS FACULTY (
            faculty_id INTEGER PRIMARY KEY,
            faculty_code TEXT NOT NULL UNIQUE,
            faculty_name TEXT NOT NULL UNIQUE,
            description TEXT,
            is_active INTEGER NOT NULL DEFAULT 1
                CHECK (is_active IN (0, 1))
        )
        """
    )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS DEPARTMENT (
            department_id INTEGER PRIMARY KEY,
            faculty_id INTEGER NOT NULL,
            department_code TEXT NOT NULL UNIQUE,
            department_name TEXT NOT NULL,
            description TEXT,
            is_active INTEGER NOT NULL DEFAULT 1
                CHECK (is_active IN (0, 1)),

            FOREIGN KEY (faculty_id)
                REFERENCES FACULTY(faculty_id),

            UNIQUE (faculty_id, department_name)
        )
        """
    )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS MAJOR (
            major_id INTEGER PRIMARY KEY,
            department_id INTEGER NOT NULL,
            major_code TEXT NOT NULL UNIQUE,
            major_name TEXT NOT NULL,
            degree_level TEXT NOT NULL DEFAULT 'BACHELOR'
                CHECK (
                    degree_level IN (
                        'BACHELOR',
                        'MASTER',
                        'DOCTORATE'
                    )
                ),
            duration_years INTEGER NOT NULL
                CHECK (duration_years BETWEEN 1 AND 8),
            description TEXT,
            is_active INTEGER NOT NULL DEFAULT 1
                CHECK (is_active IN (0, 1)),

            FOREIGN KEY (department_id)
                REFERENCES DEPARTMENT(department_id),

            UNIQUE (department_id, major_name)
        )
        """
    )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS MAJOR_COURSE (
            major_course_id INTEGER PRIMARY KEY,
            major_id INTEGER NOT NULL,
            course_id INTEGER NOT NULL,

            academic_year INTEGER NOT NULL
                CHECK (academic_year BETWEEN 1 AND 8),

            recommended_term TEXT NOT NULL
                CHECK (
                    recommended_term IN (
                        'FALL',
                        'SPRING',
                        'SUMMER'
                    )
                ),

            course_category TEXT NOT NULL
                CHECK (
                    course_category IN (
                        'MAJOR_REQUIREMENT',
                        'COLLEGE_REQUIREMENT',
                        'UNIVERSITY_REQUIREMENT',
                        'ELECTIVE'
                    )
                ),

            is_required INTEGER NOT NULL DEFAULT 1
                CHECK (is_required IN (0, 1)),

            elective_group TEXT,

            FOREIGN KEY (major_id)
                REFERENCES MAJOR(major_id)
                ON DELETE CASCADE,

            FOREIGN KEY (course_id)
                REFERENCES COURSE(course_id)
                ON DELETE CASCADE,

            UNIQUE (major_id, course_id)
        )
        """
    )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS COURSE_COMPONENT (
            component_id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            component_code TEXT NOT NULL,
            component_type TEXT NOT NULL
                CHECK (
                    component_type IN (
                        'LECTURE',
                        'LAB',
                        'TUTORIAL'
                    )
                ),
            component_name TEXT NOT NULL,
            is_required INTEGER NOT NULL DEFAULT 1
                CHECK (is_required IN (0, 1)),
            display_order INTEGER NOT NULL DEFAULT 1
                CHECK (display_order > 0),

            FOREIGN KEY (course_id)
                REFERENCES COURSE(course_id)
                ON DELETE CASCADE,

            UNIQUE (course_id, component_code)
        )
        """
    )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS BUILDING (
            building_id INTEGER PRIMARY KEY,
            building_code TEXT NOT NULL UNIQUE,
            building_name TEXT NOT NULL UNIQUE,
            campus_name TEXT NOT NULL DEFAULT 'Main Campus',
            description TEXT,
            is_active INTEGER NOT NULL DEFAULT 1
                CHECK (is_active IN (0, 1))
        )
        """
    )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS ROOM (
            room_id INTEGER PRIMARY KEY,
            building_id INTEGER NOT NULL,
            room_number TEXT NOT NULL,
            room_name TEXT,
            room_type TEXT NOT NULL
                CHECK (
                    room_type IN (
                        'LECTURE_HALL',
                        'CLASSROOM',
                        'LAB',
                        'COMPUTER_LAB',
                        'CLINICAL',
                        'AUDITORIUM',
                        'OTHER'
                    )
                ),
            capacity INTEGER NOT NULL
                CHECK (capacity > 0),
            is_active INTEGER NOT NULL DEFAULT 1
                CHECK (is_active IN (0, 1)),

            FOREIGN KEY (building_id)
                REFERENCES BUILDING(building_id),

            UNIQUE (building_id, room_number)
        )
        """
    )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS SECTION_STAFF_ASSIGNMENT (
            assignment_id INTEGER PRIMARY KEY,
            section_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            staff_role TEXT NOT NULL
                CHECK (
                    staff_role IN (
                        'INSTRUCTOR',
                        'TA'
                    )
                ),
            is_primary INTEGER NOT NULL DEFAULT 0
                CHECK (is_primary IN (0, 1)),

            FOREIGN KEY (section_id)
                REFERENCES SECTION(section_id)
                ON DELETE CASCADE,

            FOREIGN KEY (user_id)
                REFERENCES USER(user_id)
                ON DELETE CASCADE,

            UNIQUE (section_id, user_id, staff_role)
        )
        """
    )

    # Add normalized department ownership to existing courses.
    course_columns = get_table_columns(
        connection,
        "COURSE",
    )

    if "department_id" not in course_columns:
        connection.execute(
            """
            ALTER TABLE COURSE
            ADD COLUMN department_id INTEGER
                REFERENCES DEPARTMENT(department_id)
            """
        )

    # Connect each section to its course component.
    section_columns = get_table_columns(
        connection,
        "SECTION",
    )

    if "component_id" not in section_columns:
        connection.execute(
            """
            ALTER TABLE SECTION
            ADD COLUMN component_id INTEGER
                REFERENCES COURSE_COMPONENT(component_id)
            """
        )

    # Add structured room assignment while preserving legacy location text.
    meeting_columns = get_table_columns(
        connection,
        "SECTION_MEETING",
    )

    if "room_id" not in meeting_columns:
        connection.execute(
            """
            ALTER TABLE SECTION_MEETING
            ADD COLUMN room_id INTEGER
                REFERENCES ROOM(room_id)
            """
        )

    # A section's component must belong to the same course.
    connection.execute(
        """
        CREATE TRIGGER IF NOT EXISTS
        trg_section_component_course_insert
        BEFORE INSERT ON SECTION
        WHEN NEW.component_id IS NOT NULL
        BEGIN
            SELECT CASE
                WHEN NOT EXISTS (
                    SELECT 1
                    FROM COURSE_COMPONENT cc
                    WHERE cc.component_id = NEW.component_id
                      AND cc.course_id = NEW.course_id
                )
                THEN RAISE(
                    ABORT,
                    'Section component must belong to its course'
                )
            END;
        END
        """
    )

    connection.execute(
        """
        CREATE TRIGGER IF NOT EXISTS
        trg_section_component_course_update
        BEFORE UPDATE OF course_id, component_id ON SECTION
        WHEN NEW.component_id IS NOT NULL
        BEGIN
            SELECT CASE
                WHEN NOT EXISTS (
                    SELECT 1
                    FROM COURSE_COMPONENT cc
                    WHERE cc.component_id = NEW.component_id
                      AND cc.course_id = NEW.course_id
                )
                THEN RAISE(
                    ABORT,
                    'Section component must belong to its course'
                )
            END;
        END
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS
        idx_department_faculty
        ON DEPARTMENT(faculty_id)
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS
        idx_major_department
        ON MAJOR(department_id)
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS
        idx_major_course_major_term
        ON MAJOR_COURSE(
            major_id,
            academic_year,
            recommended_term
        )
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS
        idx_major_course_course
        ON MAJOR_COURSE(course_id)
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS
        idx_component_course
        ON COURSE_COMPONENT(course_id)
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS
        idx_section_component_semester
        ON SECTION(component_id, semester_id)
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS
        idx_room_building
        ON ROOM(building_id)
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS
        idx_staff_section
        ON SECTION_STAFF_ASSIGNMENT(section_id)
        """
    )

    connection.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS
        ux_one_primary_instructor_per_section
        ON SECTION_STAFF_ASSIGNMENT(section_id)
        WHERE staff_role = 'INSTRUCTOR'
          AND is_primary = 1
        """
    )


def main():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            "Test database was not found:\n"
            f"{DATABASE_PATH}\n"
            "Create it first using scripts/create_test_database.py"
        )

    # Never modify the original database.
    if DATABASE_PATH.name != "uniplan_test.db":
        raise RuntimeError(
            "Safety check failed: migration target is not "
            "uniplan_test.db"
        )

    # Keep a one-time backup before any migration attempt.
    if not BACKUP_PATH.exists():
        shutil.copy2(DATABASE_PATH, BACKUP_PATH)
        print(f"Backup created:\n{BACKUP_PATH}")
    else:
        print(f"Existing backup preserved:\n{BACKUP_PATH}")

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        validate_baseline(connection)

        connection.execute("BEGIN IMMEDIATE")

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                migration_id TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        already_applied = connection.execute(
            """
            SELECT 1
            FROM schema_migrations
            WHERE migration_id = ?
            """,
            (MIGRATION_ID,),
        ).fetchone()

        if already_applied:
            connection.rollback()
            print(
                f"Migration already applied: {MIGRATION_ID}"
            )
            return

        apply_migration(connection)

        connection.execute(
            """
            INSERT INTO schema_migrations (migration_id)
            VALUES (?)
            """,
            (MIGRATION_ID,),
        )

        connection.commit()

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        foreign_key_errors = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if integrity != "ok":
            raise RuntimeError(
                f"Integrity check failed: {integrity}"
            )

        if foreign_key_errors:
            raise RuntimeError(
                "Foreign key check failed:\n"
                + "\n".join(map(str, foreign_key_errors))
            )

        print("\nUniversity dataset schema migration successful.")
        print(f"Database: {DATABASE_PATH}")
        print("Original database was not modified.")
        print(f"Migration: {MIGRATION_ID}")
        print("Integrity check: OK")
        print("Foreign key check: OK")

        added_tables = [
            "FACULTY",
            "DEPARTMENT",
            "MAJOR",
            "MAJOR_COURSE",
            "COURSE_COMPONENT",
            "BUILDING",
            "ROOM",
            "SECTION_STAFF_ASSIGNMENT",
        ]

        print("\nNew tables:")
        for table_name in added_tables:
            print(f"  - {table_name}")

        print("\nNew columns:")
        print("  COURSE.department_id")
        print("  SECTION.component_id")
        print("  SECTION_MEETING.room_id")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\nMigration failed: {error}")
        sys.exit(1)
