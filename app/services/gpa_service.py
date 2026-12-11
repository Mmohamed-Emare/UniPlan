from collections.abc import Mapping
from datetime import datetime, timezone
import math
import sqlite3

from app.models.gpa import (
    GPAEntry,
    GPACalculatorData,
    GPAEntryInput,
    GPARemoveInput,
    GPAScale,
    GPASummary,
)
from app.repositories.gpa_repository import GPARepository


class GPAService:
    """
    Contains GPA calculation rules and application workflows.

    This service is shared by the Student GPA Calculator
    and Administrator GPA Scale Management.

    SQL and transaction management remain inside GPARepository.
    """

    def __init__(self, repository: GPARepository):
        self.repository = repository

    # --------------------------------------------------------
    # Common helpers
    # --------------------------------------------------------

    @staticmethod
    def parse_int(value) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _text(value) -> str:
        return (value or "").strip()

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )

    # --------------------------------------------------------
    # Authorization support
    # --------------------------------------------------------

    def has_student_profile(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> bool:

        return self.repository.has_student_profile(
            db,
            student_id,
        )

    # --------------------------------------------------------
    # GPA calculation
    # --------------------------------------------------------

    @staticmethod
    def calculate_gpa(entries) -> GPASummary:
        """
        Calculate weighted GPA using positive attempted credits.

        Formula:
            GPA = Sum(credits * grade_points) / Sum(credits)

        Entries with zero or negative credits do not contribute.
        """

        weighted_points = 0.0
        total_credits = 0.0

        for entry in entries:
            credits = float(entry.credits or 0)
            grade_points = float(entry.grade_points)

            if credits > 0:
                weighted_points += credits * grade_points
                total_credits += credits

        gpa = (
            weighted_points / total_credits
            if total_credits > 0
            else None
        )

        return GPASummary(
            gpa=gpa,
            credits=total_credits,
            weighted_points=weighted_points,
        )

    @staticmethod
    def _latest_entries(entries) -> list[GPAEntry]:
        """
        Keep the newest record for each course and semester.

        GPARepository already orders entries by:
        created_at DESC, gpa_entry_id DESC.
        """

        latest = {}

        for entry in entries:
            key = (
                entry.course_id,
                entry.semester_id,
            )

            if key not in latest:
                latest[key] = entry

        return list(latest.values())

    # --------------------------------------------------------
    # Student GPA calculator
    # --------------------------------------------------------

    def build_calculator(
        self,
        db: sqlite3.Connection,
        student_id: int,
        requested_semester_value,
    ) -> GPACalculatorData:
        """Build all data and calculations required by the GPA View."""

        semesters = self.repository.list_semesters(db)
        courses = self.repository.list_active_courses(db)
        grade_scales = self.repository.list_grade_scales(db)

        requested_semester_id = self.parse_int(
            requested_semester_value
        )

        available_semester_ids = {
            semester.semester_id
            for semester in semesters
        }

        if requested_semester_id in available_semester_ids:
            selected_semester_id = requested_semester_id

        else:
            current_semester = next(
                (
                    semester
                    for semester in semesters
                    if semester.is_current
                ),
                None,
            )

            if current_semester is None and semesters:
                current_semester = semesters[0]

            selected_semester_id = (
                current_semester.semester_id
                if current_semester is not None
                else None
            )

        selected_semester = next(
            (
                semester
                for semester in semesters
                if semester.semester_id == selected_semester_id
            ),
            None,
        )

        all_entries = self._latest_entries(
            self.repository.list_student_entries(
                db,
                student_id,
            )
        )

        semester_entries = [
            entry
            for entry in all_entries
            if entry.semester_id == selected_semester_id
        ]

        semester_entries.sort(
            key=lambda item: item.course_code or ""
        )

        semester_summary = self.calculate_gpa(
            semester_entries
        )

        cumulative_summary = self.calculate_gpa(
            all_entries
        )

        return GPACalculatorData(
            semesters=semesters,
            courses=courses,
            grade_scales=grade_scales,
            selected_semester=selected_semester,
            selected_semester_id=selected_semester_id,
            entries=semester_entries,
            semester_summary=semester_summary,
            cumulative_summary=cumulative_summary,
            grade_scale_available=bool(grade_scales),
        )

    # --------------------------------------------------------
    # Student GPA entry validation
    # --------------------------------------------------------

    def validate_entry_form(
        self,
        db: sqlite3.Connection,
        form_data: Mapping,
    ) -> tuple[GPAEntryInput | None, str | None]:
        """
        Validate the course, semester, input type and selected grade.

        Returns:
            (GPAEntryInput, None) when valid.
            (None, error_message) when invalid.
        """

        course_id = self.parse_int(
            form_data.get("course_id")
        )

        semester_id = self.parse_int(
            form_data.get("semester_id")
        )

        input_type = self._text(
            form_data.get("input_type", "")
        ).upper()

        if course_id is None or semester_id is None:
            return (
                None,
                "Select a valid course and semester.",
            )

        if input_type not in {"NUMERIC", "LETTER"}:
            return (
                None,
                "Select a valid grade input type.",
            )

        # Verify the course before validating the grade.
        course = self.repository.get_active_course(
            db,
            course_id,
        )

        if course is None:
            return (
                None,
                "The selected course does not exist or is inactive.",
            )

        # Verify the semester.
        semester = self.repository.get_semester(
            db,
            semester_id,
        )

        if semester is None:
            return (
                None,
                "The selected semester does not exist.",
            )

        numeric_score = None
        grade_scale_id = None

        # ----------------------------------------------------
        # Numeric input
        # ----------------------------------------------------

        if input_type == "NUMERIC":

            raw_score = self._text(
                form_data.get("numeric_score", "")
            )

            try:
                numeric_score = float(raw_score)

            except (TypeError, ValueError):
                return (
                    None,
                    "Enter a valid numeric score.",
                )

            if (
                not math.isfinite(numeric_score)
                or numeric_score < 0
                or numeric_score > 100
                or abs(
                    numeric_score - round(numeric_score, 2)
                ) > 1e-8
            ):
                return (
                    None,
                    "Numeric score must be between 0 and 100, "
                    "with no more than two decimal places.",
                )

            numeric_score = round(numeric_score, 2)

            matching_scale = (
                self.repository.find_grade_scale_for_score(
                    db,
                    numeric_score,
                )
            )

            if matching_scale is None:
                return (
                    None,
                    "No configured GPA scale range matches this score. "
                    "Contact the administrator.",
                )

            grade_scale_id = matching_scale.grade_scale_id

        # ----------------------------------------------------
        # Letter input
        # ----------------------------------------------------

        else:

            grade_scale_id = self.parse_int(
                form_data.get("grade_scale_id")
            )

            if grade_scale_id is None:
                return (
                    None,
                    "Select a valid letter grade.",
                )

            grade = self.repository.get_grade_scale(
                db,
                grade_scale_id,
            )

            if grade is None:
                return (
                    None,
                    "The selected grade is not configured.",
                )

        return GPAEntryInput(
            course_id=course_id,
            semester_id=semester_id,
            input_type=input_type,
            numeric_score=numeric_score,
            grade_scale_id=grade_scale_id,
        ), None

    # --------------------------------------------------------
    # Save or update a student's GPA entry
    # --------------------------------------------------------

    def save_entry(
        self,
        db: sqlite3.Connection,
        student_id: int,
        entry_input: GPAEntryInput,
    ) -> tuple[str, str | None]:
        """Create or update the student's latest course-grade entry."""

        entry = GPAEntry(
            gpa_entry_id=None,
            student_id=student_id,
            course_id=entry_input.course_id,
            semester_id=entry_input.semester_id,
            input_type=entry_input.input_type,
            numeric_score=entry_input.numeric_score,
            grade_scale_id=entry_input.grade_scale_id,
            created_at=self._utc_now(),
        )

        return self.repository.save_entry(
            db,
            entry,
        )

    # --------------------------------------------------------
    # Remove GPA entry
    # --------------------------------------------------------

    def validate_remove_form(
        self,
        form_data: Mapping,
    ) -> tuple[GPARemoveInput | None, str | None]:

        course_id = self.parse_int(
            form_data.get("course_id")
        )

        semester_id = self.parse_int(
            form_data.get("semester_id")
        )

        if course_id is None or semester_id is None:
            return (
                None,
                "Invalid GPA entry selection.",
            )

        return GPARemoveInput(
            course_id=course_id,
            semester_id=semester_id,
        ), None

    def remove_entry(
        self,
        db: sqlite3.Connection,
        student_id: int,
        remove_input: GPARemoveInput,
    ) -> bool:

        return self.repository.remove_entry(
            db,
            student_id,
            remove_input.course_id,
            remove_input.semester_id,
        )

    # --------------------------------------------------------
    # Administrator: Grade Scale form validation
    # --------------------------------------------------------

    def validate_grade_scale_form(
        self,
        form_data: Mapping,
    ) -> tuple[GPAScale | None, str | None]:
        """
        Validate the grade label, numeric boundaries and GPA points.

        Numeric ranges must be within 0..100, finite and ordered.
        Overlap and letter-grade uniqueness are enforced by Repository
        operations and database constraints.
        """

        letter_grade = self._text(
            form_data.get("letter_grade", "")
        ).upper()

        min_text = self._text(
            form_data.get("min_score", "")
        )

        max_text = self._text(
            form_data.get("max_score", "")
        )

        points_text = self._text(
            form_data.get("grade_points", "")
        )

        if not all([
            letter_grade,
            min_text,
            max_text,
            points_text,
        ]):
            return None, "All GPA scale fields are required."

        if len(letter_grade) > 10:
            return (
                None,
                "Letter grade cannot exceed 10 characters.",
            )

        try:
            min_score = float(min_text)
            max_score = float(max_text)
            grade_points = float(points_text)

        except (TypeError, ValueError):
            return None, "Enter valid numeric values."

        if not all(map(
            math.isfinite,
            (min_score, max_score, grade_points),
        )):
            return (
                None,
                "All numeric values must be finite.",
            )

        if min_score < 0 or max_score > 100:
            return (
                None,
                "Score ranges must be between 0 and 100.",
            )

        if max_score < min_score:
            return (
                None,
                "Maximum score must be greater than or equal to minimum score.",
            )

        if grade_points < 0:
            return (
                None,
                "Grade points cannot be negative.",
            )

        return GPAScale(
            grade_scale_id=None,
            letter_grade=letter_grade,
            min_score=min_score,
            max_score=max_score,
            grade_points=grade_points,
            usage_count=0,
        ), None

    # --------------------------------------------------------
    # Administrator: Grade Scale management
    # --------------------------------------------------------

    def get_grade_scale_management(
        self,
        db: sqlite3.Connection,
    ) -> list[GPAScale]:

        return self.repository.list_grade_scales(
            db,
            include_usage=True,
        )

    def create_grade_scale(
        self,
        db: sqlite3.Connection,
        scale: GPAScale,
    ) -> tuple[str, str | None]:

        return self.repository.create_grade_scale(
            db,
            scale,
        )

    def update_grade_scale(
        self,
        db: sqlite3.Connection,
        grade_scale_id: int,
        scale: GPAScale,
    ) -> tuple[str, str | None]:

        return self.repository.update_grade_scale(
            db,
            grade_scale_id,
            scale,
        )

    def delete_grade_scale(
        self,
        db: sqlite3.Connection,
        grade_scale_id: int,
    ) -> tuple[str, str | None, int]:

        return self.repository.delete_grade_scale(
            db,
            grade_scale_id,
        )

    def load_demo_scale(
        self,
        db: sqlite3.Connection,
    ) -> bool:

        return self.repository.load_demo_scale(db)
