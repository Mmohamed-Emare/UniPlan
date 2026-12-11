from contextlib import contextmanager
import sqlite3


class AcademicRecordRepository:
    """Handles academic-record queries and persistence."""

    @contextmanager
    def transaction(self, db: sqlite3.Connection):
        """Execute a multi-step academic-record operation atomically."""

        db.execute("BEGIN IMMEDIATE")

        try:
            yield
        except Exception:
            db.rollback()
            raise
        else:
            db.commit()

    # --------------------------------------------------------
    # Data used by the Academic Records page
    # --------------------------------------------------------

    def list_students(self, db: sqlite3.Connection) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                u.user_id,
                u.full_name,
                u.email,
                sp.student_number
            FROM USER u
            JOIN STUDENT_PROFILE sp
                ON sp.user_id = u.user_id
            WHERE u.role = 'STUDENT'
            ORDER BY u.full_name, u.user_id
            """
        ).fetchall()

        return [dict(row) for row in rows]

    def list_courses(self, db: sqlite3.Connection) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                course_id,
                course_code,
                title,
                is_active
            FROM COURSE
            ORDER BY course_code
            """
        ).fetchall()

        return [dict(row) for row in rows]

    def list_semesters(self, db: sqlite3.Connection) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                semester_id,
                code,
                name,
                start_date,
                end_date
            FROM SEMESTER
            ORDER BY start_date DESC, semester_id DESC
            """
        ).fetchall()

        return [dict(row) for row in rows]

    def list_records(
        self,
        db: sqlite3.Connection,
        *,
        selected_student_id: int | None,
        selected_course_id: int | None,
        selected_semester_id: int | None,
        status_filter: str,
        search_query: str,
    ) -> list[dict]:
        conditions = []
        parameters = []

        if selected_student_id is not None:
            conditions.append("scr.student_id = ?")
            parameters.append(selected_student_id)

        if selected_course_id is not None:
            conditions.append("scr.course_id = ?")
            parameters.append(selected_course_id)

        if selected_semester_id is not None:
            conditions.append("scr.semester_id = ?")
            parameters.append(selected_semester_id)

        if status_filter != "ALL":
            conditions.append("scr.completion_status = ?")
            parameters.append(status_filter)

        if search_query:
            search_pattern = f"%{search_query}%"

            conditions.append(
                """
                (
                    u.full_name LIKE ?
                    OR u.email LIKE ?
                    OR sp.student_number LIKE ?
                    OR c.course_code LIKE ?
                    OR c.title LIKE ?
                )
                """
            )

            parameters.extend([search_pattern] * 5)

        where_clause = (
            "WHERE " + " AND ".join(conditions)
            if conditions
            else ""
        )

        rows = db.execute(
            f"""
            SELECT
                scr.completion_id,
                scr.student_id,
                scr.course_id,
                scr.semester_id,
                scr.completion_status,
                scr.completed_at,
                u.full_name AS student_name,
                u.email AS student_email,
                sp.student_number,
                c.course_code,
                c.title AS course_title,
                sem.code AS semester_code,
                sem.name AS semester_name
            FROM STUDENT_COMPLETED_COURSE scr
            JOIN STUDENT_PROFILE sp
                ON sp.user_id = scr.student_id
            JOIN USER u
                ON u.user_id = sp.user_id
            JOIN COURSE c
                ON c.course_id = scr.course_id
            JOIN SEMESTER sem
                ON sem.semester_id = scr.semester_id
            {where_clause}
            ORDER BY scr.completed_at DESC, scr.completion_id DESC
            LIMIT 300
            """,
            parameters,
        ).fetchall()

        return [dict(row) for row in rows]

    def get_record_stats(self, db: sqlite3.Connection) -> dict[str, int]:
        row = db.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(
                    CASE
                        WHEN completion_status = 'PASSED' THEN 1
                        ELSE 0
                    END
                ) AS passed,
                SUM(
                    CASE
                        WHEN completion_status = 'FAILED' THEN 1
                        ELSE 0
                    END
                ) AS failed
            FROM STUDENT_COMPLETED_COURSE
            """
        ).fetchone()

        return {
            "total": int(row["total"] or 0),
            "passed": int(row["passed"] or 0),
            "failed": int(row["failed"] or 0),
        }

    # --------------------------------------------------------
    # Validation lookups and record creation
    # --------------------------------------------------------

    def get_student(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                u.user_id,
                u.full_name
            FROM USER u
            JOIN STUDENT_PROFILE sp
                ON sp.user_id = u.user_id
            WHERE u.user_id = ?
              AND u.role = 'STUDENT'
            """,
            (student_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def get_course(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT course_id, course_code, title
            FROM COURSE
            WHERE course_id = ?
            """,
            (course_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def get_semester(
        self,
        db: sqlite3.Connection,
        semester_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT semester_id, code, name
            FROM SEMESTER
            WHERE semester_id = ?
            """,
            (semester_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def create_record(
        self,
        db: sqlite3.Connection,
        *,
        student_id: int,
        course_id: int,
        semester_id: int,
        completion_status: str,
        completed_at: str,
    ) -> int:
        cursor = db.execute(
            """
            INSERT INTO STUDENT_COMPLETED_COURSE (
                student_id,
                course_id,
                semester_id,
                completion_status,
                completed_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                student_id,
                course_id,
                semester_id,
                completion_status,
                completed_at,
            ),
        )

        return int(cursor.lastrowid)
