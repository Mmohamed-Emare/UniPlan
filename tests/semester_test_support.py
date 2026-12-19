import sqlite3


def create_semester_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row

    db.executescript("""
        CREATE TABLE SEMESTER (
            semester_id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL CHECK (end_date > start_date),
            is_current INTEGER NOT NULL DEFAULT 0
                CHECK (is_current IN (0, 1))
        );

        INSERT INTO SEMESTER (
            semester_id, code, name,
            start_date, end_date, is_current
        )
        VALUES
            (
                1, 'SPRING-2026', 'Spring 2026',
                '2026-01-01', '2026-05-30', 0
            ),
            (
                2, 'FALL-2026', 'Fall 2026',
                '2026-08-01', '2026-12-31', 1
            ),
            (
                3, 'SPRING-2027', 'Spring 2027',
                '2027-01-01', '2027-05-30', 0
            );
    """)

    db.commit()
    return db
