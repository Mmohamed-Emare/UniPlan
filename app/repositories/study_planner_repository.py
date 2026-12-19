import sqlite3


class StudyPlannerRepository:
    """
    Handles all database operations for study plans and sessions.

    SQL and transaction management belong here.
    Business validation and scheduling rules belong in StudyPlannerService.
    """

    PLAN_SELECT = """
        SELECT
            sp.plan_id,
            sp.student_id,
            sp.semester_id,
            sp.title,
            sp.start_date,
            sp.end_date,
            sp.status,
            sp.created_at,
            COUNT(ss.session_id) AS total_sessions,
            COALESCE(
                SUM(CASE WHEN ss.status = 'COMPLETED' THEN 1 ELSE 0 END),
                0
            ) AS completed_sessions,
            COALESCE(
                SUM(CASE WHEN ss.status = 'MISSED' THEN 1 ELSE 0 END),
                0
            ) AS missed_sessions
        FROM STUDY_PLAN sp
        LEFT JOIN STUDY_SESSION ss
            ON ss.plan_id = sp.plan_id
    """

    SESSION_SELECT = """
        SELECT
            ss.session_id,
            ss.plan_id,
            ss.course_id,
            ss.task_id,
            ss.title,
            ss.scheduled_start,
            ss.scheduled_end,
            ss.actual_start,
            ss.actual_end,
            ss.status,
            ss.notes,
            ss.created_at,
            sp.student_id,
            sp.title AS plan_title,
            c.course_code,
            c.title AS course_title,
            pt.title AS task_title
        FROM STUDY_SESSION ss
        JOIN STUDY_PLAN sp
            ON sp.plan_id = ss.plan_id
        LEFT JOIN COURSE c
            ON c.course_id = ss.course_id
        LEFT JOIN PERSONAL_TASK pt
            ON pt.task_id = ss.task_id
    """

    # --------------------------------------------------------
    # Student authorization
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
    # Plans
    # --------------------------------------------------------

    def list_plans(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> list[dict]:

        rows = db.execute(
            self.PLAN_SELECT
            + """
            WHERE sp.student_id = ?
            GROUP BY sp.plan_id
            ORDER BY
                CASE sp.status WHEN 'ACTIVE' THEN 0 ELSE 1 END,
                sp.created_at DESC
            """,
            (student_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    def get_owned_plan(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        student_id: int,
    ) -> dict | None:

        row = db.execute(
            self.PLAN_SELECT
            + """
            WHERE sp.plan_id = ?
              AND sp.student_id = ?
            GROUP BY sp.plan_id
            LIMIT 1
            """,
            (plan_id, student_id),
        ).fetchone()

        return dict(row) if row is not None else None

    def create_plan(
        self,
        db: sqlite3.Connection,
        *,
        student_id: int,
        title: str,
        start_date: str,
        end_date: str,
        created_at: str,
    ) -> int:

        try:
            cursor = db.execute(
                """
                INSERT INTO STUDY_PLAN (
                    student_id,
                    semester_id,
                    title,
                    start_date,
                    end_date,
                    status,
                    created_at
                )
                VALUES (?, NULL, ?, ?, ?, 'ACTIVE', ?)
                """,
                (
                    student_id,
                    title,
                    start_date,
                    end_date,
                    created_at,
                ),
            )

            plan_id = int(cursor.lastrowid)
            db.commit()
            return plan_id

        except sqlite3.Error:
            db.rollback()
            raise

    def create_plan_with_sessions(
        self,
        db: sqlite3.Connection,
        *,
        student_id: int,
        title: str,
        start_date: str,
        end_date: str,
        created_at: str,
        sessions: list[dict],
    ) -> int:
        """
        Create an accepted plan and all its generated sessions atomically.

        Either the plan and all sessions are committed, or none are.
        """

        try:
            cursor = db.execute(
                """
                INSERT INTO STUDY_PLAN (
                    student_id,
                    semester_id,
                    title,
                    start_date,
                    end_date,
                    status,
                    created_at
                )
                VALUES (?, NULL, ?, ?, ?, 'ACTIVE', ?)
                """,
                (
                    student_id,
                    title,
                    start_date,
                    end_date,
                    created_at,
                ),
            )

            plan_id = int(cursor.lastrowid)

            for session in sessions:
                db.execute(
                    """
                    INSERT INTO STUDY_SESSION (
                        plan_id,
                        course_id,
                        task_id,
                        title,
                        scheduled_start,
                        scheduled_end,
                        actual_start,
                        actual_end,
                        status,
                        notes,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, 'PLANNED', ?, ?)
                    """,
                    (
                        plan_id,
                        session.get("course_id"),
                        session.get("task_id"),
                        session["title"],
                        session["scheduled_start"],
                        session["scheduled_end"],
                        session.get("notes"),
                        created_at,
                    ),
                )

            db.commit()
            return plan_id

        except sqlite3.Error:
            db.rollback()
            raise

    def archive_plan(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        student_id: int,
    ) -> bool:

        try:
            cursor = db.execute(
                """
                UPDATE STUDY_PLAN
                SET status = 'ARCHIVED'
                WHERE plan_id = ?
                  AND student_id = ?
                  AND status = 'ACTIVE'
                """,
                (plan_id, student_id),
            )

            db.commit()
            return cursor.rowcount > 0

        except sqlite3.Error:
            db.rollback()
            raise

    # --------------------------------------------------------
    # Study session retrieval
    # --------------------------------------------------------

    def list_sessions(
        self,
        db: sqlite3.Connection,
        student_id: int,
        *,
        plan_id: int | None = None,
    ) -> list[dict]:

        query = self.SESSION_SELECT + """
            WHERE sp.student_id = ?
        """
        parameters = [student_id]

        if plan_id is not None:
            query += " AND sp.plan_id = ?"
            parameters.append(plan_id)

        query += """
            ORDER BY
                ss.scheduled_start ASC,
                ss.session_id ASC
        """

        rows = db.execute(
            query,
            parameters,
        ).fetchall()

        return [dict(row) for row in rows]

    def get_owned_session(
        self,
        db: sqlite3.Connection,
        session_id: int,
        student_id: int,
    ) -> dict | None:

        row = db.execute(
            self.SESSION_SELECT
            + """
            WHERE ss.session_id = ?
              AND sp.student_id = ?
            LIMIT 1
            """,
            (session_id, student_id),
        ).fetchone()

        return dict(row) if row is not None else None

    # --------------------------------------------------------
    # Student tasks and courses
    # --------------------------------------------------------

    def list_open_tasks(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                pt.task_id,
                pt.student_id,
                pt.course_id,
                pt.title,
                pt.description,
                pt.due_at,
                pt.priority,
                pt.status,
                pt.estimated_minutes,
                c.course_code,
                c.title AS course_title
            FROM PERSONAL_TASK pt
            LEFT JOIN COURSE c
                ON c.course_id = pt.course_id
            WHERE pt.student_id = ?
              AND pt.status IN ('TODO', 'IN_PROGRESS')
            ORDER BY
                CASE pt.priority
                    WHEN 'HIGH' THEN 1
                    WHEN 'MEDIUM' THEN 2
                    WHEN 'LOW' THEN 3
                    ELSE 4
                END,
                CASE WHEN pt.due_at IS NULL THEN 1 ELSE 0 END,
                pt.due_at ASC,
                pt.created_at ASC
            """,
            (student_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    def get_owned_task(
        self,
        db: sqlite3.Connection,
        task_id: int,
        student_id: int,
    ) -> dict | None:

        row = db.execute(
            """
            SELECT
                task_id,
                student_id,
                course_id,
                title,
                due_at,
                priority,
                status,
                estimated_minutes
            FROM PERSONAL_TASK
            WHERE task_id = ?
              AND student_id = ?
            LIMIT 1
            """,
            (task_id, student_id),
        ).fetchone()

        return dict(row) if row is not None else None

    def get_active_course(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> dict | None:

        row = db.execute(
            """
            SELECT course_id, course_code, title
            FROM COURSE
            WHERE course_id = ?
              AND is_active = 1
            LIMIT 1
            """,
            (course_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    # --------------------------------------------------------
    # Timetable constraints
    # --------------------------------------------------------

    def list_selected_timetable_meetings(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> list[dict]:
        """
        Return recurring class meetings from the student's selected timetable.
        """

        rows = db.execute(
            """
            SELECT
                sm.day_of_week,
                sm.start_time,
                sm.end_time,
                c.course_code,
                c.title AS course_title
            FROM TIMETABLE t
            JOIN STUDENT_COURSE_PLAN scp
                ON scp.plan_id = t.plan_id
            JOIN TIMETABLE_SECTION ts
                ON ts.timetable_id = t.timetable_id
            JOIN SECTION s
                ON s.section_id = ts.section_id
            JOIN SECTION_MEETING sm
                ON sm.section_id = s.section_id
            JOIN COURSE c
                ON c.course_id = s.course_id
            WHERE scp.student_id = ?
              AND t.is_selected = 1
            ORDER BY
                sm.day_of_week,
                sm.start_time
            """,
            (student_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    def list_busy_sessions(
        self,
        db: sqlite3.Connection,
        student_id: int,
        *,
        exclude_session_id: int | None = None,
    ) -> list[dict]:
        """
        Return sessions that currently reserve time.

        Completed, missed, and skipped sessions do not block new planning.
        """

        query = """
            SELECT
                ss.session_id,
                ss.scheduled_start,
                ss.scheduled_end,
                ss.status
            FROM STUDY_SESSION ss
            JOIN STUDY_PLAN sp
                ON sp.plan_id = ss.plan_id
            WHERE sp.student_id = ?
              AND sp.status = 'ACTIVE'
              AND ss.status IN ('PLANNED', 'IN_PROGRESS')
        """

        parameters = [student_id]

        if exclude_session_id is not None:
            query += " AND ss.session_id <> ?"
            parameters.append(exclude_session_id)

        query += " ORDER BY ss.scheduled_start"

        rows = db.execute(
            query,
            parameters,
        ).fetchall()

        return [dict(row) for row in rows]

    # --------------------------------------------------------
    # Create a manual session
    # --------------------------------------------------------

    def create_session(
        self,
        db: sqlite3.Connection,
        *,
        plan_id: int,
        course_id: int | None,
        task_id: int | None,
        title: str,
        scheduled_start: str,
        scheduled_end: str,
        notes: str | None,
        created_at: str,
    ) -> int:

        try:
            cursor = db.execute(
                """
                INSERT INTO STUDY_SESSION (
                    plan_id,
                    course_id,
                    task_id,
                    title,
                    scheduled_start,
                    scheduled_end,
                    actual_start,
                    actual_end,
                    status,
                    notes,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, 'PLANNED', ?, ?)
                """,
                (
                    plan_id,
                    course_id,
                    task_id,
                    title,
                    scheduled_start,
                    scheduled_end,
                    notes,
                    created_at,
                ),
            )

            session_id = int(cursor.lastrowid)
            db.commit()
            return session_id

        except sqlite3.Error:
            db.rollback()
            raise

    # --------------------------------------------------------
    # Update a session
    # --------------------------------------------------------

    def update_session(
        self,
        db: sqlite3.Connection,
        *,
        session_id: int,
        student_id: int,
        course_id: int | None,
        task_id: int | None,
        title: str,
        scheduled_start: str,
        scheduled_end: str,
        notes: str | None,
    ) -> bool:

        try:
            cursor = db.execute(
                """
                UPDATE STUDY_SESSION
                SET
                    course_id = ?,
                    task_id = ?,
                    title = ?,
                    scheduled_start = ?,
                    scheduled_end = ?,
                    notes = ?
                WHERE session_id = ?
                  AND plan_id IN (
                      SELECT plan_id
                      FROM STUDY_PLAN
                      WHERE student_id = ?
                        AND status = 'ACTIVE'
                  )
                  AND status IN ('PLANNED', 'IN_PROGRESS')
                """,
                (
                    course_id,
                    task_id,
                    title,
                    scheduled_start,
                    scheduled_end,
                    notes,
                    session_id,
                    student_id,
                ),
            )

            db.commit()
            return cursor.rowcount > 0

        except sqlite3.Error:
            db.rollback()
            raise

    # --------------------------------------------------------
    # Session status and progress
    # --------------------------------------------------------

    def update_session_status(
        self,
        db: sqlite3.Connection,
        *,
        session_id: int,
        student_id: int,
        status: str,
        actual_start: str | None,
        actual_end: str | None,
        notes: str | None,
    ) -> bool:

        try:
            cursor = db.execute(
                """
                UPDATE STUDY_SESSION
                SET
                    status = ?,
                    actual_start = ?,
                    actual_end = ?,
                    notes = ?
                WHERE session_id = ?
                  AND plan_id IN (
                      SELECT plan_id
                      FROM STUDY_PLAN
                      WHERE student_id = ?
                        AND status = 'ACTIVE'
                  )
                """,
                (
                    status,
                    actual_start,
                    actual_end,
                    notes,
                    session_id,
                    student_id,
                ),
            )

            db.commit()
            return cursor.rowcount > 0

        except sqlite3.Error:
            db.rollback()
            raise

    # --------------------------------------------------------
    # Delete a planned session
    # --------------------------------------------------------

    def delete_session(
        self,
        db: sqlite3.Connection,
        session_id: int,
        student_id: int,
    ) -> bool:

        try:
            cursor = db.execute(
                """
                DELETE FROM STUDY_SESSION
                WHERE session_id = ?
                  AND status IN ('PLANNED', 'IN_PROGRESS')
                  AND plan_id IN (
                      SELECT plan_id
                      FROM STUDY_PLAN
                      WHERE student_id = ?
                        AND status = 'ACTIVE'
                  )
                """,
                (session_id, student_id),
            )

            db.commit()
            return cursor.rowcount > 0

        except sqlite3.Error:
            db.rollback()
            raise

    def get_student_preferences(self, db, student_id):
        row = db.execute(
            """
            SELECT preferred_study_start, preferred_study_end,
                   preferred_session_minutes, preferred_break_minutes,
                   max_daily_study_minutes
            FROM STUDENT_PREFERENCE
            WHERE student_id = ?
            """,
            (student_id,),
        ).fetchone()

        if row is None:
            return {
                "preferred_study_start": None,
                "preferred_study_end": None,
                "preferred_session_minutes": 50,
                "preferred_break_minutes": 10,
                "max_daily_study_minutes": 240,
            }

        return dict(row)

    def list_student_availability(self, db, student_id):
        rows = db.execute(
            """
            SELECT day_of_week, start_time, end_time, availability_type
            FROM STUDENT_AVAILABILITY
            WHERE student_id = ?
            ORDER BY day_of_week, start_time
            """,
            (student_id,),
        ).fetchall()

        return [dict(row) for row in rows]
