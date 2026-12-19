import sqlite3


def create_assignment_db():
    """Create an isolated in-memory database for Assignment tests."""

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    db.executescript("""
        CREATE TABLE USER (
            user_id INTEGER PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE STUDENT_PROFILE (
            user_id INTEGER PRIMARY KEY,
            student_number TEXT NOT NULL UNIQUE,
            FOREIGN KEY (user_id) REFERENCES USER(user_id)
        );

        CREATE TABLE SEMESTER (
            semester_id INTEGER PRIMARY KEY,
            code TEXT NOT NULL,
            name TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            is_current INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE COURSE (
            course_id INTEGER PRIMARY KEY,
            course_code TEXT NOT NULL,
            title TEXT NOT NULL,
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

        CREATE TABLE SECTION_STAFF_ASSIGNMENT (
            assignment_id INTEGER PRIMARY KEY,
            section_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            staff_role TEXT NOT NULL,
            is_primary INTEGER NOT NULL DEFAULT 0,
            UNIQUE (section_id, user_id, staff_role),
            FOREIGN KEY (section_id) REFERENCES SECTION(section_id),
            FOREIGN KEY (user_id) REFERENCES USER(user_id)
        );

        CREATE TABLE STUDENT_COURSE_PLAN (
            plan_id INTEGER PRIMARY KEY,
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
            FOREIGN KEY (plan_id)
                REFERENCES STUDENT_COURSE_PLAN(plan_id),
            FOREIGN KEY (section_id) REFERENCES SECTION(section_id)
        );

        CREATE TABLE ASSIGNMENT (
            assignment_id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            semester_id INTEGER NOT NULL,
            created_by_user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            due_at TEXT NOT NULL,
            allowed_extensions TEXT NOT NULL,
            max_file_size_mb INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id),
            FOREIGN KEY (semester_id) REFERENCES SEMESTER(semester_id),
            FOREIGN KEY (created_by_user_id) REFERENCES USER(user_id)
        );

        CREATE TABLE ASSIGNMENT_SUBMISSION (
            submission_id INTEGER PRIMARY KEY,
            assignment_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            version_number INTEGER NOT NULL,
            original_file_name TEXT NOT NULL,
            stored_file_path TEXT NOT NULL,
            file_extension TEXT NOT NULL,
            file_size_bytes INTEGER NOT NULL,
            receipt_code TEXT NOT NULL UNIQUE,
            submitted_at TEXT NOT NULL,
            UNIQUE (assignment_id, student_id, version_number),
            FOREIGN KEY (assignment_id)
                REFERENCES ASSIGNMENT(assignment_id),
            FOREIGN KEY (student_id)
                REFERENCES STUDENT_PROFILE(user_id)
        );

        INSERT INTO USER (
            user_id, email, full_name, role, is_active
        )
        VALUES
            (1, 'student@test.local', 'Student One', 'STUDENT', 1),
            (2, 'ta@test.local', 'TA One', 'TA', 1),
            (3, 'instructor@test.local', 'Instructor One', 'INSTRUCTOR', 1),
            (4, 'admin@test.local', 'Admin One', 'ADMIN', 1),
            (5, 'student2@test.local', 'Student Two', 'STUDENT', 1),
            (6, 'ta2@test.local', 'TA Two', 'TA', 1),
            (7, 'inactive@test.local', 'Inactive TA', 'TA', 0),
            (8, 'instructor2@test.local', 'Instructor Two', 'INSTRUCTOR', 1);

        INSERT INTO STUDENT_PROFILE (user_id, student_number)
        VALUES
            (1, 'ST-001'),
            (5, 'ST-002');

        INSERT INTO SEMESTER (
            semester_id, code, name,
            start_date, end_date, is_current
        )
        VALUES
            (1, 'FALL-TEST', 'Fall Test',
             '2026-08-01', '2027-01-01', 1),
            (2, 'SPRING-TEST', 'Spring Test',
             '2025-01-01', '2025-06-01', 0);

        INSERT INTO COURSE (
            course_id, course_code, title, is_active
        )
        VALUES
            (10, 'AI-101', 'Artificial Intelligence I', 1),
            (11, 'AI-102', 'Data Science I', 1),
            (12, 'OLD-101', 'Inactive Course', 0);

        INSERT INTO SECTION (
            section_id, course_id, semester_id,
            section_code, capacity, enrolled_count, is_active
        )
        VALUES
            (100, 10, 1, 'LEC-01', 30, 10, 1),
            (101, 11, 1, 'LEC-01', 30, 5, 1),
            (102, 10, 2, 'LEC-01', 30, 0, 1),
            (103, 10, 1, 'LEC-02', 30, 0, 0);

        INSERT INTO SECTION_STAFF_ASSIGNMENT (
            assignment_id, section_id, user_id, staff_role, is_primary
        )
        VALUES
            (1, 100, 2, 'TA', 0),
            (2, 100, 3, 'INSTRUCTOR', 1),
            (3, 101, 2, 'TA', 0),
            (4, 102, 2, 'TA', 0);

        INSERT INTO STUDENT_COURSE_PLAN (
            plan_id, student_id, semester_id,
            title, created_at, updated_at
        )
        VALUES
            (1001, 1, 1, 'My Course Plan',
             '2026-08-01', '2026-08-01'),
            (1002, 5, 1, 'My Course Plan',
             '2026-08-01', '2026-08-01');

        INSERT INTO STUDENT_PLAN_SECTION (plan_id, section_id)
        VALUES
            (1001, 100),
            (1002, 101);

        INSERT INTO ASSIGNMENT (
            assignment_id, course_id, semester_id,
            created_by_user_id, title, description, due_at,
            allowed_extensions, max_file_size_mb, created_at
        )
        VALUES
            (500, 10, 1, 3, 'AI Assignment',
             'Test instructions', '2099-12-31T23:59',
             'pdf,docx', 5, '2026-12-01T10:00'),

            (501, 11, 1, 3, 'Data Assignment',
             'Other course', '2099-12-31T23:59',
             'pdf', 5, '2026-12-01T10:00'),

            (502, 10, 2, 3, 'Old Semester Assignment',
             'Previous semester', '2099-12-31T23:59',
             'pdf', 5, '2025-01-01T10:00'),

            (503, 10, 1, 3, 'Expired Assignment',
             'Expired deadline', '2000-01-01T00:00',
             'pdf', 5, '2026-12-01T10:00'),

            (504, 10, 1, 3, 'Invalid Deadline Assignment',
             'Invalid deadline', 'not-a-date',
             'pdf', 5, '2026-12-01T10:00'),

            (505, 10, 1, 3, 'Small File Limit Assignment',
             'One MB limit', '2099-12-31T23:59',
             'pdf', 1, '2026-12-01T10:00');

        INSERT INTO ASSIGNMENT_SUBMISSION (
            submission_id, assignment_id, student_id,
            version_number, original_file_name, stored_file_path,
            file_extension, file_size_bytes, receipt_code, submitted_at
        )
        VALUES
            (700, 500, 1, 1, 'work-v1.pdf', 'stored-v1.pdf',
             'pdf', 100, 'UP-TEST-001', '2026-12-05T10:00:00'),

            (701, 500, 1, 2, 'work-v2.pdf', 'stored-v2.pdf',
             'pdf', 200, 'UP-TEST-002', '2026-12-06T10:00:00'),

            (702, 500, 5, 1, 'other-student.pdf', 'other.pdf',
             'pdf', 150, 'UP-TEST-003', '2026-12-06T11:00:00');
    """)

    db.commit()
    return db
