import sqlite3


class AdminDashboardRepository:
    """Reads the aggregate data required by the Admin Dashboard."""

    STAT_QUERIES = {
        "total_users": "SELECT COUNT(*) AS total FROM USER",
        "active_users": """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE is_active = 1
        """,
        "students": """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE role = 'STUDENT'
        """,
        "tas": """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE role = 'TA'
        """,
        "instructors": """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE role = 'INSTRUCTOR'
        """,
        "admins": """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE role = 'ADMIN'
        """,
        "faculties": "SELECT COUNT(*) AS total FROM FACULTY",
        "departments": "SELECT COUNT(*) AS total FROM DEPARTMENT",
        "majors": "SELECT COUNT(*) AS total FROM MAJOR",
        "courses": """
            SELECT COUNT(*) AS total
            FROM COURSE
            WHERE is_active = 1
        """,
        "sections": """
            SELECT COUNT(*) AS total
            FROM SECTION
            WHERE is_active = 1
        """,
        "rooms": """
            SELECT COUNT(*) AS total
            FROM ROOM
            WHERE is_active = 1
        """,
        "staff_assignments": """
            SELECT COUNT(*) AS total
            FROM SECTION_STAFF_ASSIGNMENT
        """,
        "completed_course_records": """
            SELECT COUNT(*) AS total
            FROM STUDENT_COMPLETED_COURSE
        """,
    }

    def get_stats(self, db: sqlite3.Connection) -> dict[str, int]:
        stats = {}

        for name, query in self.STAT_QUERIES.items():
            row = db.execute(query).fetchone()
            stats[name] = int(row["total"])

        return stats

    def get_current_semester(
        self,
        db: sqlite3.Connection,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                semester_id,
                code,
                name,
                start_date,
                end_date
            FROM SEMESTER
            WHERE is_current = 1
            LIMIT 1
            """
        ).fetchone()

        return dict(row) if row is not None else None

    def list_recent_users(
        self,
        db: sqlite3.Connection,
    ) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                user_id,
                full_name,
                email,
                role,
                is_active,
                created_at
            FROM USER
            ORDER BY user_id DESC
            LIMIT 8
            """
        ).fetchall()

        return [dict(row) for row in rows]
