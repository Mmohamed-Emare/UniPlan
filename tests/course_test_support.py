import sqlite3


def create_course_db():
    """Create an isolated in-memory database for Course layer tests."""

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    db.executescript("""
        CREATE TABLE STUDENT_PROFILE (
            user_id INTEGER PRIMARY KEY
        );

        CREATE TABLE SEMESTER (
            semester_id INTEGER PRIMARY KEY,
            code TEXT NOT NULL,
            name TEXT NOT NULL,
            is_current INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE COURSE (
            course_id INTEGER PRIMARY KEY,
            course_code TEXT NOT NULL,
            title TEXT NOT NULL,
            credits INTEGER NOT NULL,
            department TEXT,
            is_active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE SECTION (
            section_id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            semester_id INTEGER NOT NULL,
            section_code TEXT NOT NULL,
            capacity INTEGER NOT NULL,
            enrolled_count INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id),
            FOREIGN KEY (semester_id) REFERENCES SEMESTER(semester_id)
        );

        CREATE TABLE SECTION_MEETING (
            meeting_id INTEGER PRIMARY KEY,
            section_id INTEGER NOT NULL,
            day_of_week TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            location TEXT,
            FOREIGN KEY (section_id) REFERENCES SECTION(section_id)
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
            FOREIGN KEY (student_id) REFERENCES STUDENT_PROFILE(user_id),
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id),
            FOREIGN KEY (semester_id) REFERENCES SEMESTER(semester_id)
        );

        CREATE TABLE STUDENT_COURSE_PLAN (
            plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            semester_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (student_id) REFERENCES STUDENT_PROFILE(user_id),
            FOREIGN KEY (semester_id) REFERENCES SEMESTER(semester_id)
        );

        CREATE TABLE STUDENT_PLAN_SECTION (
            plan_id INTEGER NOT NULL,
            section_id INTEGER NOT NULL,
            PRIMARY KEY (plan_id, section_id),
            FOREIGN KEY (plan_id) REFERENCES STUDENT_COURSE_PLAN(plan_id),
            FOREIGN KEY (section_id) REFERENCES SECTION(section_id)
        );

        INSERT INTO STUDENT_PROFILE (user_id)
        VALUES (1), (2);

        INSERT INTO SEMESTER (
            semester_id, code, name, is_current
        )
        VALUES (
            1, 'FALL-TEST', 'Fall Test Semester', 1
        );

        INSERT INTO COURSE (
            course_id, course_code, title, credits, department, is_active
        )
        VALUES
            (10, 'CS101', 'Introduction to Computing', 3, 'Computing', 1),
            (11, 'CS102', 'Data Structures', 4, 'Computing', 1),
            (12, 'CS201', 'Advanced Computing', 3, 'Computing', 1),
            (13, 'FULL101', 'Full Section Course', 3, 'Computing', 1),
            (14, 'BUS101', 'Business Introduction', 3, 'Business', 1),
            (15, 'OLD101', 'Inactive Course', 3, 'Computing', 0);

        INSERT INTO SECTION (
            section_id, course_id, semester_id,
            section_code, capacity, enrolled_count, is_active
        )
        VALUES
            (100, 10, 1, 'LEC-01', 30, 0, 1),
            (101, 10, 1, 'LEC-02', 30, 0, 1),
            (110, 11, 1, 'LEC-01', 30, 0, 1),
            (120, 12, 1, 'LEC-01', 30, 0, 1),
            (130, 13, 1, 'LEC-01', 1, 1, 1);

        INSERT INTO SECTION_MEETING (
            meeting_id, section_id, day_of_week,
            start_time, end_time, location
        )
        VALUES
            (1000, 100, 'MONDAY', '09:00', '10:00', 'ROOM-A'),
            (1001, 101, 'MONDAY', '10:00', '11:00', 'ROOM-B'),
            (1010, 110, 'TUESDAY', '09:00', '10:00', 'ROOM-C'),
            (1020, 120, 'WEDNESDAY', '09:00', '10:00', 'ROOM-D'),
            (1030, 130, 'THURSDAY', '09:00', '10:00', 'ROOM-E');

        INSERT INTO COURSE_PREREQUISITE (
            course_id, prerequisite_course_id
        )
        VALUES (12, 10);
    """)

    db.commit()
    return db
