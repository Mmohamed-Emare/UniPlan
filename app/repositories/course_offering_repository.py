import sqlite3


class CourseOfferingRepository:
    """Database access for course offerings and sections."""

    def get_course(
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
                is_active
            FROM COURSE
            WHERE course_id = ?
            """,
            (course_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def list_semesters(
        self,
        db: sqlite3.Connection,
    ) -> list[dict]:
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
            ORDER BY start_date DESC, semester_id DESC
            """
        ).fetchall()

        return [dict(row) for row in rows]

    def list_course_components(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                component_id,
                component_code,
                component_type,
                component_name,
                is_required,
                display_order
            FROM COURSE_COMPONENT
            WHERE course_id = ?
            ORDER BY display_order, component_id
            """,
            (course_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    def list_course_sections(
        self,
        db: sqlite3.Connection,
        course_id: int,
        semester_id: int,
    ) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                s.section_id,
                s.section_code,
                s.capacity,
                s.enrolled_count,
                s.is_active,
                s.component_id,

                cc.component_code,
                cc.component_type,
                cc.component_name,

                sm.meeting_id,
                sm.day_of_week,
                sm.start_time,
                sm.end_time,
                sm.location

            FROM SECTION s

            LEFT JOIN COURSE_COMPONENT cc
                ON cc.component_id = s.component_id
               AND cc.course_id = s.course_id

            LEFT JOIN SECTION_MEETING sm
                ON sm.section_id = s.section_id

            WHERE s.course_id = ?
              AND s.semester_id = ?

            ORDER BY
                s.section_code,
                s.section_id,
                sm.day_of_week,
                sm.start_time
            """,
            (course_id, semester_id),
        ).fetchall()

        sections_by_id = {}

        for row in rows:
            section_id = row["section_id"]

            if section_id not in sections_by_id:
                sections_by_id[section_id] = {
                    "section_id": section_id,
                    "section_code": row["section_code"],
                    "capacity": row["capacity"],
                    "enrolled_count": row["enrolled_count"],
                    "is_active": row["is_active"],
                    "component_id": row["component_id"],
                    "component_code": row["component_code"],
                    "component_type": row["component_type"],
                    "component_name": row["component_name"],
                    "meetings": [],
                }

            if row["meeting_id"] is not None:
                sections_by_id[section_id]["meetings"].append({
                    "meeting_id": row["meeting_id"],
                    "day_of_week": row["day_of_week"],
                    "start_time": row["start_time"],
                    "end_time": row["end_time"],
                    "location": row["location"],
                })

        return list(sections_by_id.values())

    def get_course_status(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT course_id, is_active
            FROM COURSE
            WHERE course_id = ?
            """,
            (course_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def semester_exists(
        self,
        db: sqlite3.Connection,
        semester_id: int,
    ) -> bool:
        row = db.execute(
            """
            SELECT semester_id
            FROM SEMESTER
            WHERE semester_id = ?
            """,
            (semester_id,),
        ).fetchone()

        return row is not None

    def component_belongs_to_course(
        self,
        db: sqlite3.Connection,
        component_id: int,
        course_id: int,
    ) -> bool:
        row = db.execute(
            """
            SELECT component_id
            FROM COURSE_COMPONENT
            WHERE component_id = ?
              AND course_id = ?
            """,
            (component_id, course_id),
        ).fetchone()

        return row is not None

    def section_code_exists(
        self,
        db: sqlite3.Connection,
        course_id: int,
        semester_id: int,
        section_code: str,
        exclude_section_id: int | None = None,
    ) -> bool:
        query = """
            SELECT 1
            FROM SECTION
            WHERE course_id = ?
              AND semester_id = ?
              AND UPPER(section_code) = UPPER(?)
        """
        parameters = [
            course_id,
            semester_id,
            section_code,
        ]

        if exclude_section_id is not None:
            query += " AND section_id != ?"
            parameters.append(exclude_section_id)

        query += " LIMIT 1"

        row = db.execute(query, parameters).fetchone()
        return row is not None

    def get_section_for_update(
        self,
        db: sqlite3.Connection,
        section_id: int,
        course_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                section_id,
                semester_id,
                capacity,
                enrolled_count
            FROM SECTION
            WHERE section_id = ?
              AND course_id = ?
            """,
            (section_id, course_id),
        ).fetchone()

        return dict(row) if row is not None else None

    def get_section_for_status(
        self,
        db: sqlite3.Connection,
        section_id: int,
        course_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                section_id,
                semester_id,
                is_active
            FROM SECTION
            WHERE section_id = ?
              AND course_id = ?
            """,
            (section_id, course_id),
        ).fetchone()

        return dict(row) if row is not None else None

    def is_section_referenced(
        self,
        db: sqlite3.Connection,
        section_id: int,
    ) -> bool:
        row = db.execute(
            """
            SELECT
                EXISTS (
                    SELECT 1
                    FROM STUDENT_PLAN_SECTION
                    WHERE section_id = ?
                )
                OR
                EXISTS (
                    SELECT 1
                    FROM TIMETABLE_SECTION
                    WHERE section_id = ?
                ) AS is_referenced
            """,
            (section_id, section_id),
        ).fetchone()

        return bool(row["is_referenced"])

    def update_section_status(
        self,
        db: sqlite3.Connection,
        course_id: int,
        section_id: int,
        is_active: int,
    ) -> None:
        db.execute(
            """
            UPDATE SECTION
            SET is_active = ?
            WHERE section_id = ?
              AND course_id = ?
            """,
            (is_active, section_id, course_id),
        )

    def insert_section(
        self,
        db: sqlite3.Connection,
        course_id: int,
        semester_id: int,
        component_id: int,
        values: dict,
    ) -> None:
        db.execute(
            """
            INSERT INTO SECTION (
                course_id,
                semester_id,
                section_code,
                capacity,
                enrolled_count,
                is_active,
                component_id
            )
            VALUES (?, ?, ?, ?, 0, 1, ?)
            """,
            (
                course_id,
                semester_id,
                values["section_code"],
                values["capacity"],
                component_id,
            ),
        )

    def update_section(
        self,
        db: sqlite3.Connection,
        course_id: int,
        section_id: int,
        values: dict,
    ) -> None:
        db.execute(
            """
            UPDATE SECTION
            SET section_code = ?,
                capacity = ?
            WHERE section_id = ?
              AND course_id = ?
            """,
            (
                values["section_code"],
                values["capacity"],
                section_id,
                course_id,
            ),
        )


    def get_section_for_meeting(
        self,
        db: sqlite3.Connection,
        section_id: int,
        course_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT section_id, semester_id
            FROM SECTION
            WHERE section_id = ?
              AND course_id = ?
            """,
            (section_id, course_id),
        ).fetchone()

        return dict(row) if row is not None else None

    def meeting_overlaps(
        self,
        db: sqlite3.Connection,
        section_id: int,
        day: str,
        start_time: str,
        end_time: str,
        excluded_meeting_id: int | None = None,
    ) -> bool:
        query = """
            SELECT 1
            FROM SECTION_MEETING
            WHERE section_id = ?
              AND day_of_week = ?
              AND start_time < ?
              AND end_time > ?
        """

        parameters = [
            section_id,
            day,
            end_time,
            start_time,
        ]

        if excluded_meeting_id is not None:
            query += " AND meeting_id != ?"
            parameters.append(excluded_meeting_id)

        query += " LIMIT 1"

        return db.execute(
            query,
            parameters,
        ).fetchone() is not None


    def get_meeting_for_update(
        self,
        db: sqlite3.Connection,
        course_id: int,
        section_id: int,
        meeting_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                sm.meeting_id,
                s.semester_id
            FROM SECTION_MEETING sm
            JOIN SECTION s
                ON s.section_id = sm.section_id
            WHERE sm.meeting_id = ?
              AND sm.section_id = ?
              AND s.course_id = ?
            """,
            (
                meeting_id,
                section_id,
                course_id,
            ),
        ).fetchone()

        return dict(row) if row is not None else None

    def update_section_meeting(
        self,
        db: sqlite3.Connection,
        section_id: int,
        meeting_id: int,
        values: dict,
    ) -> None:
        db.execute(
            """
            UPDATE SECTION_MEETING
            SET
                day_of_week = ?,
                start_time = ?,
                end_time = ?,
                location = ?
            WHERE meeting_id = ?
              AND section_id = ?
            """,
            (
                values["day_of_week"],
                values["start_time"],
                values["end_time"],
                values["location"],
                meeting_id,
                section_id,
            ),
        )

    def insert_section_meeting(
        self,
        db: sqlite3.Connection,
        section_id: int,
        values: dict,
    ) -> None:
        db.execute(
            """
            INSERT INTO SECTION_MEETING (
                section_id,
                day_of_week,
                start_time,
                end_time,
                location
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                section_id,
                values["day_of_week"],
                values["start_time"],
                values["end_time"],
                values["location"],
            ),
        )


    def get_section_for_removal(
        self,
        db: sqlite3.Connection,
        section_id: int,
        course_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                section_id,
                semester_id,
                is_active
            FROM SECTION
            WHERE section_id = ?
              AND course_id = ?
            """,
            (section_id, course_id),
        ).fetchone()

        return dict(row) if row is not None else None

    def section_meeting_exists(
        self,
        db: sqlite3.Connection,
        meeting_id: int,
        section_id: int,
    ) -> bool:
        row = db.execute(
            """
            SELECT meeting_id
            FROM SECTION_MEETING
            WHERE meeting_id = ?
              AND section_id = ?
            """,
            (meeting_id, section_id),
        ).fetchone()

        return row is not None

    def count_section_meetings(
        self,
        db: sqlite3.Connection,
        section_id: int,
    ) -> int:
        row = db.execute(
            """
            SELECT COUNT(*) AS total
            FROM SECTION_MEETING
            WHERE section_id = ?
            """,
            (section_id,),
        ).fetchone()

        return int(row["total"])

    def delete_section_meeting(
        self,
        db: sqlite3.Connection,
        meeting_id: int,
        section_id: int,
    ) -> None:
        db.execute(
            """
            DELETE FROM SECTION_MEETING
            WHERE meeting_id = ?
              AND section_id = ?
            """,
            (meeting_id, section_id),
        )
