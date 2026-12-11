from contextlib import contextmanager
import sqlite3
from typing import Iterator

from app.models.assignment import (
    AdminStaffAssignment,
    AssignmentRow,
    AssignmentSubmission,
    AssignedSection,
    CourseOption,
    SectionOption,
    SemesterOption,
    StaffOption,
    SubmissionDownload,
)


class AssignmentRepository:
    """Owns Assignment SQL queries and database transactions."""

    @contextmanager
    def transaction(
        self,
        db: sqlite3.Connection,
    ) -> Iterator[None]:
        started_transaction = not db.in_transaction

        if started_transaction:
            db.execute("BEGIN IMMEDIATE")

        try:
            yield
        except Exception:
            if started_transaction:
                db.rollback()
            raise
        else:
            if started_transaction:
                db.commit()

    # --------------------------------------------------------
    # Student workspace
    # --------------------------------------------------------

    def list_student_assignments(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> list[AssignmentRow]:

        rows = db.execute(
            """
            SELECT DISTINCT
                a.assignment_id,
                a.course_id,
                a.semester_id,
                a.title,
                a.description,
                a.due_at,
                a.allowed_extensions,
                a.max_file_size_mb,
                c.course_code,
                c.title AS course_title,
                sem.name AS semester_name,

                (
                    SELECT COUNT(*)
                    FROM ASSIGNMENT_SUBMISSION sub
                    WHERE sub.assignment_id = a.assignment_id
                      AND sub.student_id = ?
                ) AS submission_count,

                (
                    SELECT MAX(sub.version_number)
                    FROM ASSIGNMENT_SUBMISSION sub
                    WHERE sub.assignment_id = a.assignment_id
                      AND sub.student_id = ?
                ) AS latest_version

            FROM ASSIGNMENT a

            JOIN COURSE c
                ON c.course_id = a.course_id

            JOIN SEMESTER sem
                ON sem.semester_id = a.semester_id

            JOIN STUDENT_COURSE_PLAN p
                ON p.semester_id = a.semester_id
               AND p.student_id = ?

            JOIN STUDENT_PLAN_SECTION ps
                ON ps.plan_id = p.plan_id

            JOIN SECTION s
                ON s.section_id = ps.section_id
               AND s.course_id = a.course_id
               AND s.semester_id = a.semester_id

            ORDER BY a.due_at ASC, c.course_code, a.title
            """,
            (student_id, student_id, student_id),
        ).fetchall()

        return [AssignmentRow.from_row(row) for row in rows]

    def get_student_assignment(
        self,
        db: sqlite3.Connection,
        student_id: int,
        assignment_id: int,
    ) -> AssignmentRow | None:

        row = db.execute(
            """
            SELECT
                a.assignment_id,
                a.course_id,
                a.semester_id,
                a.title,
                a.description,
                a.due_at,
                a.allowed_extensions,
                a.max_file_size_mb,
                c.course_code,
                c.title AS course_title,
                sem.name AS semester_name

            FROM ASSIGNMENT a

            JOIN COURSE c
                ON c.course_id = a.course_id

            JOIN SEMESTER sem
                ON sem.semester_id = a.semester_id

            WHERE a.assignment_id = ?

              AND EXISTS (
                  SELECT 1
                  FROM STUDENT_COURSE_PLAN p

                  JOIN STUDENT_PLAN_SECTION ps
                      ON ps.plan_id = p.plan_id

                  JOIN SECTION s
                      ON s.section_id = ps.section_id

                  WHERE p.student_id = ?
                    AND p.semester_id = a.semester_id
                    AND s.course_id = a.course_id
                    AND s.semester_id = a.semester_id
              )

            LIMIT 1
            """,
            (assignment_id, student_id),
        ).fetchone()

        return AssignmentRow.from_row(row) if row is not None else None

    def list_student_submissions(
        self,
        db: sqlite3.Connection,
        assignment_id: int,
        student_id: int,
    ) -> list[AssignmentSubmission]:

        rows = db.execute(
            """
            SELECT
                submission_id,
                version_number,
                original_file_name,
                file_extension,
                file_size_bytes,
                receipt_code,
                submitted_at

            FROM ASSIGNMENT_SUBMISSION

            WHERE assignment_id = ?
              AND student_id = ?

            ORDER BY version_number DESC
            """,
            (assignment_id, student_id),
        ).fetchall()

        return [
            AssignmentSubmission.from_row(row)
            for row in rows
        ]

    def get_latest_submission_version(
        self,
        db: sqlite3.Connection,
        assignment_id: int,
        student_id: int,
    ) -> int:

        row = db.execute(
            """
            SELECT COALESCE(MAX(version_number), 0) AS latest_version
            FROM ASSIGNMENT_SUBMISSION
            WHERE assignment_id = ?
              AND student_id = ?
            """,
            (assignment_id, student_id),
        ).fetchone()

        return int(row["latest_version"])

    def insert_submission(
        self,
        db: sqlite3.Connection,
        assignment_id: int,
        student_id: int,
        version_number: int,
        original_file_name: str,
        stored_file_name: str,
        file_extension: str,
        file_size_bytes: int,
        receipt_code: str,
        submitted_at: str,
    ) -> None:

        db.execute(
            """
            INSERT INTO ASSIGNMENT_SUBMISSION (
                assignment_id,
                student_id,
                version_number,
                original_file_name,
                stored_file_path,
                file_extension,
                file_size_bytes,
                receipt_code,
                submitted_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                assignment_id,
                student_id,
                version_number,
                original_file_name,
                stored_file_name,
                file_extension,
                file_size_bytes,
                receipt_code,
                submitted_at,
            ),
        )

    # --------------------------------------------------------
    # Staff workspace
    # --------------------------------------------------------

    def list_staff_sections(
        self,
        db: sqlite3.Connection,
        user_id: int,
    ) -> list[AssignedSection]:

        rows = db.execute(
            """
            SELECT
                s.section_id,
                s.section_code,
                s.semester_id,
                s.course_id,
                a.staff_role,
                a.is_primary,
                c.course_code,
                c.title AS course_title,
                sem.name AS semester_name

            FROM SECTION_STAFF_ASSIGNMENT a

            JOIN SECTION s
                ON s.section_id = a.section_id

            JOIN COURSE c
                ON c.course_id = s.course_id

            JOIN SEMESTER sem
                ON sem.semester_id = s.semester_id

            WHERE a.user_id = ?

            ORDER BY sem.start_date DESC, c.course_code, s.section_code
            """,
            (user_id,),
        ).fetchall()

        return [AssignedSection.from_row(row) for row in rows]

    def list_staff_assignments(
        self,
        db: sqlite3.Connection,
        user_id: int,
    ) -> list[AssignmentRow]:

        rows = db.execute(
            """
            SELECT DISTINCT
                a.assignment_id,
                a.course_id,
                a.semester_id,
                a.title,
                a.description,
                a.due_at,
                a.allowed_extensions,
                a.max_file_size_mb,
                c.course_code,
                c.title AS course_title,
                sem.name AS semester_name,

                (
                    SELECT COUNT(*)
                    FROM ASSIGNMENT_SUBMISSION sub
                    WHERE sub.assignment_id = a.assignment_id
                ) AS submission_count

            FROM ASSIGNMENT a

            JOIN COURSE c
                ON c.course_id = a.course_id

            JOIN SEMESTER sem
                ON sem.semester_id = a.semester_id

            WHERE EXISTS (
                SELECT 1
                FROM SECTION_STAFF_ASSIGNMENT ssa

                JOIN SECTION s
                    ON s.section_id = ssa.section_id

                WHERE ssa.user_id = ?
                  AND s.course_id = a.course_id
                  AND s.semester_id = a.semester_id
            )

            ORDER BY a.due_at DESC, c.course_code
            """,
            (user_id,),
        ).fetchall()

        return [AssignmentRow.from_row(row) for row in rows]

    def staff_can_manage_course(
        self,
        db: sqlite3.Connection,
        user_id: int,
        course_id: int,
        semester_id: int,
    ) -> bool:

        row = db.execute(
            """
            SELECT 1
            FROM SECTION_STAFF_ASSIGNMENT a

            JOIN SECTION s
                ON s.section_id = a.section_id

            WHERE a.user_id = ?
              AND s.course_id = ?
              AND s.semester_id = ?

            LIMIT 1
            """,
            (user_id, course_id, semester_id),
        ).fetchone()

        return row is not None

    def create_assignment(
        self,
        db: sqlite3.Connection,
        course_id: int,
        semester_id: int,
        created_by_user_id: int,
        title: str,
        description: str | None,
        due_at: str,
        allowed_extensions: str,
        max_file_size_mb: int,
        created_at: str,
    ) -> int:

        cursor = db.execute(
            """
            INSERT INTO ASSIGNMENT (
                course_id,
                semester_id,
                created_by_user_id,
                title,
                description,
                due_at,
                allowed_extensions,
                max_file_size_mb,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                course_id,
                semester_id,
                created_by_user_id,
                title,
                description,
                due_at,
                allowed_extensions,
                max_file_size_mb,
                created_at,
            ),
        )

        return int(cursor.lastrowid)

    def get_staff_assignment(
        self,
        db: sqlite3.Connection,
        user_id: int,
        assignment_id: int,
    ) -> AssignmentRow | None:

        row = db.execute(
            """
            SELECT
                a.assignment_id,
                a.course_id,
                a.semester_id,
                a.title,
                a.description,
                a.due_at,
                a.allowed_extensions,
                a.max_file_size_mb,
                c.course_code,
                c.title AS course_title,
                sem.name AS semester_name

            FROM ASSIGNMENT a

            JOIN COURSE c
                ON c.course_id = a.course_id

            JOIN SEMESTER sem
                ON sem.semester_id = a.semester_id

            WHERE a.assignment_id = ?

              AND EXISTS (
                  SELECT 1
                  FROM SECTION_STAFF_ASSIGNMENT ssa

                  JOIN SECTION s
                      ON s.section_id = ssa.section_id

                  WHERE ssa.user_id = ?
                    AND s.course_id = a.course_id
                    AND s.semester_id = a.semester_id
              )

            LIMIT 1
            """,
            (assignment_id, user_id),
        ).fetchone()

        return AssignmentRow.from_row(row) if row is not None else None

    def list_staff_assignment_submissions(
        self,
        db: sqlite3.Connection,
        assignment_id: int,
    ) -> list[AssignmentSubmission]:

        rows = db.execute(
            """
            SELECT
                sub.submission_id,
                sub.version_number,
                sub.original_file_name,
                sub.file_extension,
                sub.file_size_bytes,
                sub.receipt_code,
                sub.submitted_at,
                u.full_name,
                sp.student_number

            FROM ASSIGNMENT_SUBMISSION sub

            JOIN USER u
                ON u.user_id = sub.student_id

            JOIN STUDENT_PROFILE sp
                ON sp.user_id = sub.student_id

            WHERE sub.assignment_id = ?

            ORDER BY u.full_name, sub.student_id, sub.version_number DESC
            """,
            (assignment_id,),
        ).fetchall()

        return [
            AssignmentSubmission.from_row(row)
            for row in rows
        ]

    def get_staff_submission_download(
        self,
        db: sqlite3.Connection,
        user_id: int,
        submission_id: int,
    ) -> SubmissionDownload | None:

        row = db.execute(
            """
            SELECT
                sub.stored_file_path,
                sub.original_file_name

            FROM ASSIGNMENT_SUBMISSION sub

            JOIN ASSIGNMENT a
                ON a.assignment_id = sub.assignment_id

            WHERE sub.submission_id = ?

              AND EXISTS (
                  SELECT 1
                  FROM SECTION_STAFF_ASSIGNMENT ssa

                  JOIN SECTION s
                      ON s.section_id = ssa.section_id

                  WHERE ssa.user_id = ?
                    AND s.course_id = a.course_id
                    AND s.semester_id = a.semester_id
              )

            LIMIT 1
            """,
            (submission_id, user_id),
        ).fetchone()

        if row is None:
            return None

        return SubmissionDownload(
            stored_file_path=str(row["stored_file_path"]),
            original_file_name=str(row["original_file_name"]),
        )

    # --------------------------------------------------------
    # Admin: staff assignment management
    # --------------------------------------------------------

    def list_semesters(
        self,
        db: sqlite3.Connection,
    ) -> list[SemesterOption]:

        rows = db.execute(
            """
            SELECT semester_id, code, name, is_current
            FROM SEMESTER
            ORDER BY start_date DESC
            """
        ).fetchall()

        return [SemesterOption.from_row(row) for row in rows]

    def get_current_semester_id(
        self,
        db: sqlite3.Connection,
    ) -> int | None:

        row = db.execute(
            """
            SELECT semester_id
            FROM SEMESTER
            WHERE is_current = 1
            LIMIT 1
            """
        ).fetchone()

        return int(row["semester_id"]) if row is not None else None

    def list_active_courses_for_semester(
        self,
        db: sqlite3.Connection,
        semester_id: int,
    ) -> list[CourseOption]:

        rows = db.execute(
            """
            SELECT DISTINCT
                c.course_id,
                c.course_code,
                c.title

            FROM COURSE c

            JOIN SECTION s
                ON s.course_id = c.course_id

            WHERE s.semester_id = ?
              AND s.is_active = 1
              AND c.is_active = 1

            ORDER BY c.course_code
            """,
            (semester_id,),
        ).fetchall()

        return [CourseOption.from_row(row) for row in rows]

    def list_active_sections_for_course(
        self,
        db: sqlite3.Connection,
        semester_id: int,
        course_id: int,
    ) -> list[SectionOption]:

        rows = db.execute(
            """
            SELECT
                section_id,
                section_code,
                capacity,
                enrolled_count

            FROM SECTION

            WHERE semester_id = ?
              AND course_id = ?
              AND is_active = 1

            ORDER BY section_code
            """,
            (semester_id, course_id),
        ).fetchall()

        return [SectionOption.from_row(row) for row in rows]

    def list_active_staff_users(
        self,
        db: sqlite3.Connection,
    ) -> list[StaffOption]:

        rows = db.execute(
            """
            SELECT
                user_id,
                full_name,
                email,
                role

            FROM USER

            WHERE role IN ('TA', 'INSTRUCTOR')
              AND is_active = 1

            ORDER BY role, full_name
            """
        ).fetchall()

        return [StaffOption.from_row(row) for row in rows]

    def list_admin_staff_assignments(
        self,
        db: sqlite3.Connection,
        semester_id: int | None,
        course_id: int | None,
        role_filter: str,
    ) -> list[AdminStaffAssignment]:

        conditions = []
        parameters = []

        if semester_id is not None:
            conditions.append("sem.semester_id = ?")
            parameters.append(semester_id)

        if course_id is not None:
            conditions.append("c.course_id = ?")
            parameters.append(course_id)

        if role_filter != "ALL":
            conditions.append("a.staff_role = ?")
            parameters.append(role_filter)

        where_clause = (
            "WHERE " + " AND ".join(conditions)
            if conditions
            else ""
        )

        rows = db.execute(
            f"""
            SELECT
                a.assignment_id,
                a.section_id,
                a.user_id,
                a.staff_role,
                a.is_primary,

                u.full_name AS staff_name,
                u.email AS staff_email,
                u.is_active AS staff_is_active,

                s.section_code,
                s.is_active AS section_is_active,

                c.course_code,
                c.title AS course_title,

                sem.name AS semester_name,
                sem.semester_id,
                c.course_id

            FROM SECTION_STAFF_ASSIGNMENT a

            JOIN USER u
                ON u.user_id = a.user_id

            JOIN SECTION s
                ON s.section_id = a.section_id

            JOIN COURSE c
                ON c.course_id = s.course_id

            JOIN SEMESTER sem
                ON sem.semester_id = s.semester_id

            {where_clause}

            ORDER BY
                sem.start_date DESC,
                c.course_code,
                s.section_code,
                CASE a.staff_role
                    WHEN 'INSTRUCTOR' THEN 1
                    WHEN 'TA' THEN 2
                    ELSE 3
                END,
                u.full_name

            LIMIT 300
            """,
            parameters,
        ).fetchall()

        return [
            AdminStaffAssignment.from_row(row)
            for row in rows
        ]

    def count_admin_staff_assignments(
        self,
        db: sqlite3.Connection,
    ) -> int:

        row = db.execute(
            """
            SELECT COUNT(*) AS total
            FROM SECTION_STAFF_ASSIGNMENT
            """
        ).fetchone()

        return int(row["total"])

    def get_admin_section(
        self,
        db: sqlite3.Connection,
        section_id: int,
    ):
        return db.execute(
            """
            SELECT
                section_id,
                course_id,
                semester_id,
                is_active

            FROM SECTION

            WHERE section_id = ?
            """,
            (section_id,),
        ).fetchone()

    def get_admin_staff_user(
        self,
        db: sqlite3.Connection,
        user_id: int,
    ):
        return db.execute(
            """
            SELECT
                user_id,
                full_name,
                role,
                is_active

            FROM USER

            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

    def staff_assignment_exists(
        self,
        db: sqlite3.Connection,
        section_id: int,
        user_id: int,
        staff_role: str,
    ) -> bool:

        row = db.execute(
            """
            SELECT assignment_id
            FROM SECTION_STAFF_ASSIGNMENT

            WHERE section_id = ?
              AND user_id = ?
              AND staff_role = ?
            """,
            (section_id, user_id, staff_role),
        ).fetchone()

        return row is not None

    def primary_instructor_exists(
        self,
        db: sqlite3.Connection,
        section_id: int,
    ) -> bool:

        row = db.execute(
            """
            SELECT assignment_id
            FROM SECTION_STAFF_ASSIGNMENT

            WHERE section_id = ?
              AND staff_role = 'INSTRUCTOR'
              AND is_primary = 1
            """,
            (section_id,),
        ).fetchone()

        return row is not None

    def insert_staff_assignment(
        self,
        db: sqlite3.Connection,
        section_id: int,
        user_id: int,
        staff_role: str,
        is_primary: bool,
    ) -> None:

        db.execute(
            """
            INSERT INTO SECTION_STAFF_ASSIGNMENT (
                section_id,
                user_id,
                staff_role,
                is_primary
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                section_id,
                user_id,
                staff_role,
                1 if is_primary else 0,
            ),
        )

    def get_admin_staff_assignment_for_removal(
        self,
        db: sqlite3.Connection,
        assignment_id: int,
    ):
        return db.execute(
            """
            SELECT
                a.assignment_id,
                a.staff_role,
                u.full_name AS staff_name,
                s.section_id,
                s.section_code,
                s.course_id,
                s.semester_id,
                c.course_code

            FROM SECTION_STAFF_ASSIGNMENT a

            JOIN USER u
                ON u.user_id = a.user_id

            JOIN SECTION s
                ON s.section_id = a.section_id

            JOIN COURSE c
                ON c.course_id = s.course_id

            WHERE a.assignment_id = ?
            """,
            (assignment_id,),
        ).fetchone()

    def delete_staff_assignment(
        self,
        db: sqlite3.Connection,
        assignment_id: int,
    ) -> None:

        db.execute(
            """
            DELETE FROM SECTION_STAFF_ASSIGNMENT
            WHERE assignment_id = ?
            """,
            (assignment_id,),
        )
