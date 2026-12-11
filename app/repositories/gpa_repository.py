import sqlite3

from app.models.gpa import (
    GPAEntry,
    GPACourse,
    GPAScale,
    Semester,
)


class GPARepository:
    """
    Handles all GPA database access.

    This repository is shared by the Student GPA Calculator
    and Administrator GPA Scale Management.
    """

    DEMO_SCALE = (
        ("A", 90.00, 100.00, 4.00),
        ("A-", 85.00, 89.99, 3.70),
        ("B+", 80.00, 84.99, 3.30),
        ("B", 75.00, 79.99, 3.00),
        ("B-", 70.00, 74.99, 2.70),
        ("C+", 65.00, 69.99, 2.30),
        ("C", 60.00, 64.99, 2.00),
        ("D", 50.00, 59.99, 1.00),
        ("F", 0.00, 49.99, 0.00),
    )

    ENTRY_SELECT = """
        SELECT
            ge.gpa_entry_id,
            ge.student_id,
            ge.course_id,
            ge.semester_id,
            ge.input_type,
            ge.numeric_score,
            ge.grade_scale_id,
            ge.created_at,

            gs.letter_grade,
            gs.grade_points,

            c.course_code,
            c.title AS course_title,
            c.credits,

            sem.code AS semester_code,
            sem.name AS semester_name

        FROM GPA_ENTRY ge

        JOIN GPA_SCALE gs
            ON gs.grade_scale_id = ge.grade_scale_id

        JOIN COURSE c
            ON c.course_id = ge.course_id

        JOIN SEMESTER sem
            ON sem.semester_id = ge.semester_id
    """

    # --------------------------------------------------------
    # Authorization support
    # --------------------------------------------------------

    def has_student_profile(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> bool:

        row = db.execute(
            """
            SELECT 1
            FROM STUDENT_PROFILE
            WHERE user_id = ?
            LIMIT 1
            """,
            (student_id,),
        ).fetchone()

        return row is not None

    # --------------------------------------------------------
    # Semester and course queries
    # --------------------------------------------------------

    def list_semesters(
        self,
        db: sqlite3.Connection,
    ) -> list[Semester]:

        rows = db.execute(
            """
            SELECT
                semester_id,
                code,
                name,
                start_date,
                end_date,
                is_current
            FROM SEMESTER
            ORDER BY
                start_date DESC,
                semester_id DESC
            """
        ).fetchall()

        return [Semester.from_row(row) for row in rows]

    def get_semester(
        self,
        db: sqlite3.Connection,
        semester_id: int,
    ) -> Semester | None:

        row = db.execute(
            """
            SELECT
                semester_id,
                code,
                name,
                start_date,
                end_date,
                is_current
            FROM SEMESTER
            WHERE semester_id = ?
            LIMIT 1
            """,
            (semester_id,),
        ).fetchone()

        return Semester.from_row(row) if row is not None else None

    def list_active_courses(
        self,
        db: sqlite3.Connection,
    ) -> list[GPACourse]:

        rows = db.execute(
            """
            SELECT
                course_id,
                course_code,
                title,
                credits
            FROM COURSE
            WHERE is_active = 1
            ORDER BY course_code
            """
        ).fetchall()

        return [GPACourse.from_row(row) for row in rows]

    def get_active_course(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> GPACourse | None:

        row = db.execute(
            """
            SELECT
                course_id,
                course_code,
                title,
                credits
            FROM COURSE
            WHERE course_id = ?
              AND is_active = 1
            LIMIT 1
            """,
            (course_id,),
        ).fetchone()

        return GPACourse.from_row(row) if row is not None else None

    # --------------------------------------------------------
    # GPA scale queries
    # --------------------------------------------------------

    def list_grade_scales(
        self,
        db: sqlite3.Connection,
        *,
        include_usage: bool = False,
    ) -> list[GPAScale]:

        if include_usage:
            query = """
                SELECT
                    gs.grade_scale_id,
                    gs.letter_grade,
                    gs.min_score,
                    gs.max_score,
                    gs.grade_points,
                    COUNT(ge.gpa_entry_id) AS usage_count

                FROM GPA_SCALE gs

                LEFT JOIN GPA_ENTRY ge
                    ON ge.grade_scale_id = gs.grade_scale_id

                GROUP BY
                    gs.grade_scale_id,
                    gs.letter_grade,
                    gs.min_score,
                    gs.max_score,
                    gs.grade_points

                ORDER BY
                    gs.min_score DESC,
                    gs.letter_grade
            """
        else:
            query = """
                SELECT
                    grade_scale_id,
                    letter_grade,
                    min_score,
                    max_score,
                    grade_points,
                    0 AS usage_count
                FROM GPA_SCALE
                ORDER BY
                    min_score DESC,
                    grade_scale_id
            """

        rows = db.execute(query).fetchall()

        return [GPAScale.from_row(row) for row in rows]

    def get_grade_scale(
        self,
        db: sqlite3.Connection,
        grade_scale_id: int,
    ) -> GPAScale | None:

        row = db.execute(
            """
            SELECT
                grade_scale_id,
                letter_grade,
                min_score,
                max_score,
                grade_points,
                0 AS usage_count
            FROM GPA_SCALE
            WHERE grade_scale_id = ?
            LIMIT 1
            """,
            (grade_scale_id,),
        ).fetchone()

        return GPAScale.from_row(row) if row is not None else None

    def find_grade_scale_for_score(
        self,
        db: sqlite3.Connection,
        numeric_score: float,
    ) -> GPAScale | None:

        row = db.execute(
            """
            SELECT
                grade_scale_id,
                letter_grade,
                min_score,
                max_score,
                grade_points,
                0 AS usage_count
            FROM GPA_SCALE
            WHERE min_score <= ?
              AND max_score >= ?
            ORDER BY min_score DESC
            LIMIT 1
            """,
            (numeric_score, numeric_score),
        ).fetchone()

        return GPAScale.from_row(row) if row is not None else None

    # --------------------------------------------------------
    # Student GPA entry queries
    # --------------------------------------------------------

    def list_student_entries(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> list[GPAEntry]:

        rows = db.execute(
            self.ENTRY_SELECT
            + """
            WHERE ge.student_id = ?
            ORDER BY
                ge.created_at DESC,
                ge.gpa_entry_id DESC
            """,
            (student_id,),
        ).fetchall()

        return [GPAEntry.from_row(row) for row in rows]

    def get_latest_entry(
        self,
        db: sqlite3.Connection,
        student_id: int,
        course_id: int,
        semester_id: int,
    ) -> GPAEntry | None:

        row = db.execute(
            self.ENTRY_SELECT
            + """
            WHERE ge.student_id = ?
              AND ge.course_id = ?
              AND ge.semester_id = ?
            ORDER BY
                ge.created_at DESC,
                ge.gpa_entry_id DESC
            LIMIT 1
            """,
            (student_id, course_id, semester_id),
        ).fetchone()

        return GPAEntry.from_row(row) if row is not None else None

    # --------------------------------------------------------
    # Save or update GPA entry
    # --------------------------------------------------------

    def save_entry(
        self,
        db: sqlite3.Connection,
        entry: GPAEntry,
    ) -> tuple[str, str | None]:
        """
        Atomically validate related records and save the latest entry.

        Returns:
            ("course_missing", None)
            ("semester_missing", None)
            ("scale_missing", None)
            ("saved", course_code)
            ("updated", course_code)
        """

        try:
            db.execute("BEGIN IMMEDIATE")

            course = db.execute(
                """
                SELECT course_id, course_code
                FROM COURSE
                WHERE course_id = ?
                  AND is_active = 1
                LIMIT 1
                """,
                (entry.course_id,),
            ).fetchone()

            if course is None:
                db.rollback()
                return "course_missing", None

            semester = db.execute(
                """
                SELECT 1
                FROM SEMESTER
                WHERE semester_id = ?
                LIMIT 1
                """,
                (entry.semester_id,),
            ).fetchone()

            if semester is None:
                db.rollback()
                return "semester_missing", None

            if entry.input_type == "NUMERIC":
                matching_scale = db.execute(
                    """
                    SELECT grade_scale_id
                    FROM GPA_SCALE
                    WHERE min_score <= ?
                      AND max_score >= ?
                    ORDER BY min_score DESC
                    LIMIT 1
                    """,
                    (entry.numeric_score, entry.numeric_score),
                ).fetchone()

                if matching_scale is None:
                    db.rollback()
                    return "scale_missing", None

                grade_scale_id = int(
                    matching_scale["grade_scale_id"]
                )
            else:
                selected_scale = db.execute(
                    """
                    SELECT grade_scale_id
                    FROM GPA_SCALE
                    WHERE grade_scale_id = ?
                    LIMIT 1
                    """,
                    (entry.grade_scale_id,),
                ).fetchone()

                if selected_scale is None:
                    db.rollback()
                    return "scale_missing", None

                grade_scale_id = int(
                    selected_scale["grade_scale_id"]
                )

            existing = db.execute(
                """
                SELECT gpa_entry_id
                FROM GPA_ENTRY
                WHERE student_id = ?
                  AND course_id = ?
                  AND semester_id = ?
                ORDER BY
                    created_at DESC,
                    gpa_entry_id DESC
                LIMIT 1
                """,
                (
                    entry.student_id,
                    entry.course_id,
                    entry.semester_id,
                ),
            ).fetchone()

            if existing is not None:
                db.execute(
                    """
                    UPDATE GPA_ENTRY
                    SET
                        input_type = ?,
                        numeric_score = ?,
                        grade_scale_id = ?,
                        created_at = ?
                    WHERE gpa_entry_id = ?
                      AND student_id = ?
                    """,
                    (
                        entry.input_type,
                        entry.numeric_score,
                        grade_scale_id,
                        entry.created_at,
                        existing["gpa_entry_id"],
                        entry.student_id,
                    ),
                )

                operation = "updated"

            else:
                db.execute(
                    """
                    INSERT INTO GPA_ENTRY (
                        student_id,
                        course_id,
                        semester_id,
                        input_type,
                        numeric_score,
                        grade_scale_id,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry.student_id,
                        entry.course_id,
                        entry.semester_id,
                        entry.input_type,
                        entry.numeric_score,
                        grade_scale_id,
                        entry.created_at,
                    ),
                )

                operation = "saved"

            db.commit()
            return operation, str(course["course_code"])

        except sqlite3.Error:
            db.rollback()
            raise

    # --------------------------------------------------------
    # Remove GPA entry
    # --------------------------------------------------------

    def remove_entry(
        self,
        db: sqlite3.Connection,
        student_id: int,
        course_id: int,
        semester_id: int,
    ) -> bool:

        try:
            db.execute("BEGIN IMMEDIATE")

            cursor = db.execute(
                """
                DELETE FROM GPA_ENTRY
                WHERE student_id = ?
                  AND course_id = ?
                  AND semester_id = ?
                """,
                (student_id, course_id, semester_id),
            )

            if cursor.rowcount == 0:
                db.rollback()
                return False

            db.commit()
            return True

        except sqlite3.Error:
            db.rollback()
            raise

    # --------------------------------------------------------
    # Administrator: grade scale range helpers
    # --------------------------------------------------------

    def _find_overlap(
        self,
        db: sqlite3.Connection,
        min_score: float,
        max_score: float,
        excluded_id: int | None = None,
    ):

        query = """
            SELECT
                grade_scale_id,
                letter_grade,
                min_score,
                max_score,
                grade_points,
                0 AS usage_count
            FROM GPA_SCALE
            WHERE NOT (
                max_score < ?
                OR min_score > ?
            )
        """

        parameters = [min_score, max_score]

        if excluded_id is not None:
            query += " AND grade_scale_id != ?"
            parameters.append(excluded_id)

        query += " LIMIT 1"

        return db.execute(
            query,
            parameters,
        ).fetchone()

    # --------------------------------------------------------
    # Administrator: create grade scale
    # --------------------------------------------------------

    def create_grade_scale(
        self,
        db: sqlite3.Connection,
        scale: GPAScale,
    ) -> tuple[str, str | None]:

        try:
            db.execute("BEGIN IMMEDIATE")

            overlap = self._find_overlap(
                db,
                scale.min_score,
                scale.max_score,
            )

            if overlap is not None:
                db.rollback()
                return "overlap", str(overlap["letter_grade"])

            db.execute(
                """
                INSERT INTO GPA_SCALE (
                    letter_grade,
                    min_score,
                    max_score,
                    grade_points
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    scale.letter_grade,
                    scale.min_score,
                    scale.max_score,
                    scale.grade_points,
                ),
            )

            db.commit()
            return "created", None

        except sqlite3.Error:
            db.rollback()
            raise

    # --------------------------------------------------------
    # Administrator: update grade scale
    # --------------------------------------------------------

    def update_grade_scale(
        self,
        db: sqlite3.Connection,
        grade_scale_id: int,
        scale: GPAScale,
    ) -> tuple[str, str | None]:

        try:
            db.execute("BEGIN IMMEDIATE")

            existing = db.execute(
                """
                SELECT letter_grade
                FROM GPA_SCALE
                WHERE grade_scale_id = ?
                LIMIT 1
                """,
                (grade_scale_id,),
            ).fetchone()

            if existing is None:
                db.rollback()
                return "not_found", None

            overlap = self._find_overlap(
                db,
                scale.min_score,
                scale.max_score,
                excluded_id=grade_scale_id,
            )

            if overlap is not None:
                db.rollback()
                return "overlap", str(overlap["letter_grade"])

            db.execute(
                """
                UPDATE GPA_SCALE
                SET
                    letter_grade = ?,
                    min_score = ?,
                    max_score = ?,
                    grade_points = ?
                WHERE grade_scale_id = ?
                """,
                (
                    scale.letter_grade,
                    scale.min_score,
                    scale.max_score,
                    scale.grade_points,
                    grade_scale_id,
                ),
            )

            db.commit()
            return "updated", str(existing["letter_grade"])

        except sqlite3.Error:
            db.rollback()
            raise

    # --------------------------------------------------------
    # Administrator: delete grade scale
    # --------------------------------------------------------

    def delete_grade_scale(
        self,
        db: sqlite3.Connection,
        grade_scale_id: int,
    ) -> tuple[str, str | None, int]:

        try:
            db.execute("BEGIN IMMEDIATE")

            grade = db.execute(
                """
                SELECT letter_grade
                FROM GPA_SCALE
                WHERE grade_scale_id = ?
                LIMIT 1
                """,
                (grade_scale_id,),
            ).fetchone()

            if grade is None:
                db.rollback()
                return "not_found", None, 0

            usage_count = int(
                db.execute(
                    """
                    SELECT COUNT(*) AS total
                    FROM GPA_ENTRY
                    WHERE grade_scale_id = ?
                    """,
                    (grade_scale_id,),
                ).fetchone()["total"]
            )

            letter_grade = str(grade["letter_grade"])

            if usage_count > 0:
                db.rollback()
                return "in_use", letter_grade, usage_count

            db.execute(
                """
                DELETE FROM GPA_SCALE
                WHERE grade_scale_id = ?
                """,
                (grade_scale_id,),
            )

            db.commit()
            return "deleted", letter_grade, 0

        except sqlite3.Error:
            db.rollback()
            raise

    # --------------------------------------------------------
    # Administrator: load demonstration scale
    # --------------------------------------------------------

    def load_demo_scale(
        self,
        db: sqlite3.Connection,
    ) -> bool:
        """
        Load the nine demo rows only when GPA_SCALE is empty.

        Returns False without changing existing records when
        the scale table already contains any rows.
        """

        try:
            db.execute("BEGIN IMMEDIATE")

            existing_count = db.execute(
                "SELECT COUNT(*) FROM GPA_SCALE"
            ).fetchone()[0]

            if existing_count > 0:
                db.rollback()
                return False

            db.executemany(
                """
                INSERT INTO GPA_SCALE (
                    letter_grade,
                    min_score,
                    max_score,
                    grade_points
                )
                VALUES (?, ?, ?, ?)
                """,
                self.DEMO_SCALE,
            )

            db.commit()
            return True

        except sqlite3.Error:
            db.rollback()
            raise
