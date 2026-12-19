import sqlite3


def create_admin_user_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row

    db.executescript("""
        CREATE TABLE USER (
            user_id INTEGER PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL
                CHECK (role IN (
                    'STUDENT', 'TA', 'INSTRUCTOR', 'ADMIN'
                )),
            is_active INTEGER NOT NULL DEFAULT 1
                CHECK (is_active IN (0, 1)),
            created_at TEXT NOT NULL
        );

        INSERT INTO USER (
            user_id, email, password_hash, full_name,
            role, is_active, created_at
        )
        VALUES
            (1, 'admin@example.test', 'hash', 'Admin One',
             'ADMIN', 1, '2026-01-01T00:00:00'),
            (2, 'ta@example.test', 'hash', 'TA One',
             'TA', 1, '2026-01-02T00:00:00'),
            (3, 'instructor@example.test', 'hash', 'Instructor One',
             'INSTRUCTOR', 1, '2026-01-03T00:00:00'),
            (4, 'inactive-ta@example.test', 'hash', 'Inactive TA',
             'TA', 0, '2026-01-04T00:00:00'),
            (5, 'student@example.test', 'hash', 'Student One',
             'STUDENT', 1, '2026-01-05T00:00:00');
    """)

    db.commit()
    return db
