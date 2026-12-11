from contextlib import contextmanager
import sqlite3

from app.models.course import (
    Course,
    CourseCatalogSection,
    CourseDepartment,
    CourseMeeting,
    CoursePrerequisite,
    CourseSection,
    CourseSemester,
    PlannedSection,
)


class CourseRepository:
    """
    Handles course catalog, course details and student plan persistence.

    All SQL statements and transaction management belong here.
    Business decisions are orchestrated by CourseService.
    """

    # --------------------------------------------------------
    # Transaction management
    # --------------------------------------------------------

    @contextmanager
    def transaction(self, db: sqlite3.Connection):
        """
        Execute a multi-step planning operation atomically.

        BEGIN IMMEDIATE prevents another writer from changing the
        plan or section state while validation and persistence run.
        """

        db.execute("BEGIN IMMEDIATE")

        try:
            yield
        except Exception:
            db.rollback()
            raise
        else:
            db.commit()

    # --------------------------------------------------------
    # Authorization and semester lookups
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

    def get_current_semester(
        self,
        db: sqlite3.Connection,
    ) -> CourseSemester | None:

        row = db.execute(
            """
            SELECT semester_id, code, name
            FROM SEMESTER
            WHERE is_current = 1
            LIMIT 1
            """
        ).fetchone()

        return (
            CourseSemester.from_row(row)
            if row is not None
            else None
        )

    # --------------------------------------------------------
    # Course catalog
    # --------------------------------------------------------

    def list_departments(
        self,
        db: sqlite3.Connection,
    ) -> list[CourseDepartment]:

        rows = db.execute(
            """
            SELECT DISTINCT department
            FROM COURSE
            WHERE is_active = 1
            ORDER BY department
            """
        ).fetchall()

        return [
            CourseDepartment.from_row(row)
            for row in rows
        ]

    def list_catalog_courses(
        self,
        db: sqlite3.Connection,
        semester_id: int | None,
        search_query: str = "",
        selected_department: str = "",
    ) -> list[Course]:

        conditions = ["c.is_active = 1"]
        parameters = []

        if search_query:
            conditions.append(
                """
                (
                    LOWER(c.course_code) LIKE LOWER(?)
                    OR LOWER(c.title) LIKE LOWER(?)
                    OR LOWER(c.department) LIKE LOWER(?)
                )
                """
            )

            search_value = f"%{search_query}%"
            parameters.extend([
                search_value,
                search_value,
                search_value,
            ])

        if selected_department:
            conditions.append("c.department = ?")
            parameters.append(selected_department)

        where_clause = " AND ".join(conditions)

        if semester_id is not None:
            query = f"""
                SELECT
                    c.course_id,
                    c.course_code,
                    c.title,
                    c.credits,
                    c.department,

                    COUNT(DISTINCT s.section_id) AS section_count,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN s.section_id IS NOT NULL
                                 AND s.enrolled_count < s.capacity
                                THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS available_section_count

                FROM COURSE c

                LEFT JOIN SECTION s
                    ON s.course_id = c.course_id
                   AND s.semester_id = ?
                   AND s.is_active = 1

                WHERE {where_clause}

                GROUP BY
                    c.course_id,
                    c.course_code,
                    c.title,
                    c.credits,
                    c.department

                ORDER BY c.course_code
            """

            parameters = [semester_id] + parameters

        else:
            query = f"""
                SELECT
                    c.course_id,
                    c.course_code,
                    c.title,
                    c.credits,
                    c.department,
                    0 AS section_count,
                    0 AS available_section_count

                FROM COURSE c

                WHERE {where_clause}

                ORDER BY c.course_code
            """

        rows = db.execute(query, parameters).fetchall()

        return [Course.from_row(row) for row in rows]

    def list_catalog_sections(
        self,
        db: sqlite3.Connection,
        course_ids: list[int],
        semester_id: int,
    ) -> list[CourseCatalogSection]:

        if not course_ids:
            return []

        placeholders = ",".join("?" for _ in course_ids)

        rows = db.execute(
            f"""
            SELECT
                s.section_id,
                s.course_id,
                s.section_code,
                s.capacity,
                s.enrolled_count,
                (s.capacity - s.enrolled_count) AS available_seats,

                GROUP_CONCAT(
                    sm.day_of_week || ' ' ||
                    sm.start_time || '–' ||
                    sm.end_time,
                    ' | '
                ) AS meeting_times,

                GROUP_CONCAT(
                    DISTINCT sm.location
                ) AS locations

            FROM SECTION s

            LEFT JOIN SECTION_MEETING sm
                ON sm.section_id = s.section_id

            WHERE s.course_id IN ({placeholders})
              AND s.semester_id = ?
              AND s.is_active = 1

            GROUP BY
                s.section_id,
                s.course_id,
                s.section_code,
                s.capacity,
                s.enrolled_count

            ORDER BY s.course_id, s.section_code
            """,
            course_ids + [semester_id],
        ).fetchall()

        return [
            CourseCatalogSection.from_row(row)
            for row in rows
        ]

    def list_catalog_prerequisites(
        self,
        db: sqlite3.Connection,
        course_ids: list[int],
    ) -> dict[int, list[CoursePrerequisite]]:

        if not course_ids:
            return {}

        placeholders = ",".join("?" for _ in course_ids)

        rows = db.execute(
            f"""
            SELECT
                cp.course_id AS catalog_course_id,
                prerequisite.course_id AS prerequisite_course_id,
                prerequisite.course_code,
                prerequisite.title

            FROM COURSE_PREREQUISITE cp

            JOIN COURSE prerequisite
                ON prerequisite.course_id = cp.prerequisite_course_id

            WHERE cp.course_id IN ({placeholders})

            ORDER BY prerequisite.course_code
            """,
            course_ids,
        ).fetchall()

        result = {course_id: [] for course_id in course_ids}

        for row in rows:
            result[int(row["catalog_course_id"])].append(
                CoursePrerequisite.from_row(row)
            )

        return result

    # --------------------------------------------------------
    # Course details
    # --------------------------------------------------------

    def get_active_course(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> Course | None:

        row = db.execute(
            """
            SELECT
                course_id,
                course_code,
                title,
                credits,
                department
            FROM COURSE
            WHERE course_id = ?
              AND is_active = 1
            LIMIT 1
            """,
            (course_id,),
        ).fetchone()

        return Course.from_row(row) if row is not None else None

    def list_course_prerequisites(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> list[CoursePrerequisite]:

        rows = db.execute(
            """
            SELECT
                prerequisite.course_id AS prerequisite_course_id,
                prerequisite.course_code,
                prerequisite.title,
                prerequisite.credits,
                prerequisite.department

            FROM COURSE_PREREQUISITE cp

            JOIN COURSE prerequisite
                ON prerequisite.course_id = cp.prerequisite_course_id

            WHERE cp.course_id = ?
              AND prerequisite.is_active = 1

            ORDER BY prerequisite.course_code
            """,
            (course_id,),
        ).fetchall()

        return [
            CoursePrerequisite.from_row(row)
            for row in rows
        ]

    def list_active_sections(
        self,
        db: sqlite3.Connection,
        course_id: int,
        semester_id: int,
    ) -> list[CourseSection]:

        rows = db.execute(
            """
            SELECT
                section_id,
                section_code,
                capacity,
                enrolled_count,
                (capacity - enrolled_count) AS available_seats

            FROM SECTION

            WHERE course_id = ?
              AND semester_id = ?
              AND is_active = 1

            ORDER BY section_code
            """,
            (course_id, semester_id),
        ).fetchall()

        return [
            CourseSection.from_row(row)
            for row in rows
        ]

    def list_section_meetings(
        self,
        db: sqlite3.Connection,
        section_ids: list[int],
    ) -> list[CourseMeeting]:

        if not section_ids:
            return []

        placeholders = ",".join("?" for _ in section_ids)

        rows = db.execute(
            f"""
            SELECT
                section_id,
                day_of_week,
                start_time,
                end_time,
                location

            FROM SECTION_MEETING

            WHERE section_id IN ({placeholders})

            ORDER BY
                section_id,
                day_of_week,
                start_time
            """,
            section_ids,
        ).fetchall()

        return [
            CourseMeeting.from_row(row)
            for row in rows
        ]

    # --------------------------------------------------------
    # Student plan lookups
    # --------------------------------------------------------

    def get_student_plan_id(
        self,
        db: sqlite3.Connection,
        student_id: int,
        semester_id: int,
    ) -> int | None:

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

        return int(row["plan_id"]) if row is not None else None

    def list_plan_section_ids(
        self,
        db: sqlite3.Connection,
        plan_id: int,
    ) -> set[int]:

        rows = db.execute(
            """
            SELECT section_id
            FROM STUDENT_PLAN_SECTION
            WHERE plan_id = ?
            """,
            (plan_id,),
        ).fetchall()

        return {
            int(row["section_id"])
            for row in rows
        }

    def get_planning_section(
        self,
        db: sqlite3.Connection,
        section_id: int,
        course_id: int,
        semester_id: int,
    ) -> PlannedSection | None:

        row = db.execute(
            """
            SELECT
                section_id,
                course_id,
                semester_id,
                capacity,
                enrolled_count

            FROM SECTION

            WHERE section_id = ?
              AND course_id = ?
              AND semester_id = ?
              AND is_active = 1

            LIMIT 1
            """,
            (section_id, course_id, semester_id),
        ).fetchone()

        return (
            PlannedSection.from_row(row)
            if row is not None
            else None
        )

    def course_already_in_plan(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        course_id: int,
    ) -> bool:

        row = db.execute(
            """
            SELECT 1

            FROM STUDENT_PLAN_SECTION sps

            JOIN SECTION existing_section
                ON existing_section.section_id = sps.section_id

            WHERE sps.plan_id = ?
              AND existing_section.course_id = ?

            LIMIT 1
            """,
            (plan_id, course_id),
        ).fetchone()

        return row is not None

    def list_missing_prerequisites(
        self,
        db: sqlite3.Connection,
        course_id: int,
        student_id: int,
    ) -> list[CoursePrerequisite]:

        rows = db.execute(
            """
            SELECT
                prerequisite.course_id AS prerequisite_course_id,
                prerequisite.course_code,
                prerequisite.title,
                prerequisite.credits,
                prerequisite.department

            FROM COURSE_PREREQUISITE cp

            JOIN COURSE prerequisite
                ON prerequisite.course_id = cp.prerequisite_course_id

            WHERE cp.course_id = ?

              AND NOT EXISTS (
                  SELECT 1

                  FROM STUDENT_COMPLETED_COURSE completed

                  WHERE completed.student_id = ?
                    AND completed.course_id = cp.prerequisite_course_id
                    AND completed.completion_status = 'PASSED'
              )

            ORDER BY prerequisite.course_code
            """,
            (course_id, student_id),
        ).fetchall()

        return [
            CoursePrerequisite.from_row(row)
            for row in rows
        ]

    # --------------------------------------------------------
    # Student plan persistence
    # --------------------------------------------------------

    def create_student_plan(
        self,
        db: sqlite3.Connection,
        student_id: int,
        semester_id: int,
        created_at: str,
    ) -> int:

        cursor = db.execute(
            """
            INSERT INTO STUDENT_COURSE_PLAN (
                student_id,
                semester_id,
                title,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                student_id,
                semester_id,
                "My Course Plan",
                created_at,
                created_at,
            ),
        )

        return int(cursor.lastrowid)

    def add_plan_section(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        section_id: int,
    ) -> None:

        db.execute(
            """
            INSERT INTO STUDENT_PLAN_SECTION (
                plan_id,
                section_id
            )
            VALUES (?, ?)
            """,
            (plan_id, section_id),
        )

    def update_plan_timestamp(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        updated_at: str,
    ) -> None:

        db.execute(
            """
            UPDATE STUDENT_COURSE_PLAN
            SET updated_at = ?
            WHERE plan_id = ?
            """,
            (updated_at, plan_id),
        )

    def remove_plan_section(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        section_id: int,
        course_id: int,
    ) -> bool:

        cursor = db.execute(
            """
            DELETE FROM STUDENT_PLAN_SECTION

            WHERE plan_id = ?
              AND section_id = ?
              AND section_id IN (
                  SELECT section_id
                  FROM SECTION
                  WHERE course_id = ?
              )
            """,
            (plan_id, section_id, course_id),
        )

        return cursor.rowcount > 0
