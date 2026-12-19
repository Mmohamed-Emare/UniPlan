import sqlite3


def create_academic_record_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    db.executescript("""
        CREATE TABLE USER (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL,
            role TEXT NOT NULL
        );

        CREATE TABLE STUDENT_PROFILE (
            user_id INTEGER PRIMARY KEY,
            student_number TEXT NOT NULL UNIQUE,
            FOREIGN KEY (user_id) REFERENCES USER(user_id)
        );

        CREATE TABLE COURSE (
            course_id INTEGER PRIMARY KEY,
            course_code TEXT NOT NULL,
            title TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE SEMESTER (
            semester_id INTEGER PRIMARY KEY,
            code TEXT NOT NULL,
            name TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            is_current INTEGER NOT NULL DEFAULT 0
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
            completion_status TEXT NOT NULL
                CHECK (completion_status IN ('PASSED', 'FAILED')),
            completed_at TEXT NOT NULL,
            FOREIGN KEY (student_id) REFERENCES STUDENT_PROFILE(user_id),
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id),
            FOREIGN KEY (semester_id) REFERENCES SEMESTER(semester_id)
        );

        INSERT INTO USER VALUES
            (1, 'Admin One', 'admin@example.test', 'ADMIN'),
            (2, 'Student One', 'student@example.test', 'STUDENT'),
            (3, 'TA One', 'ta@example.test', 'TA');

        INSERT INTO STUDENT_PROFILE VALUES
            (2, 'ST-001');

        INSERT INTO COURSE VALUES
            (10, 'CS101', 'Introduction to Computing', 1),
            (11, 'CS102', 'Data Structures', 1);

        INSERT INTO SEMESTER VALUES
            (20, 'FALL-TEST', 'Fall Test',
             '2026-08-01', '2027-01-01', 1),
            (21, 'SPRING-TEST', 'Spring Test',
             '2027-01-02', '2027-06-01', 0);

        INSERT INTO COURSE_PREREQUISITE VALUES
            (11, 10);

        INSERT INTO STUDENT_COMPLETED_COURSE (
            student_id,
            course_id,
            semester_id,
            completion_status,
            completed_at
        )
        VALUES (
            2, 10, 20, 'FAILED', '2024-01-01T00:00:00+00:00'
        );
    """)

    db.commit()
    return db
