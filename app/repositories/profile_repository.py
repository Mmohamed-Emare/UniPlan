import sqlite3

from app.models.student_profile_details import StudentProfileDetails


class ProfileRepository:
    """Handles reading and updating student profile records."""

    def get_student_profile(
        self,
        db: sqlite3.Connection,
        user_id: int,
    ) -> StudentProfileDetails | None:

        row = db.execute(
            """
            SELECT
                u.user_id,
                u.full_name,
                u.email,
                sp.student_number,
                sp.program,
                sp.academic_level
            FROM USER u
            JOIN STUDENT_PROFILE sp
                ON sp.user_id = u.user_id
            WHERE u.user_id = ?
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()

        if row is None:
            return None

        return StudentProfileDetails.from_row(row)

    def email_exists_for_another_user(
        self,
        db: sqlite3.Connection,
        email: str,
        user_id: int,
    ) -> bool:

        row = db.execute(
            """
            SELECT 1
            FROM USER
            WHERE LOWER(email) = LOWER(?)
              AND user_id != ?
            LIMIT 1
            """,
            (email, user_id),
        ).fetchone()

        return row is not None

    def update_student_profile(
        self,
        db: sqlite3.Connection,
        *,
        user_id: int,
        full_name: str,
        email: str,
        program: str,
        academic_level: int,
    ) -> None:
        """Update both profile tables atomically."""

        try:
            db.execute(
                """
                UPDATE USER
                SET full_name = ?, email = ?
                WHERE user_id = ?
                """,
                (full_name, email, user_id),
            )

            db.execute(
                """
                UPDATE STUDENT_PROFILE
                SET program = ?, academic_level = ?
                WHERE user_id = ?
                """,
                (program, academic_level, user_id),
            )

            db.commit()

        except sqlite3.Error:
            db.rollback()
            raise
