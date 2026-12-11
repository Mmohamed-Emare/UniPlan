from contextlib import contextmanager
import sqlite3

from app.models.timetable import (
    TimetableComponent,
    TimetableMeeting,
    TimetableOption,
    TimetableSavedSection,
    TimetableSection,
    TimetableSemester,
)


class TimetableRepository:
    """
    Handles all Timetable database queries and persistence.

    Business rules and timetable generation remain in TimetableService.
    """

    # --------------------------------------------------------
    # Transaction management
    # --------------------------------------------------------

    @contextmanager
    def transaction(self, db: sqlite3.Connection):
        """
        Execute a timetable operation atomically.

        BEGIN IMMEDIATE locks the database against concurrent writers
        while validation and persistence are in progress.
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
    # Semester and student plan
    # --------------------------------------------------------

    def get_current_semester(
        self,
        db: sqlite3.Connection,
    ) -> TimetableSemester | None:

        row = db.execute(
            """
            SELECT semester_id, name
            FROM SEMESTER
            WHERE is_current = 1
            LIMIT 1
            """
        ).fetchone()

        if row is None:
            return None

        return TimetableSemester(
            semester_id=int(row["semester_id"]),
            name=str(row["name"]),
        )

    def get_student_plan(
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

    # --------------------------------------------------------
    # Expired alternatives
    # --------------------------------------------------------

    def delete_expired_unselected_options(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        cutoff: str,
    ) -> int:

        cursor = db.execute(
            """
            DELETE FROM TIMETABLE
            WHERE plan_id = ?
              AND is_selected = 0
              AND datetime(generated_at) <= datetime(?)
            """,
            (plan_id, cutoff),
        )

        return cursor.rowcount

    # --------------------------------------------------------
    # Course plan data
    # --------------------------------------------------------

    def get_plan_courses(
        self,
        db: sqlite3.Connection,
        plan_id: int,
    ) -> list:

        rows = db.execute(
            """
            SELECT
                c.course_id,
                c.course_code,
                c.title,
                c.credits,
                MIN(ps.section_id) AS current_section_id
            FROM STUDENT_PLAN_SECTION ps
            JOIN SECTION selected_section
                ON selected_section.section_id = ps.section_id
            JOIN COURSE c
                ON c.course_id = selected_section.course_id
            WHERE ps.plan_id = ?
            GROUP BY c.course_id, c.course_code, c.title, c.credits
            ORDER BY c.course_code
            """,
            (plan_id,),
        ).fetchall()

        from app.models.timetable import TimetableCourse

        return [
            TimetableCourse(
                course_id=int(row["course_id"]),
                course_code=str(row["course_code"]),
                title=str(row["title"]),
                credits=int(row["credits"]),
                current_section_id=(
                    int(row["current_section_id"])
                    if row["current_section_id"] is not None
                    else None
                ),
            )
            for row in rows
        ]

    def get_required_components(
        self,
        db: sqlite3.Connection,
        course_ids: list[int],
    ) -> list[TimetableComponent]:

        if not course_ids:
            return []

        placeholders = ",".join("?" for _ in course_ids)

        rows = db.execute(
            f"""
            SELECT
                cc.component_id,
                cc.course_id,
                cc.component_code,
                cc.component_type,
                cc.component_name,
                cc.is_required,
                cc.display_order,
                c.course_code,
                c.title AS course_title
            FROM COURSE_COMPONENT cc
            JOIN COURSE c
                ON c.course_id = cc.course_id
            WHERE cc.course_id IN ({placeholders})
              AND cc.is_required = 1
            ORDER BY c.course_code, cc.display_order, cc.component_id
            """,
            course_ids,
        ).fetchall()

        return [
            TimetableComponent(
                component_id=int(row["component_id"]),
                course_id=int(row["course_id"]),
                component_code=str(row["component_code"]),
                component_type=str(row["component_type"]),
                component_name=str(row["component_name"]),
                is_required=bool(row["is_required"]),
                display_order=int(row["display_order"]),
                course_code=str(row["course_code"]),
                course_title=str(row["course_title"]),
            )
            for row in rows
        ]

    def get_missing_prerequisites(
        self,
        db: sqlite3.Connection,
        student_id: int,
        course_ids: list[int],
    ) -> list[dict]:

        if not course_ids:
            return []

        placeholders = ",".join("?" for _ in course_ids)

        rows = db.execute(
            f"""
            SELECT DISTINCT
                c.course_code,
                prerequisite.course_code AS prerequisite_code
            FROM COURSE_PREREQUISITE cp
            JOIN COURSE c
                ON c.course_id = cp.course_id
            JOIN COURSE prerequisite
                ON prerequisite.course_id = cp.prerequisite_course_id
            WHERE cp.course_id IN ({placeholders})
              AND NOT EXISTS (
                  SELECT 1
                  FROM STUDENT_COMPLETED_COURSE completed
                  WHERE completed.student_id = ?
                    AND completed.course_id = cp.prerequisite_course_id
                    AND completed.completion_status = 'PASSED'
              )
            ORDER BY c.course_code, prerequisite.course_code
            """,
            list(course_ids) + [student_id],
        ).fetchall()

        return [dict(row) for row in rows]

    # --------------------------------------------------------
    # Meetings
    # --------------------------------------------------------

    def get_meetings(
        self,
        db: sqlite3.Connection,
        section_ids: list[int],
    ) -> list[TimetableMeeting]:

        if not section_ids:
            return []

        placeholders = ",".join("?" for _ in section_ids)

        rows = db.execute(
            f"""
            SELECT
                sm.meeting_id,
                sm.section_id,
                sm.day_of_week,
                sm.start_time,
                sm.end_time,
                sm.location,
                c.course_code,
                c.title AS course_title,
                s.section_code
            FROM SECTION_MEETING sm
            JOIN SECTION s
                ON s.section_id = sm.section_id
            JOIN COURSE c
                ON c.course_id = s.course_id
            WHERE sm.section_id IN ({placeholders})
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
                sm.section_id
            """,
            section_ids,
        ).fetchall()

        return [
            TimetableMeeting(
                meeting_id=int(row["meeting_id"]),
                section_id=int(row["section_id"]),
                day_of_week=str(row["day_of_week"]),
                start_time=str(row["start_time"]),
                end_time=str(row["end_time"]),
                location=row["location"],
                course_code=str(row["course_code"]),
                course_title=str(row["course_title"]),
                section_code=str(row["section_code"]),
            )
            for row in rows
        ]

    # --------------------------------------------------------
    # Sections grouped by required component
    # --------------------------------------------------------

    def get_component_sections(
        self,
        db: sqlite3.Connection,
        semester_id: int,
        component_ids: list[int],
    ) -> dict[int, list[TimetableSection]]:

        if not component_ids:
            return {}

        placeholders = ",".join("?" for _ in component_ids)

        rows = db.execute(
            f"""
            SELECT
                s.section_id,
                s.course_id,
                s.component_id,
                s.section_code,
                s.capacity,
                s.enrolled_count,
                (s.capacity - s.enrolled_count) AS available_seats,
                c.course_code,
                cc.component_code,
                cc.component_type,
                cc.component_name
            FROM SECTION s
            JOIN COURSE c
                ON c.course_id = s.course_id
            JOIN COURSE_COMPONENT cc
                ON cc.component_id = s.component_id
               AND cc.course_id = s.course_id
            WHERE s.semester_id = ?
              AND s.is_active = 1
              AND c.is_active = 1
              AND cc.is_required = 1
              AND cc.component_id IN ({placeholders})
            ORDER BY
                cc.component_id,
                s.enrolled_count ASC,
                s.section_code
            """,
            [semester_id] + component_ids,
        ).fetchall()

        section_ids = [
            int(row["section_id"])
            for row in rows
        ]

        meetings = self.get_meetings(db, section_ids)

        meetings_by_section = {}

        for meeting in meetings:
            meetings_by_section.setdefault(
                meeting.section_id,
                [],
            ).append(meeting)

        sections_by_component = {}

        for row in rows:
            section_id = int(row["section_id"])
            component_id = int(row["component_id"])

            section_meetings = meetings_by_section.get(
                section_id,
                [],
            )

            section = TimetableSection(
                section_id=section_id,
                course_id=int(row["course_id"]),
                component_id=component_id,
                section_code=str(row["section_code"]),
                capacity=int(row["capacity"]),
                enrolled_count=int(row["enrolled_count"]),
                available_seats=int(row["available_seats"]),
                course_code=str(row["course_code"]),
                component_code=str(row["component_code"]),
                component_type=str(row["component_type"]),
                component_name=str(row["component_name"]),
                meetings=section_meetings,
                has_meetings=bool(section_meetings),
                is_selectable=False,
            )

            sections_by_component.setdefault(
                component_id,
                [],
            ).append(section)

        return sections_by_component

    def get_section_for_component(
        self,
        db: sqlite3.Connection,
        section_id: int,
        course_id: int,
        component_id: int,
        semester_id: int,
    ) -> dict | None:

        row = db.execute(
            """
            SELECT
                section_id,
                course_id,
                component_id,
                capacity,
                enrolled_count,
                is_active
            FROM SECTION
            WHERE section_id = ?
              AND course_id = ?
              AND component_id = ?
              AND semester_id = ?
            LIMIT 1
            """,
            (
                section_id,
                course_id,
                component_id,
                semester_id,
            ),
        ).fetchone()

        return dict(row) if row is not None else None

    # --------------------------------------------------------
    # Saved timetable validation data
    # --------------------------------------------------------

    def get_saved_timetable_sections(
        self,
        db: sqlite3.Connection,
        timetable_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                s.section_id,
                s.course_id,
                s.component_id,
                s.capacity,
                s.enrolled_count,
                s.is_active,
                s.semester_id
            FROM TIMETABLE_SECTION ts
            JOIN SECTION s
                ON s.section_id = ts.section_id
            WHERE ts.timetable_id = ?
            """,
            (timetable_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    # --------------------------------------------------------
    # Timetable alternatives and their details
    # --------------------------------------------------------

    def list_timetable_options(
        self,
        db: sqlite3.Connection,
        plan_id: int,
    ) -> list[TimetableOption]:

        rows = db.execute(
            """
            SELECT
                t.timetable_id,
                t.name,
                t.is_selected,
                t.generation_mode,
                t.generated_at,
                COUNT(ts.section_id) AS section_count
            FROM TIMETABLE t
            LEFT JOIN TIMETABLE_SECTION ts
                ON ts.timetable_id = t.timetable_id
            WHERE t.plan_id = ?
            GROUP BY t.timetable_id
            ORDER BY t.generated_at DESC, t.timetable_id DESC
            """,
            (plan_id,),
        ).fetchall()

        return [
            TimetableOption(
                timetable_id=int(row["timetable_id"]),
                name=str(row["name"]),
                is_selected=bool(row["is_selected"]),
                generation_mode=str(row["generation_mode"]),
                generated_at=str(row["generated_at"]),
                section_count=int(row["section_count"]),
            )
            for row in rows
        ]

    def get_saved_timetable_details(
        self,
        db: sqlite3.Connection,
        timetable_id: int,
    ) -> list[TimetableSavedSection]:

        rows = db.execute(
            """
            SELECT
                s.section_id,
                s.section_code,
                s.component_id,
                cc.component_type,
                cc.component_code,
                c.course_code,
                c.title AS course_title
            FROM TIMETABLE_SECTION ts
            JOIN SECTION s
                ON s.section_id = ts.section_id
            JOIN COURSE c
                ON c.course_id = s.course_id
            LEFT JOIN COURSE_COMPONENT cc
                ON cc.component_id = s.component_id
            WHERE ts.timetable_id = ?
            ORDER BY c.course_code, cc.display_order, s.section_code
            """,
            (timetable_id,),
        ).fetchall()

        return [
            TimetableSavedSection(
                section_id=int(row["section_id"]),
                section_code=str(row["section_code"]),
                component_id=(
                    int(row["component_id"])
                    if row["component_id"] is not None
                    else None
                ),
                component_type=row["component_type"],
                component_code=row["component_code"],
                course_code=str(row["course_code"]),
                course_title=str(row["course_title"]),
            )
            for row in rows
        ]

    # --------------------------------------------------------
    # Timetable persistence
    # --------------------------------------------------------

    def has_selected_timetable(
        self,
        db: sqlite3.Connection,
        plan_id: int,
    ) -> bool:

        row = db.execute(
            """
            SELECT 1
            FROM TIMETABLE
            WHERE plan_id = ?
              AND is_selected = 1
            LIMIT 1
            """,
            (plan_id,),
        ).fetchone()

        return row is not None

    def create_timetable(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        name: str,
        generation_mode: str,
        generated_at: str,
        is_selected: bool = False,
    ) -> int:

        cursor = db.execute(
            """
            INSERT INTO TIMETABLE (
                plan_id,
                name,
                is_selected,
                generation_mode,
                generated_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                plan_id,
                name,
                int(is_selected),
                generation_mode,
                generated_at,
            ),
        )

        return int(cursor.lastrowid)

    def add_timetable_sections(
        self,
        db: sqlite3.Connection,
        timetable_id: int,
        section_ids: list[int],
    ) -> None:

        if not section_ids:
            return

        db.executemany(
            """
            INSERT INTO TIMETABLE_SECTION (
                timetable_id,
                section_id
            )
            VALUES (?, ?)
            """,
            [
                (timetable_id, section_id)
                for section_id in section_ids
            ],
        )

    def get_owned_timetable(
        self,
        db: sqlite3.Connection,
        timetable_id: int,
        plan_id: int,
    ) -> dict | None:

        row = db.execute(
            """
            SELECT timetable_id, generated_at, is_selected
            FROM TIMETABLE
            WHERE timetable_id = ?
              AND plan_id = ?
            """,
            (timetable_id, plan_id),
        ).fetchone()

        return dict(row) if row is not None else None

    def delete_timetable(
        self,
        db: sqlite3.Connection,
        timetable_id: int,
        plan_id: int,
    ) -> int:

        cursor = db.execute(
            """
            DELETE FROM TIMETABLE
            WHERE timetable_id = ?
              AND plan_id = ?
            """,
            (timetable_id, plan_id),
        )

        return cursor.rowcount

    def clear_selected_timetables(
        self,
        db: sqlite3.Connection,
        plan_id: int,
    ) -> None:

        db.execute(
            """
            UPDATE TIMETABLE
            SET is_selected = 0
            WHERE plan_id = ?
            """,
            (plan_id,),
        )

    def select_timetable(
        self,
        db: sqlite3.Connection,
        timetable_id: int,
        plan_id: int,
    ) -> None:

        db.execute(
            """
            UPDATE TIMETABLE
            SET is_selected = 1
            WHERE timetable_id = ?
              AND plan_id = ?
            """,
            (timetable_id, plan_id),
        )

    def delete_other_timetables(
        self,
        db: sqlite3.Connection,
        plan_id: int,
        selected_timetable_id: int,
    ) -> int:

        cursor = db.execute(
            """
            DELETE FROM TIMETABLE
            WHERE plan_id = ?
              AND timetable_id <> ?
            """,
            (plan_id, selected_timetable_id),
        )

        return cursor.rowcount
