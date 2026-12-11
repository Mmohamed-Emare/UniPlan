import sqlite3


class SemesterRepository:
    """Database operations for academic semester management."""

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

    def insert_semester(
        self,
        db: sqlite3.Connection,
        values: dict[str, str],
    ) -> None:
        db.execute(
            """
            INSERT INTO SEMESTER (
                code,
                name,
                start_date,
                end_date,
                is_current
            )
            VALUES (?, ?, ?, ?, 0)
            """,
            (
                values["code"],
                values["name"],
                values["start_date"],
                values["end_date"],
            ),
        )

    def update_semester(
        self,
        db: sqlite3.Connection,
        semester_id: int,
        values: dict[str, str],
    ) -> None:
        db.execute(
            """
            UPDATE SEMESTER
            SET
                code = ?,
                name = ?,
                start_date = ?,
                end_date = ?
            WHERE semester_id = ?
            """,
            (
                values["code"],
                values["name"],
                values["start_date"],
                values["end_date"],
                semester_id,
            ),
        )

    def clear_current_semester(
        self,
        db: sqlite3.Connection,
    ) -> None:
        db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )

    def mark_current_semester(
        self,
        db: sqlite3.Connection,
        semester_id: int,
    ) -> None:
        db.execute(
            """
            UPDATE SEMESTER
            SET is_current = 1
            WHERE semester_id = ?
            """,
            (semester_id,),
        )
