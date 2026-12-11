import sqlite3

from app.models.personal_task import (
    PersonalTask,
    TaskCourse,
    TaskCounts,
)


class TaskRepository:
    """
    Handles all persistence operations for personal tasks.

    SQL statements and database transactions belong in this class.
    Business validation is handled by TaskService.
    """

    TASK_SORT_OPTIONS = {
        "due_asc": """
            CASE WHEN pt.due_at IS NULL THEN 1 ELSE 0 END,
            pt.due_at ASC,
            pt.created_at DESC
        """,
        "due_desc": """
            CASE WHEN pt.due_at IS NULL THEN 1 ELSE 0 END,
            pt.due_at DESC,
            pt.created_at DESC
        """,
        "created_desc": """
            pt.created_at DESC
        """,
        "priority_desc": """
            CASE pt.priority
                WHEN 'HIGH' THEN 1
                WHEN 'MEDIUM' THEN 2
                WHEN 'LOW' THEN 3
                ELSE 4
            END,
            CASE WHEN pt.due_at IS NULL THEN 1 ELSE 0 END,
            pt.due_at ASC
        """,
        "title_asc": """
            LOWER(pt.title) ASC
        """,
    }

    TASK_SELECT = """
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
            pt.created_at,
            pt.completed_at,
            c.course_code,
            c.title AS course_title
        FROM PERSONAL_TASK pt
        LEFT JOIN COURSE c
            ON c.course_id = pt.course_id
    """

    # --------------------------------------------------------
    # Authorization-related data lookup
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
    # Course lookups
    # --------------------------------------------------------

    def course_exists(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> bool:

        row = db.execute(
            """
            SELECT 1
            FROM COURSE
            WHERE course_id = ?
            LIMIT 1
            """,
            (course_id,),
        ).fetchone()

        return row is not None

    def get_active_courses(
        self,
        db: sqlite3.Connection,
    ) -> list[TaskCourse]:

        rows = db.execute(
            """
            SELECT
                course_id,
                course_code,
                title
            FROM COURSE
            WHERE is_active = 1
            ORDER BY course_code
            """
        ).fetchall()

        return [TaskCourse.from_row(row) for row in rows]

    def get_edit_courses(
        self,
        db: sqlite3.Connection,
        current_course_id: int | None = None,
    ) -> list[TaskCourse]:
        """
        Return active courses plus the task's current course.

        This preserves the existing behavior when a task is
        associated with a course that is no longer active.
        """

        rows = db.execute(
            """
            SELECT
                course_id,
                course_code,
                title
            FROM COURSE
            WHERE is_active = 1
               OR course_id = ?
            ORDER BY course_code
            """,
            (current_course_id,),
        ).fetchall()

        return [TaskCourse.from_row(row) for row in rows]

    # --------------------------------------------------------
    # Task retrieval
    # --------------------------------------------------------

    def get_owned_task(
        self,
        db: sqlite3.Connection,
        task_id: int,
        student_id: int,
    ) -> PersonalTask | None:

        row = db.execute(
            self.TASK_SELECT
            + """
            WHERE pt.task_id = ?
              AND pt.student_id = ?
            LIMIT 1
            """,
            (task_id, student_id),
        ).fetchone()

        return PersonalTask.from_row(row) if row is not None else None

    def list_tasks(
        self,
        db: sqlite3.Connection,
        student_id: int,
        *,
        search_query: str = "",
        status_filter: str = "",
        priority_filter: str = "",
        course_id: int | None = None,
        sort_by: str = "due_asc",
    ) -> list[PersonalTask]:

        query = self.TASK_SELECT + """
            WHERE pt.student_id = ?
        """

        parameters = [student_id]

        if status_filter:
            query += " AND pt.status = ?"
            parameters.append(status_filter)

        if priority_filter:
            query += " AND pt.priority = ?"
            parameters.append(priority_filter)

        if course_id is not None:
            query += " AND pt.course_id = ?"
            parameters.append(course_id)

        if search_query:
            query += """
                AND (
                    pt.title LIKE ?
                    OR COALESCE(pt.description, '') LIKE ?
                    OR COALESCE(c.course_code, '') LIKE ?
                )
            """

            pattern = f"%{search_query}%"
            parameters.extend([pattern, pattern, pattern])

        # Only repository-defined sorting expressions are allowed.
        order_clause = self.TASK_SORT_OPTIONS.get(
            sort_by,
            self.TASK_SORT_OPTIONS["due_asc"],
        )

        query += " ORDER BY " + order_clause

        rows = db.execute(
            query,
            parameters,
        ).fetchall()

        return [PersonalTask.from_row(row) for row in rows]

    def get_task_counts(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> TaskCounts:

        row = db.execute(
            """
            SELECT
                COUNT(*) AS total,

                COALESCE(
                    SUM(CASE WHEN status = 'TODO' THEN 1 ELSE 0 END),
                    0
                ) AS pending,

                COALESCE(
                    SUM(CASE WHEN status = 'IN_PROGRESS' THEN 1 ELSE 0 END),
                    0
                ) AS in_progress,

                COALESCE(
                    SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END),
                    0
                ) AS completed

            FROM PERSONAL_TASK
            WHERE student_id = ?
            """,
            (student_id,),
        ).fetchone()

        return TaskCounts.from_row(row)

    # --------------------------------------------------------
    # Create
    # --------------------------------------------------------

    def create_task(
        self,
        db: sqlite3.Connection,
        task: PersonalTask,
    ) -> PersonalTask | None:
        """Insert a task and commit the database transaction."""

        try:
            cursor = db.execute(
                """
                INSERT INTO PERSONAL_TASK (
                    student_id,
                    course_id,
                    title,
                    description,
                    due_at,
                    priority,
                    status,
                    estimated_minutes,
                    created_at,
                    completed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task.student_id,
                    task.course_id,
                    task.title,
                    task.description,
                    task.due_at,
                    task.priority,
                    task.status,
                    task.estimated_minutes,
                    task.created_at,
                    task.completed_at,
                ),
            )

            task_id = int(cursor.lastrowid)
            db.commit()

        except sqlite3.Error:
            db.rollback()
            raise

        return self.get_owned_task(
            db,
            task_id,
            task.student_id,
        )

    # --------------------------------------------------------
    # Update task details
    # --------------------------------------------------------

    def update_task(
        self,
        db: sqlite3.Connection,
        task: PersonalTask,
    ) -> PersonalTask | None:

        if task.task_id is None:
            raise ValueError("Cannot update a task without a task_id.")

        try:
            db.execute(
                """
                UPDATE PERSONAL_TASK
                SET
                    course_id = ?,
                    title = ?,
                    description = ?,
                    due_at = ?,
                    priority = ?,
                    status = ?,
                    estimated_minutes = ?,
                    completed_at = ?
                WHERE task_id = ?
                  AND student_id = ?
                """,
                (
                    task.course_id,
                    task.title,
                    task.description,
                    task.due_at,
                    task.priority,
                    task.status,
                    task.estimated_minutes,
                    task.completed_at,
                    task.task_id,
                    task.student_id,
                ),
            )

            db.commit()

        except sqlite3.Error:
            db.rollback()
            raise

        return self.get_owned_task(
            db,
            task.task_id,
            task.student_id,
        )

    # --------------------------------------------------------
    # Update status
    # --------------------------------------------------------

    def update_task_status(
        self,
        db: sqlite3.Connection,
        *,
        task_id: int,
        student_id: int,
        status: str,
        completed_at: str | None,
    ) -> PersonalTask | None:

        try:
            db.execute(
                """
                UPDATE PERSONAL_TASK
                SET
                    status = ?,
                    completed_at = CASE
                        WHEN ? = 'COMPLETED'
                        THEN COALESCE(completed_at, ?)
                        ELSE NULL
                    END
                WHERE task_id = ?
                  AND student_id = ?
                """,
                (
                    status,
                    status,
                    completed_at,
                    task_id,
                    student_id,
                ),
            )

            db.commit()

        except sqlite3.Error:
            db.rollback()
            raise

        return self.get_owned_task(
            db,
            task_id,
            student_id,
        )

    # --------------------------------------------------------
    # Delete
    # --------------------------------------------------------

    def delete_task(
        self,
        db: sqlite3.Connection,
        task_id: int,
        student_id: int,
    ) -> bool:

        try:
            cursor = db.execute(
                """
                DELETE FROM PERSONAL_TASK
                WHERE task_id = ?
                  AND student_id = ?
                """,
                (task_id, student_id),
            )

            deleted = cursor.rowcount > 0
            db.commit()

            return deleted

        except sqlite3.Error:
            db.rollback()
            raise
