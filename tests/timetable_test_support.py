import sqlite3
from datetime import datetime, timezone


def create_timetable_db():
    """Create an isolated SQLite database for timetable tests."""

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    db.executescript("""
        CREATE TABLE STUDENT_PROFILE (
            user_id INTEGER PRIMARY KEY
        );

        CREATE TABLE SEMESTER (
            semester_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            is_current INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE COURSE (
            course_id INTEGER PRIMARY KEY,
            course_code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            credits INTEGER NOT NULL CHECK (credits > 0),
            is_active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE COURSE_COMPONENT (
            component_id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            component_code TEXT NOT NULL,
            component_type TEXT NOT NULL CHECK (
                component_type IN ('LECTURE', 'LAB', 'TUTORIAL')
            ),
            component_name TEXT NOT NULL,
            is_required INTEGER NOT NULL DEFAULT 1,
            display_order INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (course_id)
                REFERENCES COURSE(course_id) ON DELETE CASCADE,
            UNIQUE (course_id, component_code)
        );

        CREATE TABLE COURSE_PREREQUISITE (
            course_id INTEGER NOT NULL,
            prerequisite_course_id INTEGER NOT NULL,
            PRIMARY KEY (course_id, prerequisite_course_id),
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id),
            FOREIGN KEY (prerequisite_course_id) REFERENCES COURSE(course_id)
        );

        CREATE TABLE STUDENT_COMPLETED_COURSE (
            completion_id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            course_id INTEGER NOT NULL,
            semester_id INTEGER NOT NULL,
            completion_status TEXT NOT NULL,
            completed_at TEXT NOT NULL,
            FOREIGN KEY (student_id)
                REFERENCES STUDENT_PROFILE(user_id),
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id),
            FOREIGN KEY (semester_id) REFERENCES SEMESTER(semester_id)
        );

        CREATE TABLE SECTION (
            section_id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            semester_id INTEGER NOT NULL,
            section_code TEXT NOT NULL,
            capacity INTEGER NOT NULL CHECK (capacity > 0),
            enrolled_count INTEGER NOT NULL DEFAULT 0
                CHECK (
                    enrolled_count >= 0
                    AND enrolled_count <= capacity
                ),
            is_active INTEGER NOT NULL DEFAULT 1,
            component_id INTEGER,
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id),
            FOREIGN KEY (semester_id) REFERENCES SEMESTER(semester_id),
            FOREIGN KEY (component_id)
                REFERENCES COURSE_COMPONENT(component_id),
            UNIQUE (course_id, semester_id, section_code)
        );

        CREATE TABLE SECTION_MEETING (
            meeting_id INTEGER PRIMARY KEY,
            section_id INTEGER NOT NULL,
            day_of_week TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            location TEXT,
            FOREIGN KEY (section_id)
                REFERENCES SECTION(section_id) ON DELETE CASCADE
        );

        CREATE TABLE STUDENT_COURSE_PLAN (
            plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            semester_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (student_id)
                REFERENCES STUDENT_PROFILE(user_id) ON DELETE CASCADE,
            FOREIGN KEY (semester_id) REFERENCES SEMESTER(semester_id)
        );

        CREATE TABLE STUDENT_PLAN_SECTION (
            plan_id INTEGER NOT NULL,
            section_id INTEGER NOT NULL,
            PRIMARY KEY (plan_id, section_id),
            FOREIGN KEY (plan_id)
                REFERENCES STUDENT_COURSE_PLAN(plan_id) ON DELETE CASCADE,
            FOREIGN KEY (section_id) REFERENCES SECTION(section_id)
        );

        CREATE TABLE TIMETABLE (
            timetable_id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            is_selected INTEGER NOT NULL DEFAULT 0
                CHECK (is_selected IN (0, 1)),
            generation_mode TEXT NOT NULL
                CHECK (generation_mode IN ('MANUAL', 'AUTO')),
            generated_at TEXT NOT NULL,
            FOREIGN KEY (plan_id)
                REFERENCES STUDENT_COURSE_PLAN(plan_id) ON DELETE CASCADE
        );

        CREATE TABLE TIMETABLE_SECTION (
            timetable_id INTEGER NOT NULL,
            section_id INTEGER NOT NULL,
            PRIMARY KEY (timetable_id, section_id),
            FOREIGN KEY (timetable_id)
                REFERENCES TIMETABLE(timetable_id) ON DELETE CASCADE,
            FOREIGN KEY (section_id) REFERENCES SECTION(section_id)
        );

        CREATE UNIQUE INDEX ux_one_selected_timetable_per_plan
            ON TIMETABLE(plan_id)
            WHERE is_selected = 1;

        INSERT INTO STUDENT_PROFILE (user_id)
        VALUES (1), (2);

        INSERT INTO SEMESTER (semester_id, name, is_current)
        VALUES
            (1, 'Fall Test Semester', 1),
            (2, 'Spring Test Semester', 0);

        INSERT INTO COURSE (
            course_id, course_code, title, credits, is_active
        )
        VALUES
            (10, 'CS101', 'Introduction to Computing', 3, 1),
            (11, 'CS102', 'Data Structures', 4, 1),
            (12, 'CS201', 'Advanced Computing', 3, 1),
            (13, 'FULL101', 'Full Section Course', 3, 1),
            (14, 'NOMEET101', 'Course Without Meeting', 3, 1),
            (15, 'NOCOMP101', 'Course Without Components', 3, 1);

        INSERT INTO COURSE_COMPONENT (
            component_id,
            course_id,
            component_code,
            component_type,
            component_name,
            is_required,
            display_order
        )
        VALUES
            (1001, 10, 'LEC', 'LECTURE', 'Lecture', 1, 1),
            (1002, 10, 'LAB', 'LAB', 'Laboratory', 1, 2),
            (1101, 11, 'LEC', 'LECTURE', 'Lecture', 1, 1),
            (1201, 12, 'LEC', 'LECTURE', 'Lecture', 1, 1),
            (1301, 13, 'LEC', 'LECTURE', 'Lecture', 1, 1),
            (1401, 14, 'LEC', 'LECTURE', 'Lecture', 1, 1);

        INSERT INTO COURSE_PREREQUISITE (
            course_id, prerequisite_course_id
        )
        VALUES (12, 10);

        INSERT INTO SECTION (
            section_id,
            course_id,
            semester_id,
            section_code,
            capacity,
            enrolled_count,
            is_active,
            component_id
        )
        VALUES
            (100, 10, 1, 'LEC-01', 30, 0, 1, 1001),
            (101, 10, 1, 'LEC-02', 30, 0, 1, 1001),
            (102, 10, 1, 'LAB-01', 20, 0, 1, 1002),
            (103, 10, 1, 'LAB-02', 20, 0, 1, 1002),

            (110, 11, 1, 'LEC-01', 30, 0, 1, 1101),
            (111, 11, 1, 'LEC-02', 30, 0, 1, 1101),

            (120, 12, 1, 'LEC-01', 30, 0, 1, 1201),

            (130, 13, 1, 'LEC-01', 1, 1, 1, 1301),

            (140, 14, 1, 'LEC-01', 30, 0, 1, 1401),

            (150, 15, 1, 'LEC-01', 30, 0, 1, NULL),

            (160, 10, 2, 'LEC-01', 30, 0, 1, 1001),
            (170, 10, 1, 'LEC-OLD', 30, 0, 0, 1001);

        INSERT INTO SECTION_MEETING (
            meeting_id,
            section_id,
            day_of_week,
            start_time,
            end_time,
            location
        )
        VALUES
            (1000, 100, 'SUNDAY', '09:00', '10:00', 'ROOM-A'),
            (1001, 101, 'MONDAY', '09:00', '10:00', 'ROOM-B'),
            (1002, 102, 'TUESDAY', '09:00', '10:00', 'LAB-A'),
            (1003, 103, 'TUESDAY', '10:00', '11:00', 'LAB-B'),

            (1010, 110, 'SUNDAY', '10:00', '11:00', 'ROOM-C'),
            (1011, 111, 'MONDAY', '09:30', '10:30', 'ROOM-D'),

            (1020, 120, 'WEDNESDAY', '09:00', '10:00', 'ROOM-E'),
            (1030, 130, 'THURSDAY', '09:00', '10:00', 'ROOM-F');

        INSERT INTO STUDENT_COURSE_PLAN (
            plan_id,
            student_id,
            semester_id,
            title,
            created_at,
            updated_at
        )
        VALUES
            (1, 1, 1, 'Student One Plan', '2026-09-01', '2026-09-01'),
            (2, 2, 1, 'Student Two Plan', '2026-09-01', '2026-09-01');

        INSERT INTO STUDENT_PLAN_SECTION (plan_id, section_id)
        VALUES
            (1, 100),
            (1, 102),
            (1, 110),
            (2, 120);
    """)

    db.commit()
    return db


def create_plan(
    db,
    student_id=1,
    section_ids=None,
    semester_id=1,
    title="Test Plan",
):
    """Create a student plan and optionally add its selected sections."""

    cursor = db.execute(
        """
        INSERT INTO STUDENT_COURSE_PLAN (
            student_id,
            semester_id,
            title,
            created_at,
            updated_at
        )
        VALUES (?, ?, ?, '2026-09-01', '2026-09-01')
        """,
        (student_id, semester_id, title),
    )

    plan_id = cursor.lastrowid

    if section_ids:
        db.executemany(
            """
            INSERT INTO STUDENT_PLAN_SECTION (plan_id, section_id)
            VALUES (?, ?)
            """,
            [
                (plan_id, section_id)
                for section_id in section_ids
            ],
        )

    db.commit()
    return plan_id


def add_completed_course(
    db,
    student_id=1,
    course_id=10,
    semester_id=2,
    status="PASSED",
):
    db.execute(
        """
        INSERT INTO STUDENT_COMPLETED_COURSE (
            student_id,
            course_id,
            semester_id,
            completion_status,
            completed_at
        )
        VALUES (?, ?, ?, ?, '2026-06-01')
        """,
        (student_id, course_id, semester_id, status),
    )

    db.commit()


def create_saved_timetable(
    db,
    plan_id,
    section_ids,
    name="Saved Test Timetable",
    is_selected=False,
    generation_mode="AUTO",
    generated_at=None,
):
    if generated_at is None:
        generated_at = datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )

    cursor = db.execute(
        """
        INSERT INTO TIMETABLE (
            plan_id,
            name,
            is_selected,
            generation_mode,
            generated_at
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            plan_id,
            name,
            int(is_selected),
            generation_mode,
            generated_at,
        ),
    )

    timetable_id = cursor.lastrowid

    db.executemany(
        """
        INSERT INTO TIMETABLE_SECTION (timetable_id, section_id)
        VALUES (?, ?)
        """,
        [
            (timetable_id, section_id)
            for section_id in section_ids
        ],
    )

    db.commit()
    return timetable_id
