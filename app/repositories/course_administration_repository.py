from contextlib import contextmanager
import sqlite3


class CourseAdministrationRepository:
    """Handles persistence for Admin course-management operations."""

    @contextmanager
    def transaction(self, db: sqlite3.Connection):
        """Run an Admin course operation atomically."""

        db.execute("BEGIN IMMEDIATE")

        try:
            yield
        except Exception:
            db.rollback()
            raise
        else:
            db.commit()

    # --------------------------------------------------------
    # Course catalogue
    # --------------------------------------------------------

    @staticmethod
    def _course_filters(
        search_query: str,
        status_filter: str,
    ) -> tuple[str, list]:
        conditions = []
        parameters = []

        if status_filter == "ACTIVE":
            conditions.append("c.is_active = 1")
        elif status_filter == "INACTIVE":
            conditions.append("c.is_active = 0")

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

        where_clause = (
            "WHERE " + " AND ".join(conditions)
            if conditions
            else ""
        )

        return where_clause, parameters

    def get_course_counts(
        self,
        db: sqlite3.Connection,
    ) -> tuple[int, int]:
        row = db.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(
                    CASE WHEN is_active = 1 THEN 1 ELSE 0 END
                ) AS active
            FROM COURSE
            """
        ).fetchone()

        return (
            int(row["total"]),
            int(row["active"] or 0),
        )

    def count_filtered_courses(
        self,
        db: sqlite3.Connection,
        search_query: str,
        status_filter: str,
    ) -> int:
        where_clause, parameters = self._course_filters(
            search_query,
            status_filter,
        )

        row = db.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM COURSE c
            {where_clause}
            """,
            parameters,
        ).fetchone()

        return int(row["total"])

    def list_catalog_courses(
        self,
        db: sqlite3.Connection,
        *,
        search_query: str,
        status_filter: str,
        limit: int,
        offset: int,
    ) -> list[dict]:
        where_clause, parameters = self._course_filters(
            search_query,
            status_filter,
        )

        rows = db.execute(
            f"""
            SELECT
                c.course_id,
                c.course_code,
                c.title,
                c.credits,
                c.department,
                c.department_id,
                c.is_active,
                COALESCE(
                    d.department_name,
                    c.department
                ) AS department_display
            FROM COURSE c
            LEFT JOIN DEPARTMENT d
                ON d.department_id = c.department_id
            {where_clause}
            ORDER BY c.course_code
            LIMIT ? OFFSET ?
            """,
            tuple(parameters) + (limit, offset),
        ).fetchall()

        return [dict(row) for row in rows]

    def list_departments(self, db: sqlite3.Connection) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                department_id,
                department_name,
                is_active
            FROM DEPARTMENT
            ORDER BY department_name
            """
        ).fetchall()

        return [dict(row) for row in rows]

    def get_course_for_edit(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                c.*,
                d.department_name AS linked_department_name
            FROM COURSE c
            LEFT JOIN DEPARTMENT d
                ON d.department_id = c.department_id
            WHERE c.course_id = ?
            LIMIT 1
            """,
            (course_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def get_department(
        self,
        db: sqlite3.Connection,
        department_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT department_id, department_name, is_active
            FROM DEPARTMENT
            WHERE department_id = ?
            """,
            (department_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def course_code_exists(
        self,
        db: sqlite3.Connection,
        course_code: str,
        exclude_course_id: int | None = None,
    ) -> bool:
        if exclude_course_id is None:
            row = db.execute(
                """
                SELECT 1
                FROM COURSE
                WHERE UPPER(course_code) = ?
                LIMIT 1
                """,
                (course_code,),
            ).fetchone()
        else:
            row = db.execute(
                """
                SELECT 1
                FROM COURSE
                WHERE UPPER(course_code) = ?
                  AND course_id <> ?
                LIMIT 1
                """,
                (course_code, exclude_course_id),
            ).fetchone()

        return row is not None

    def insert_course(
        self,
        db: sqlite3.Connection,
        *,
        course_code: str,
        title: str,
        credits: int,
        department: str,
        department_id: int | None,
    ) -> int:
        cursor = db.execute(
            """
            INSERT INTO COURSE (
                course_code,
                title,
                credits,
                department,
                is_active,
                department_id
            )
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (
                course_code,
                title,
                credits,
                department,
                department_id,
            ),
        )

        return int(cursor.lastrowid)

    def update_course(
        self,
        db: sqlite3.Connection,
        *,
        course_id: int,
        course_code: str,
        title: str,
        credits: int,
        department: str,
        department_id: int | None,
    ) -> None:
        db.execute(
            """
            UPDATE COURSE
            SET
                course_code = ?,
                title = ?,
                credits = ?,
                department = ?,
                department_id = ?
            WHERE course_id = ?
            """,
            (
                course_code,
                title,
                credits,
                department,
                department_id,
                course_id,
            ),
        )

    def get_course_status(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT course_code, is_active
            FROM COURSE
            WHERE course_id = ?
            """,
            (course_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def update_course_status(
        self,
        db: sqlite3.Connection,
        course_id: int,
        is_active: bool,
    ) -> None:
        db.execute(
            """
            UPDATE COURSE
            SET is_active = ?
            WHERE course_id = ?
            """,
            (int(is_active), course_id),
        )

    # --------------------------------------------------------
    # Course components
    # --------------------------------------------------------

    def get_basic_course(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                course_id,
                course_code,
                title,
                credits,
                department,
                is_active
            FROM COURSE
            WHERE course_id = ?
            """,
            (course_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def list_course_components(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                cc.component_id,
                cc.course_id,
                cc.component_code,
                cc.component_type,
                cc.component_name,
                cc.is_required,
                cc.display_order,
                COUNT(s.section_id) AS linked_section_count
            FROM COURSE_COMPONENT cc
            LEFT JOIN SECTION s
                ON s.component_id = cc.component_id
            WHERE cc.course_id = ?
            GROUP BY
                cc.component_id,
                cc.course_id,
                cc.component_code,
                cc.component_type,
                cc.component_name,
                cc.is_required,
                cc.display_order
            ORDER BY
                cc.display_order,
                cc.component_id
            """,
            (course_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    def get_component(
        self,
        db: sqlite3.Connection,
        course_id: int,
        component_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                component_id,
                course_id,
                component_code,
                component_type,
                component_name,
                is_required,
                display_order
            FROM COURSE_COMPONENT
            WHERE component_id = ?
              AND course_id = ?
            """,
            (component_id, course_id),
        ).fetchone()

        return dict(row) if row is not None else None

    def count_linked_sections(
        self,
        db: sqlite3.Connection,
        component_id: int,
    ) -> int:
        row = db.execute(
            """
            SELECT COUNT(*) AS total
            FROM SECTION
            WHERE component_id = ?
            """,
            (component_id,),
        ).fetchone()

        return int(row["total"])

    def component_code_exists(
        self,
        db: sqlite3.Connection,
        course_id: int,
        component_code: str,
        exclude_component_id: int | None = None,
    ) -> bool:
        if exclude_component_id is None:
            row = db.execute(
                """
                SELECT 1
                FROM COURSE_COMPONENT
                WHERE course_id = ?
                  AND UPPER(component_code) = ?
                LIMIT 1
                """,
                (course_id, component_code),
            ).fetchone()
        else:
            row = db.execute(
                """
                SELECT 1
                FROM COURSE_COMPONENT
                WHERE course_id = ?
                  AND UPPER(component_code) = ?
                  AND component_id <> ?
                LIMIT 1
                """,
                (
                    course_id,
                    component_code,
                    exclude_component_id,
                ),
            ).fetchone()

        return row is not None

    def insert_component(
        self,
        db: sqlite3.Connection,
        course_id: int,
        form_data: dict,
    ) -> int:
        cursor = db.execute(
            """
            INSERT INTO COURSE_COMPONENT (
                course_id,
                component_code,
                component_type,
                component_name,
                is_required,
                display_order
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                course_id,
                form_data["component_code"],
                form_data["component_type"],
                form_data["component_name"],
                form_data["is_required"],
                form_data["display_order"],
            ),
        )

        return int(cursor.lastrowid)

    def update_component(
        self,
        db: sqlite3.Connection,
        course_id: int,
        component_id: int,
        form_data: dict,
    ) -> None:
        db.execute(
            """
            UPDATE COURSE_COMPONENT
            SET
                component_code = ?,
                component_type = ?,
                component_name = ?,
                is_required = ?,
                display_order = ?
            WHERE component_id = ?
              AND course_id = ?
            """,
            (
                form_data["component_code"],
                form_data["component_type"],
                form_data["component_name"],
                form_data["is_required"],
                form_data["display_order"],
                component_id,
                course_id,
            ),
        )

    # --------------------------------------------------------
    # Course prerequisites
    # --------------------------------------------------------

    def list_prerequisites(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                p.course_id AS prerequisite_course_id,
                p.course_code,
                p.title,
                p.credits,
                p.is_active
            FROM COURSE_PREREQUISITE cp
            JOIN COURSE p
                ON p.course_id = cp.prerequisite_course_id
            WHERE cp.course_id = ?
            ORDER BY p.course_code
            """,
            (course_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    def list_available_prerequisite_courses(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                c.course_id,
                c.course_code,
                c.title,
                c.is_active
            FROM COURSE c
            WHERE c.course_id <> ?
              AND NOT EXISTS (
                  SELECT 1
                  FROM COURSE_PREREQUISITE cp
                  WHERE cp.course_id = ?
                    AND cp.prerequisite_course_id = c.course_id
              )
            ORDER BY c.course_code
            """,
            (course_id, course_id),
        ).fetchall()

        return [dict(row) for row in rows]

    def list_prerequisite_edges(
        self,
        db: sqlite3.Connection,
    ) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                course_id,
                prerequisite_course_id
            FROM COURSE_PREREQUISITE
            """
        ).fetchall()

        return [dict(row) for row in rows]

    def prerequisite_exists(
        self,
        db: sqlite3.Connection,
        course_id: int,
        prerequisite_course_id: int,
    ) -> bool:
        row = db.execute(
            """
            SELECT 1
            FROM COURSE_PREREQUISITE
            WHERE course_id = ?
              AND prerequisite_course_id = ?
            LIMIT 1
            """,
            (course_id, prerequisite_course_id),
        ).fetchone()

        return row is not None

    def insert_prerequisite(
        self,
        db: sqlite3.Connection,
        course_id: int,
        prerequisite_course_id: int,
    ) -> None:
        db.execute(
            """
            INSERT INTO COURSE_PREREQUISITE (
                course_id,
                prerequisite_course_id
            )
            VALUES (?, ?)
            """,
            (course_id, prerequisite_course_id),
        )

    def get_prerequisite_relationship(
        self,
        db: sqlite3.Connection,
        course_id: int,
        prerequisite_course_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                c.course_code,
                p.course_code AS prerequisite_code
            FROM COURSE_PREREQUISITE cp
            JOIN COURSE c
                ON c.course_id = cp.course_id
            JOIN COURSE p
                ON p.course_id = cp.prerequisite_course_id
            WHERE cp.course_id = ?
              AND cp.prerequisite_course_id = ?
            """,
            (course_id, prerequisite_course_id),
        ).fetchone()

        return dict(row) if row is not None else None

    def delete_prerequisite(
        self,
        db: sqlite3.Connection,
        course_id: int,
        prerequisite_course_id: int,
    ) -> None:
        db.execute(
            """
            DELETE FROM COURSE_PREREQUISITE
            WHERE course_id = ?
              AND prerequisite_course_id = ?
            """,
            (course_id, prerequisite_course_id),
        )
