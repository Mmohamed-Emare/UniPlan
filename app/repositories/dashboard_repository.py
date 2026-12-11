import sqlite3
from typing import Any

from app.models.student_dashboard import StudentDashboard


class DashboardRepository:
    """Handles all database queries required by the student dashboard."""

    @staticmethod
    def _one(row: Any) -> dict | None:
        return dict(row) if row is not None else None

    @staticmethod
    def _many(rows: Any) -> list[dict]:
        return [dict(row) for row in rows]

    def get_student_profile(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> dict | None:

        row = db.execute(
            """
            SELECT
                u.user_id,
                u.full_name,
                u.email,
                u.role,
                sp.student_number,
                sp.program,
                sp.academic_level
            FROM USER u
            LEFT JOIN STUDENT_PROFILE sp
                ON sp.user_id = u.user_id
            WHERE u.user_id = ?
            """,
            (student_id,),
        ).fetchone()

        return self._one(row)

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

        return self._one(row)

    def get_latest_plan(
        self,
        db: sqlite3.Connection,
        student_id: int,
        semester_id: int,
    ) -> dict | None:

        row = db.execute(
            """
            SELECT plan_id
            FROM STUDENT_COURSE_PLAN
            WHERE student_id = ?
              AND semester_id = ?
            ORDER BY created_at DESC, plan_id DESC
            LIMIT 1
            """,
            (student_id, semester_id),
        ).fetchone()

        return self._one(row)

    def get_selected_timetable(
        self,
        db: sqlite3.Connection,
        plan_id: int,
    ) -> dict | None:

        row = db.execute(
            """
            SELECT timetable_id, name, generation_mode, generated_at
            FROM TIMETABLE
            WHERE plan_id = ?
              AND is_selected = 1
            ORDER BY generated_at DESC, timetable_id DESC
            LIMIT 1
            """,
            (plan_id,),
        ).fetchone()

        return self._one(row)

    def get_timetable_courses(
        self,
        db: sqlite3.Connection,
        timetable_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                c.course_id,
                c.course_code,
                c.title,
                c.credits,
                GROUP_CONCAT(s.section_code, ', ') AS section_codes
            FROM TIMETABLE_SECTION ts
            JOIN SECTION s
                ON s.section_id = ts.section_id
            JOIN COURSE c
                ON c.course_id = s.course_id
            WHERE ts.timetable_id = ?
            GROUP BY c.course_id, c.course_code, c.title, c.credits
            ORDER BY c.course_code
            """,
            (timetable_id,),
        ).fetchall()

        return self._many(rows)

    def get_timetable_schedule(
        self,
        db: sqlite3.Connection,
        timetable_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                sm.meeting_id,
                sm.day_of_week,
                sm.start_time,
                sm.end_time,
                sm.location,
                c.course_code,
                c.title AS course_title,
                s.section_code,
                cc.component_type,
                cc.component_code
            FROM TIMETABLE_SECTION ts
            JOIN SECTION s
                ON s.section_id = ts.section_id
            JOIN COURSE c
                ON c.course_id = s.course_id
            LEFT JOIN COURSE_COMPONENT cc
                ON cc.component_id = s.component_id
            JOIN SECTION_MEETING sm
                ON sm.section_id = s.section_id
            WHERE ts.timetable_id = ?
            ORDER BY
                CASE UPPER(sm.day_of_week)
                    WHEN 'SUNDAY' THEN 1
                    WHEN 'MONDAY' THEN 2
                    WHEN 'TUESDAY' THEN 3
                    WHEN 'WEDNESDAY' THEN 4
                    WHEN 'THURSDAY' THEN 5
                    WHEN 'FRIDAY' THEN 6
                    WHEN 'SATURDAY' THEN 7
                    ELSE 8
                END,
                sm.start_time,
                c.course_code,
                cc.display_order,
                s.section_code
            """,
            (timetable_id,),
        ).fetchall()

        return self._many(rows)

    def get_plan_courses(
        self,
        db: sqlite3.Connection,
        plan_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                c.course_id,
                c.course_code,
                c.title,
                c.credits,
                GROUP_CONCAT(s.section_code, ', ') AS section_codes
            FROM STUDENT_PLAN_SECTION ps
            JOIN SECTION s
                ON s.section_id = ps.section_id
            JOIN COURSE c
                ON c.course_id = s.course_id
            WHERE ps.plan_id = ?
            GROUP BY c.course_id, c.course_code, c.title, c.credits
            ORDER BY c.course_code
            """,
            (plan_id,),
        ).fetchall()

        return self._many(rows)

    def get_plan_schedule(
        self,
        db: sqlite3.Connection,
        plan_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                sm.meeting_id,
                sm.day_of_week,
                sm.start_time,
                sm.end_time,
                sm.location,
                c.course_code,
                c.title AS course_title,
                s.section_code,
                cc.component_type,
                cc.component_code
            FROM STUDENT_PLAN_SECTION ps
            JOIN SECTION s
                ON s.section_id = ps.section_id
            JOIN COURSE c
                ON c.course_id = s.course_id
            LEFT JOIN COURSE_COMPONENT cc
                ON cc.component_id = s.component_id
            JOIN SECTION_MEETING sm
                ON sm.section_id = s.section_id
            WHERE ps.plan_id = ?
            ORDER BY
                CASE UPPER(sm.day_of_week)
                    WHEN 'SUNDAY' THEN 1
                    WHEN 'MONDAY' THEN 2
                    WHEN 'TUESDAY' THEN 3
                    WHEN 'WEDNESDAY' THEN 4
                    WHEN 'THURSDAY' THEN 5
                    WHEN 'FRIDAY' THEN 6
                    WHEN 'SATURDAY' THEN 7
                    ELSE 8
                END,
                sm.start_time,
                c.course_code,
                cc.display_order,
                s.section_code
            """,
            (plan_id,),
        ).fetchall()

        return self._many(rows)

    def get_upcoming_assignments(
        self,
        db: sqlite3.Connection,
        semester_id: int,
        plan_id: int | None,
        current_timestamp: str,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                a.assignment_id,
                a.title,
                a.description,
                a.due_at,
                c.course_code,
                c.title AS course_title
            FROM ASSIGNMENT a
            JOIN COURSE c
                ON c.course_id = a.course_id
            WHERE a.semester_id = ?
              AND EXISTS (
                  SELECT 1
                  FROM STUDENT_COURSE_PLAN p
                  JOIN STUDENT_PLAN_SECTION ps
                      ON ps.plan_id = p.plan_id
                  JOIN SECTION s
                      ON s.section_id = ps.section_id
                  WHERE p.plan_id = ?
                    AND s.course_id = a.course_id
              )
              AND a.due_at >= ?
            ORDER BY a.due_at ASC
            LIMIT 5
            """,
            (semester_id, plan_id, current_timestamp),
        ).fetchall()

        return self._many(rows)

    def get_task_counts(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> dict:

        row = db.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(
                    CASE
                        WHEN LOWER(status) IN ('completed', 'done')
                        THEN 1
                        ELSE 0
                    END
                ) AS completed,
                SUM(
                    CASE
                        WHEN LOWER(status) NOT IN ('completed', 'done')
                        THEN 1
                        ELSE 0
                    END
                ) AS pending
            FROM PERSONAL_TASK
            WHERE student_id = ?
            """,
            (student_id,),
        ).fetchone()

        return self._one(row) or {
            "total": 0,
            "completed": 0,
            "pending": 0,
        }

    def get_recent_tasks(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                task_id,
                title,
                description,
                due_at,
                priority,
                status,
                estimated_minutes,
                created_at
            FROM PERSONAL_TASK
            WHERE student_id = ?
            ORDER BY
                CASE WHEN due_at IS NULL THEN 1 ELSE 0 END,
                due_at ASC,
                created_at DESC
            LIMIT 5
            """,
            (student_id,),
        ).fetchall()

        return self._many(rows)

    def get_gpa_entries(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                ge.course_id,
                ge.semester_id,
                gs.grade_points,
                c.credits,
                ge.created_at
            FROM GPA_ENTRY ge
            JOIN GPA_SCALE gs
                ON gs.grade_scale_id = ge.grade_scale_id
            JOIN COURSE c
                ON c.course_id = ge.course_id
            WHERE ge.student_id = ?
            ORDER BY ge.created_at DESC
            """,
            (student_id,),
        ).fetchall()

        return self._many(rows)
