from datetime import date, datetime, time, timezone
import sqlite3

from app.models.academic_record import (
    AcademicRecordCreationResult,
    AcademicRecordsPage,
)
from app.repositories.academic_record_repository import (
    AcademicRecordRepository,
)


class _InvalidAcademicRecord(Exception):
    """Signals a validation failure that must roll back the transaction."""

    def __init__(self, status: str):
        self.status = status
        super().__init__(status)


class AcademicRecordService:
    """Contains Admin academic-record validation and orchestration."""

    RESULT_STATUSES = {"PASSED", "FAILED"}

    def __init__(
        self,
        academic_record_repository: AcademicRecordRepository,
    ):
        self.academic_record_repository = academic_record_repository

    @staticmethod
    def _optional_int(value) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def get_records_page(
        self,
        db: sqlite3.Connection,
        query_params,
    ) -> AcademicRecordsPage:
        repository = self.academic_record_repository

        students = repository.list_students(db)
        courses = repository.list_courses(db)
        semesters = repository.list_semesters(db)

        student_ids = {
            row["user_id"]
            for row in students
        }
        course_ids = {
            row["course_id"]
            for row in courses
        }
        semester_ids = {
            row["semester_id"]
            for row in semesters
        }

        selected_student_id = self._optional_int(
            query_params.get("student_id")
        )
        selected_course_id = self._optional_int(
            query_params.get("course_id")
        )
        selected_semester_id = self._optional_int(
            query_params.get("semester_id")
        )

        status_filter = (
            query_params.get("status", "ALL").strip().upper()
        )
        search_query = (
            query_params.get("q", "").strip()[:100]
        )

        if selected_student_id not in student_ids:
            selected_student_id = None

        if selected_course_id not in course_ids:
            selected_course_id = None

        if selected_semester_id not in semester_ids:
            selected_semester_id = None

        if status_filter not in self.RESULT_STATUSES | {"ALL"}:
            status_filter = "ALL"

        records = repository.list_records(
            db,
            selected_student_id=selected_student_id,
            selected_course_id=selected_course_id,
            selected_semester_id=selected_semester_id,
            status_filter=status_filter,
            search_query=search_query,
        )

        record_stats = repository.get_record_stats(db)
        today_utc = datetime.now(timezone.utc).date().isoformat()

        return AcademicRecordsPage(
            students=students,
            courses=courses,
            semesters=semesters,
            records=records,
            record_stats=record_stats,
            selected_student_id=selected_student_id,
            selected_course_id=selected_course_id,
            selected_semester_id=selected_semester_id,
            status_filter=status_filter,
            search_query=search_query,
            today_utc=today_utc,
        )

    def create_academic_record(
        self,
        db: sqlite3.Connection,
        *,
        student_id,
        course_id,
        semester_id,
        completion_status: str,
        completed_date_value: str,
    ) -> AcademicRecordCreationResult:
        student_id = self._optional_int(student_id)
        course_id = self._optional_int(course_id)
        semester_id = self._optional_int(semester_id)

        if None in (student_id, course_id, semester_id):
            return AcademicRecordCreationResult("invalid_selection")

        completion_status = (
            completion_status or ""
        ).strip().upper()

        if completion_status not in self.RESULT_STATUSES:
            return AcademicRecordCreationResult("invalid_status")

        try:
            completed_date = date.fromisoformat(
                (completed_date_value or "").strip()
            )
        except (TypeError, ValueError):
            return AcademicRecordCreationResult("invalid_date")

        today_utc = datetime.now(timezone.utc).date()

        if completed_date > today_utc:
            return AcademicRecordCreationResult("future_date")

        # Keep the selected date and store it as a UTC ISO timestamp.
        completed_at = datetime.combine(
            completed_date,
            time.min,
            tzinfo=timezone.utc,
        ).isoformat(timespec="seconds")

        repository = self.academic_record_repository

        try:
            with repository.transaction(db):
                student = repository.get_student(db, student_id)

                if student is None:
                    raise _InvalidAcademicRecord("invalid_student")

                course = repository.get_course(db, course_id)

                if course is None:
                    raise _InvalidAcademicRecord("invalid_course")

                semester = repository.get_semester(db, semester_id)

                if semester is None:
                    raise _InvalidAcademicRecord("invalid_semester")

                completion_id = repository.create_record(
                    db,
                    student_id=student_id,
                    course_id=course_id,
                    semester_id=semester_id,
                    completion_status=completion_status,
                    completed_at=completed_at,
                )

        except _InvalidAcademicRecord as error:
            return AcademicRecordCreationResult(error.status)

        except sqlite3.IntegrityError:
            return AcademicRecordCreationResult("integrity_error")

        return AcademicRecordCreationResult(
            status="created",
            completion_status=completion_status,
            completion_id=completion_id,
            student_id=student_id,
            course_id=course_id,
            semester_id=semester_id,
            student_name=student["full_name"],
            course_code=course["course_code"],
        )
