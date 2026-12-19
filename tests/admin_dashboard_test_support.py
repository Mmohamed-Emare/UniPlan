import sqlite3


def create_admin_dashboard_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row

    db.executescript("""
        CREATE TABLE USER (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL,
            role TEXT NOT NULL,
            is_active INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE FACULTY (
            faculty_id INTEGER PRIMARY KEY
        );

        CREATE TABLE DEPARTMENT (
            department_id INTEGER PRIMARY KEY
        );

        CREATE TABLE MAJOR (
            major_id INTEGER PRIMARY KEY
        );

        CREATE TABLE COURSE (
            course_id INTEGER PRIMARY KEY,
            is_active INTEGER NOT NULL
        );

        CREATE TABLE SECTION (
            section_id INTEGER PRIMARY KEY,
            is_active INTEGER NOT NULL
        );

        CREATE TABLE ROOM (
            room_id INTEGER PRIMARY KEY,
            is_active INTEGER NOT NULL
        );

        CREATE TABLE SECTION_STAFF_ASSIGNMENT (
            assignment_id INTEGER PRIMARY KEY
        );

        CREATE TABLE STUDENT_COMPLETED_COURSE (
            completion_id INTEGER PRIMARY KEY
        );

        CREATE TABLE SEMESTER (
            semester_id INTEGER PRIMARY KEY,
            code TEXT NOT NULL,
            name TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            is_current INTEGER NOT NULL
        );

        INSERT INTO USER VALUES
            (1, 'Admin One', 'admin@example.test', 'ADMIN', 1, '2026-01-01'),
            (2, 'Student One', 'student1@example.test', 'STUDENT', 1, '2026-01-02'),
            (3, 'TA One', 'ta@example.test', 'TA', 1, '2026-01-03'),
            (4, 'Instructor One', 'instructor@example.test', 'INSTRUCTOR', 1, '2026-01-04'),
            (5, 'Student Two', 'student2@example.test', 'STUDENT', 0, '2026-01-05');

        INSERT INTO FACULTY VALUES (1), (2);
        INSERT INTO DEPARTMENT VALUES (1), (2), (3);
        INSERT INTO MAJOR VALUES (1), (2);

        INSERT INTO COURSE VALUES
            (1, 1), (2, 1), (3, 0);

        INSERT INTO SECTION VALUES
            (1, 1), (2, 1), (3, 0);

        INSERT INTO ROOM VALUES
            (1, 1), (2, 0);

        INSERT INTO SECTION_STAFF_ASSIGNMENT VALUES
            (1), (2), (3);

        INSERT INTO STUDENT_COMPLETED_COURSE VALUES
            (1), (2), (3), (4);

        INSERT INTO SEMESTER VALUES
            (1, 'FALL-TEST', 'Fall Test',
             '2026-08-01', '2027-01-01', 1),
            (2, 'SPRING-TEST', 'Spring Test',
             '2027-01-02', '2027-06-01', 0);
    """)

    db.commit()
    return db
