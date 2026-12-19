import sqlite3


def create_course_administration_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    db.executescript("""
        CREATE TABLE DEPARTMENT (
            department_id INTEGER PRIMARY KEY,
            department_name TEXT NOT NULL,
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

        CREATE TABLE COURSE (
            course_id INTEGER PRIMARY KEY,
            course_code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            credits INTEGER NOT NULL CHECK (credits > 0),
            department TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1
                CHECK (is_active IN (0, 1)),
            department_id INTEGER
        );

        CREATE TABLE COURSE_COMPONENT (
            component_id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            component_code TEXT NOT NULL,
            component_type TEXT NOT NULL
                CHECK (
                    component_type IN (
                        'LECTURE', 'LAB', 'TUTORIAL'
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
        );

        CREATE TABLE SECTION (
            section_id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            semester_id INTEGER NOT NULL,
            section_code TEXT NOT NULL,
            capacity INTEGER NOT NULL CHECK (capacity > 0),
            enrolled_count INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1,
            component_id INTEGER,
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id),
            FOREIGN KEY (semester_id) REFERENCES SEMESTER(semester_id),
            FOREIGN KEY (component_id)
                REFERENCES COURSE_COMPONENT(component_id),
            UNIQUE (course_id, semester_id, section_code)
        );

        CREATE TABLE STUDENT_PLAN_SECTION (
            plan_id INTEGER NOT NULL,
            section_id INTEGER NOT NULL
        );

        CREATE TABLE TIMETABLE_SECTION (
            timetable_id INTEGER NOT NULL,
            section_id INTEGER NOT NULL
        );

        CREATE TABLE COURSE_PREREQUISITE (
            course_id INTEGER NOT NULL,
            prerequisite_course_id INTEGER NOT NULL,
            PRIMARY KEY (course_id, prerequisite_course_id),
            CHECK (course_id <> prerequisite_course_id),
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id),
            FOREIGN KEY (prerequisite_course_id)
                REFERENCES COURSE(course_id)
        );

        INSERT INTO DEPARTMENT VALUES
            (1, 'Computing', 1),
            (2, 'Inactive Department', 0);

        INSERT INTO SEMESTER VALUES
            (1, 'FALL-TEST', 'Fall Test',
             '2026-08-01', '2027-01-01', 1);

        INSERT INTO COURSE (
            course_id, course_code, title, credits,
            department, is_active, department_id
        )
        VALUES
            (1, 'CS101', 'Introduction to Computing',
             3, 'Computing', 1, 1),
            (2, 'CS102', 'Data Structures',
             4, 'Computing', 1, 1),
            (3, 'LEG101', 'Legacy Academic Course',
             3, 'Legacy Department', 1, NULL),
            (4, 'OLD101', 'Inactive Course',
             3, 'Computing', 0, 1);

        INSERT INTO COURSE_COMPONENT (
            component_id, course_id, component_code,
            component_type, component_name,
            is_required, display_order
        )
        VALUES
            (10, 1, 'LEC-01', 'LECTURE', 'Lecture',
             1, 1),
            (11, 1, 'LAB-01', 'LAB', 'Laboratory',
             1, 2),
            (12, 2, 'TUT-01', 'TUTORIAL', 'Tutorial',
             0, 1);

        INSERT INTO SECTION (
            section_id, course_id, semester_id,
            section_code, capacity, enrolled_count,
            is_active, component_id
        )
        VALUES
            (100, 1, 1, 'LEC-01', 30, 5, 1, 10);

        INSERT INTO STUDENT_PLAN_SECTION VALUES (1, 100);
        INSERT INTO TIMETABLE_SECTION VALUES (1, 100);

        INSERT INTO COURSE_PREREQUISITE VALUES (2, 1);
    """)

    db.commit()
    return db
