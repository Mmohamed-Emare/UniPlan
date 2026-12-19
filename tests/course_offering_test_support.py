import sqlite3


def create_course_offering_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    db.executescript("""
        CREATE TABLE COURSE (
            course_id INTEGER PRIMARY KEY,
            course_code TEXT NOT NULL,
            title TEXT NOT NULL,
            credits INTEGER NOT NULL,
            is_active INTEGER NOT NULL
        );

        CREATE TABLE SEMESTER (
            semester_id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            is_current INTEGER NOT NULL
        );

        CREATE TABLE COURSE_COMPONENT (
            component_id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            component_code TEXT NOT NULL,
            component_type TEXT NOT NULL,
            component_name TEXT NOT NULL,
            is_required INTEGER NOT NULL,
            display_order INTEGER NOT NULL,
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id)
        );

        CREATE TABLE SECTION (
            section_id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            semester_id INTEGER NOT NULL,
            section_code TEXT NOT NULL,
            capacity INTEGER NOT NULL,
            enrolled_count INTEGER NOT NULL,
            is_active INTEGER NOT NULL,
            component_id INTEGER NOT NULL,
            UNIQUE (course_id, semester_id, section_code),
            FOREIGN KEY (course_id) REFERENCES COURSE(course_id),
            FOREIGN KEY (semester_id) REFERENCES SEMESTER(semester_id),
            FOREIGN KEY (component_id)
                REFERENCES COURSE_COMPONENT(component_id)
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


        CREATE TABLE STUDENT_PLAN_SECTION (
            plan_section_id INTEGER PRIMARY KEY,
            section_id INTEGER NOT NULL
        );

        CREATE TABLE TIMETABLE_SECTION (
            timetable_section_id INTEGER PRIMARY KEY,
            section_id INTEGER NOT NULL
        );

        INSERT INTO COURSE VALUES
            (1, 'CS101', 'Introduction to Computing', 3, 1),
            (2, 'CS102', 'Inactive Course', 3, 0);

        INSERT INTO SEMESTER VALUES
            (1, 'FALL-2026', 'Fall 2026',
             '2026-08-01', '2026-12-31', 1),
            (2, 'SPRING-2027', 'Spring 2027',
             '2027-01-01', '2027-05-30', 0);

        INSERT INTO COURSE_COMPONENT VALUES
            (1, 1, 'LEC', 'LECTURE', 'Lecture', 1, 1),
            (2, 1, 'LAB', 'LAB', 'Laboratory', 1, 2),
            (3, 2, 'LEC', 'LECTURE', 'Lecture', 1, 1);

        INSERT INTO SECTION VALUES
            (1, 1, 1, 'LEC-01', 30, 10, 1, 1),
            (2, 1, 1, 'LAB-01', 20, 5, 1, 2),
            (3, 1, 2, 'LEC-02', 25, 0, 1, 1);

        INSERT INTO SECTION_MEETING VALUES
            (1, 1, 'SUNDAY', '09:00', '10:30', 'Room A'),
            (2, 1, 'TUESDAY', '09:00', '10:30', 'Room A'),
            (3, 2, 'MONDAY', '11:00', '12:30', 'Lab 1');
    """)

    db.commit()
    return db
