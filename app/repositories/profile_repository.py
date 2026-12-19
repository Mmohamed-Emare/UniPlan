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

    def get_study_preferences(self, db, user_id):
        row = db.execute(
            "SELECT * FROM STUDENT_PREFERENCE WHERE student_id = ?",
            (user_id,),
        ).fetchone()

        if row is None:
            return {
                "preferred_study_start": "",
                "preferred_study_end": "",
                "preferred_session_minutes": 50,
                "preferred_break_minutes": 10,
                "max_daily_study_minutes": 240,
                "reminders_enabled": 1,
            }

        return dict(row)

    def save_study_preferences(self, db, user_id, values):
        db.execute(
            """
            INSERT INTO STUDENT_PREFERENCE (
                student_id, preferred_study_start, preferred_study_end,
                preferred_session_minutes, preferred_break_minutes,
                max_daily_study_minutes, reminders_enabled
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                preferred_study_start = excluded.preferred_study_start,
                preferred_study_end = excluded.preferred_study_end,
                preferred_session_minutes = excluded.preferred_session_minutes,
                preferred_break_minutes = excluded.preferred_break_minutes,
                max_daily_study_minutes = excluded.max_daily_study_minutes,
                reminders_enabled = excluded.reminders_enabled,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                user_id,
                values["preferred_study_start"],
                values["preferred_study_end"],
                values["preferred_session_minutes"],
                values["preferred_break_minutes"],
                values["max_daily_study_minutes"],
                values["reminders_enabled"],
            ),
        )
        db.commit()

    def get_available_days(self, db, user_id):
        rows = db.execute(
            """
            SELECT day_of_week FROM STUDENT_AVAILABILITY
            WHERE student_id = ? AND availability_type = 'AVAILABLE'
            ORDER BY day_of_week
            """,
            (user_id,),
        ).fetchall()

        return [row["day_of_week"] for row in rows]

    def save_available_days(self, db, user_id, days, start_time, end_time):
        db.execute(
            "DELETE FROM STUDENT_AVAILABILITY WHERE student_id = ?",
            (user_id,),
        )

        for day in days:
            db.execute(
                """
                INSERT INTO STUDENT_AVAILABILITY
                    (student_id, day_of_week, start_time, end_time)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, day, start_time, end_time),
            )

        db.commit()

    def get_availability_period(self, db, user_id):
        row = db.execute(
            """
            SELECT start_time, end_time
            FROM STUDENT_AVAILABILITY
            WHERE student_id = ? AND availability_type = 'AVAILABLE'
            ORDER BY availability_id
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()

        if row is None:
            return {"availability_start": "", "availability_end": ""}

        return {
            "availability_start": row["start_time"],
            "availability_end": row["end_time"],
        }

    def list_selected_course_profiles(self, db, user_id):
        rows = db.execute(
            """
            SELECT DISTINCT c.course_id, c.course_code, c.title,
                   cp.perceived_difficulty, cp.self_rated_strength
            FROM STUDENT_COURSE_PLAN p
            JOIN SEMESTER sem ON sem.semester_id = p.semester_id
            JOIN STUDENT_PLAN_SECTION ps ON ps.plan_id = p.plan_id
            JOIN SECTION s ON s.section_id = ps.section_id
            JOIN COURSE c ON c.course_id = s.course_id
            LEFT JOIN STUDENT_COURSE_PROFILE cp
                ON cp.student_id = p.student_id
                AND cp.course_id = c.course_id
            WHERE p.student_id = ? AND sem.is_current = 1
            ORDER BY c.course_code
            """,
            (user_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    def save_course_profiles(self, db, user_id, profiles):
        for course_id, difficulty, strength in profiles:
            db.execute(
                """
                INSERT INTO STUDENT_COURSE_PROFILE
                    (student_id, course_id, perceived_difficulty,
                     self_rated_strength)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(student_id, course_id) DO UPDATE SET
                    perceived_difficulty = excluded.perceived_difficulty,
                    self_rated_strength = excluded.self_rated_strength,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (user_id, course_id, difficulty, strength),
            )
        db.commit()
