import sqlite3
from collections.abc import Mapping
from datetime import date
from typing import Any

from app.models.semester import (
    SemesterOperationResult,
    SemesterPage,
)
from app.repositories.semester_repository import (
    SemesterRepository,
)


class SemesterService:
    """Coordinates semester validation and management operations."""

    def __init__(
        self,
        semester_repository: SemesterRepository,
    ):
        self.semester_repository = semester_repository

    def get_semesters(
        self,
        db: sqlite3.Connection,
    ) -> SemesterPage:
        return SemesterPage(
            semesters=self.semester_repository.list_semesters(db)
        )

    @staticmethod
    def _read_semester_form(
        form: Mapping[str, Any],
    ) -> tuple[dict[str, str] | None, str | None]:
        code = (form.get("code") or "").strip().upper()
        name = (form.get("name") or "").strip()
        start_text = (form.get("start_date") or "").strip()
        end_text = (form.get("end_date") or "").strip()

        if not code or not name or not start_text or not end_text:
            return None, "All semester fields are required."

        if len(code) > 30 or len(name) > 100:
            return None, "Semester code or name is too long."

        try:
            start_date = date.fromisoformat(start_text)
            end_date = date.fromisoformat(end_text)
        except ValueError:
            return None, "Enter valid semester dates."

        if end_date <= start_date:
            return None, "The semester end date must be after its start date."

        return {
            "code": code,
            "name": name,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }, None

    def create_semester(
        self,
        db: sqlite3.Connection,
        form: Mapping[str, Any],
    ) -> SemesterOperationResult:
        values, error = self._read_semester_form(form)

        if error:
            return SemesterOperationResult(
                status="invalid",
                message=error,
            )

        try:
            self.semester_repository.insert_semester(db, values)
            db.commit()

            return SemesterOperationResult(
                status="created",
                message="Semester created successfully.",
            )

        except sqlite3.IntegrityError:
            db.rollback()

            return SemesterOperationResult(
                status="error",
                message=(
                    "The semester could not be created. "
                    "Its code may already exist."
                ),
            )

    def update_semester(
        self,
        db: sqlite3.Connection,
        semester_id: int,
        form: Mapping[str, Any],
    ) -> SemesterOperationResult:
        values, error = self._read_semester_form(form)

        if error:
            return SemesterOperationResult(
                status="invalid",
                message=error,
            )

        repository = self.semester_repository

        if not repository.semester_exists(db, semester_id):
            return SemesterOperationResult(
                status="not_found",
                message="The selected semester was not found.",
            )

        try:
            repository.update_semester(
                db,
                semester_id,
                values,
            )
            db.commit()

            return SemesterOperationResult(
                status="updated",
                message="Semester updated successfully.",
            )

        except sqlite3.IntegrityError:
            db.rollback()

            return SemesterOperationResult(
                status="error",
                message=(
                    "The semester update was rejected. "
                    "Check its code and dates."
                ),
            )

    def set_current_semester(
        self,
        db: sqlite3.Connection,
        semester_id: int,
    ) -> SemesterOperationResult:
        repository = self.semester_repository

        try:
            db.execute("BEGIN IMMEDIATE")

            if not repository.semester_exists(db, semester_id):
                db.rollback()

                return SemesterOperationResult(
                    status="not_found",
                    message="The selected semester was not found.",
                )

            repository.clear_current_semester(db)
            repository.mark_current_semester(db, semester_id)

            db.commit()

            return SemesterOperationResult(
                status="updated",
                message="Current semester updated successfully.",
            )

        except Exception:
            db.rollback()
            raise
