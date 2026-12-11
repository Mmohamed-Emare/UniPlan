import sqlite3
from datetime import datetime
from collections.abc import Mapping
from typing import Any

from app.models.course_offering import (
    CourseOfferingOperationResult,
    CourseOfferingsPage,
)
from app.repositories.course_offering_repository import (
    CourseOfferingRepository,
)


class CourseOfferingService:
    """Business logic for course offerings and section management."""

    DAYS = (
        "SATURDAY",
        "SUNDAY",
        "MONDAY",
        "TUESDAY",
        "WEDNESDAY",
        "THURSDAY",
        "FRIDAY",
    )

    def __init__(
        self,
        offering_repository: CourseOfferingRepository,
    ):
        self.offering_repository = offering_repository

    @staticmethod
    def _optional_int(value: Any) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _read_section_form(
        form: Mapping[str, Any],
    ) -> tuple[dict[str, Any] | None, str | None]:
        section_code = (
            (form.get("section_code") or "").strip().upper()
        )
        capacity_text = (form.get("capacity") or "").strip()

        if not section_code or not capacity_text:
            return None, "Section code and capacity are required."

        if len(section_code) > 20:
            return None, "Section code cannot exceed 20 characters."

        if any(character.isspace() for character in section_code):
            return None, "Section code cannot contain spaces."

        try:
            capacity = int(capacity_text)
        except (TypeError, ValueError):
            return None, "Capacity must be a whole number."

        if capacity <= 0:
            return None, "Capacity must be greater than zero."

        return {
            "section_code": section_code,
            "capacity": capacity,
        }, None

    def get_offerings_page(
        self,
        db: sqlite3.Connection,
        course_id: int,
        requested_semester_id: Any = None,
    ) -> CourseOfferingsPage | None:
        repository = self.offering_repository

        course = repository.get_course(db, course_id)

        if course is None:
            return None

        semesters = repository.list_semesters(db)

        selected_semester_id = self._optional_int(
            requested_semester_id
        )

        valid_semester_ids = {
            semester["semester_id"]
            for semester in semesters
        }

        if selected_semester_id not in valid_semester_ids:
            current_semester = next(
                (
                    semester
                    for semester in semesters
                    if semester["is_current"]
                ),
                None,
            )

            if current_semester is None and semesters:
                current_semester = semesters[0]

            selected_semester_id = (
                current_semester["semester_id"]
                if current_semester is not None
                else None
            )

        selected_semester = next(
            (
                semester
                for semester in semesters
                if semester["semester_id"] == selected_semester_id
            ),
            None,
        )

        components = repository.list_course_components(
            db,
            course_id,
        )

        sections = []

        if selected_semester_id is not None:
            sections = repository.list_course_sections(
                db,
                course_id,
                selected_semester_id,
            )

        return CourseOfferingsPage(
            course=course,
            semesters=semesters,
            selected_semester=selected_semester,
            components=components,
            sections=sections,
            days=self.DAYS,
        )

    def create_section(
        self,
        db: sqlite3.Connection,
        course_id: int,
        form: Mapping[str, Any],
    ) -> CourseOfferingOperationResult:
        repository = self.offering_repository

        semester_id = self._optional_int(
            form.get("semester_id")
        )
        component_id = self._optional_int(
            form.get("component_id")
        )

        values, error = self._read_section_form(form)

        if error:
            return CourseOfferingOperationResult(
                status="invalid",
                message=error,
                semester_id=semester_id,
            )

        if semester_id is None or component_id is None:
            return CourseOfferingOperationResult(
                status="invalid",
                message="Select a semester and course component.",
                semester_id=semester_id,
            )

        course = repository.get_course_status(
            db,
            course_id,
        )

        if course is None:
            return CourseOfferingOperationResult(
                status="not_found",
                message="The selected course was not found.",
                semester_id=semester_id,
            )

        if not course["is_active"]:
            return CourseOfferingOperationResult(
                status="inactive_course",
                message=(
                    "New offerings cannot be created "
                    "for an inactive course."
                ),
                semester_id=semester_id,
            )

        semester_exists = repository.semester_exists(
            db,
            semester_id,
        )

        component_exists = repository.component_belongs_to_course(
            db,
            component_id,
            course_id,
        )

        if not semester_exists or not component_exists:
            return CourseOfferingOperationResult(
                status="invalid",
                message="The selected semester or component is invalid.",
                semester_id=semester_id,
            )

        if repository.section_code_exists(
            db,
            course_id,
            semester_id,
            values["section_code"],
        ):
            return CourseOfferingOperationResult(
                status="duplicate",
                message=(
                    "This section code is already used by this course "
                    "in the selected semester. Use a different code, "
                    "even when choosing another component."
                ),
                semester_id=semester_id,
            )

        try:
            repository.insert_section(
                db,
                course_id,
                semester_id,
                component_id,
                values,
            )

            db.commit()

            return CourseOfferingOperationResult(
                status="created",
                message="Course section created successfully.",
                semester_id=semester_id,
            )

        except sqlite3.IntegrityError:
            db.rollback()

            return CourseOfferingOperationResult(
                status="error",
                message=(
                    "The section could not be created because "
                    "a database constraint was violated."
                ),
                semester_id=semester_id,
            )

    def update_section(
        self,
        db: sqlite3.Connection,
        course_id: int,
        section_id: int,
        form: Mapping[str, Any],
    ) -> CourseOfferingOperationResult:
        repository = self.offering_repository

        values, error = self._read_section_form(form)

        requested_semester_id = self._optional_int(
            form.get("semester_id")
        )

        if error:
            return CourseOfferingOperationResult(
                status="invalid",
                message=error,
                semester_id=requested_semester_id,
            )

        section = repository.get_section_for_update(
            db,
            section_id,
            course_id,
        )

        if section is None:
            return CourseOfferingOperationResult(
                status="not_found",
                message="The selected section was not found.",
                semester_id=requested_semester_id,
            )

        section_semester_id = section["semester_id"]

        if values["capacity"] < section["enrolled_count"]:
            return CourseOfferingOperationResult(
                status="invalid",
                message=(
                    "Capacity cannot be lower than "
                    "the current enrolled count."
                ),
                semester_id=section_semester_id,
            )

        if repository.section_code_exists(
            db,
            course_id,
            section_semester_id,
            values["section_code"],
            exclude_section_id=section_id,
        ):
            return CourseOfferingOperationResult(
                status="duplicate",
                message=(
                    "This section code is already used by "
                    "another section of this course."
                ),
                semester_id=section_semester_id,
            )

        try:
            repository.update_section(
                db,
                course_id,
                section_id,
                values,
            )

            db.commit()

            return CourseOfferingOperationResult(
                status="updated",
                message="Section updated successfully.",
                semester_id=section_semester_id,
            )

        except sqlite3.IntegrityError:
            db.rollback()

            return CourseOfferingOperationResult(
                status="error",
                message=(
                    "The section update was rejected "
                    "by a database constraint."
                ),
                semester_id=section_semester_id,
            )

    def toggle_section_status(
        self,
        db: sqlite3.Connection,
        course_id: int,
        section_id: int,
    ) -> CourseOfferingOperationResult:
        repository = self.offering_repository

        section = repository.get_section_for_status(
            db,
            section_id,
            course_id,
        )

        if section is None:
            return CourseOfferingOperationResult(
                status="not_found",
                message="The selected section was not found.",
            )

        new_status = 0 if section["is_active"] else 1
        semester_id = section["semester_id"]

        if new_status == 0 and repository.is_section_referenced(
            db,
            section_id,
        ):
            return CourseOfferingOperationResult(
                status="referenced",
                message=(
                    "This section is used in a saved student plan or timetable. "
                    "Remove those references before deactivating it."
                ),
                semester_id=semester_id,
            )

        repository.update_section_status(
            db,
            course_id,
            section_id,
            new_status,
        )
        db.commit()

        if new_status:
            message = "Section activated successfully."
            status = "activated"
        else:
            message = "Section deactivated successfully."
            status = "deactivated"

        return CourseOfferingOperationResult(
            status=status,
            message=message,
            semester_id=semester_id,
        )


    MEETING_DAYS = {
        "SATURDAY",
        "SUNDAY",
        "MONDAY",
        "TUESDAY",
        "WEDNESDAY",
        "THURSDAY",
        "FRIDAY",
    }

    @classmethod
    def _read_meeting_form(
        cls,
        form: Mapping[str, Any],
    ) -> tuple[dict[str, Any] | None, str | None]:
        day = (form.get("day_of_week") or "").strip().upper()
        start_text = (form.get("start_time") or "").strip()
        end_text = (form.get("end_time") or "").strip()
        location = (form.get("location") or "").strip() or None

        if day not in cls.MEETING_DAYS:
            return None, "Select a valid day of the week."

        if not start_text or not end_text:
            return None, "Meeting start and end times are required."

        try:
            start_value = datetime.strptime(start_text, "%H:%M").time()
            end_value = datetime.strptime(end_text, "%H:%M").time()
        except ValueError:
            return None, "Enter meeting times in HH:MM format."

        if start_value.strftime("%H:%M") != start_text:
            return None, "Enter the start time in HH:MM format."

        if end_value.strftime("%H:%M") != end_text:
            return None, "Enter the end time in HH:MM format."

        if end_value <= start_value:
            return None, "Meeting end time must be after its start time."

        if location and len(location) > 150:
            return None, "Meeting location cannot exceed 150 characters."

        return {
            "day_of_week": day,
            "start_time": start_text,
            "end_time": end_text,
            "location": location,
        }, None

    def create_section_meeting(
        self,
        db: sqlite3.Connection,
        course_id: int,
        section_id: int,
        form: Mapping[str, Any],
    ) -> CourseOfferingOperationResult:
        repository = self.offering_repository

        section = repository.get_section_for_meeting(
            db,
            section_id,
            course_id,
        )

        if section is None:
            return CourseOfferingOperationResult(
                status="not_found",
                message="The selected section was not found.",
            )

        semester_id = section["semester_id"]

        if repository.is_section_referenced(db, section_id):
            return CourseOfferingOperationResult(
                status="referenced",
                message=(
                    "This section is referenced by a saved student plan or timetable. "
                    "A new meeting cannot be added until those references are removed."
                ),
                semester_id=semester_id,
            )

        values, error = self._read_meeting_form(form)

        if error:
            return CourseOfferingOperationResult(
                status="invalid",
                message=error,
                semester_id=semester_id,
            )

        if repository.meeting_overlaps(
            db,
            section_id,
            values["day_of_week"],
            values["start_time"],
            values["end_time"],
        ):
            return CourseOfferingOperationResult(
                status="overlap",
                message=(
                    "This meeting overlaps another meeting "
                    "of the same section."
                ),
                semester_id=semester_id,
            )

        try:
            repository.insert_section_meeting(
                db,
                section_id,
                values,
            )
            db.commit()

            return CourseOfferingOperationResult(
                status="created",
                message="Section meeting created successfully.",
                semester_id=semester_id,
            )

        except sqlite3.IntegrityError:
            db.rollback()

            return CourseOfferingOperationResult(
                status="error",
                message=(
                    "The meeting could not be created because "
                    "a database constraint was violated."
                ),
                semester_id=semester_id,
            )


    def update_section_meeting(
        self,
        db: sqlite3.Connection,
        course_id: int,
        section_id: int,
        meeting_id: int,
        form: Mapping[str, Any],
    ) -> CourseOfferingOperationResult:
        repository = self.offering_repository

        meeting = repository.get_meeting_for_update(
            db,
            course_id,
            section_id,
            meeting_id,
        )

        if meeting is None:
            return CourseOfferingOperationResult(
                status="not_found",
                message="The selected meeting was not found.",
            )

        semester_id = meeting["semester_id"]

        if repository.is_section_referenced(db, section_id):
            return CourseOfferingOperationResult(
                status="referenced",
                message=(
                    "This section is referenced by a saved student plan or timetable. "
                    "Its meeting cannot be changed until those references are removed."
                ),
                semester_id=semester_id,
            )

        values, error = self._read_meeting_form(form)

        if error:
            return CourseOfferingOperationResult(
                status="invalid",
                message=error,
                semester_id=semester_id,
            )

        if repository.meeting_overlaps(
            db,
            section_id,
            values["day_of_week"],
            values["start_time"],
            values["end_time"],
            excluded_meeting_id=meeting_id,
        ):
            return CourseOfferingOperationResult(
                status="overlap",
                message=(
                    "This meeting overlaps another meeting "
                    "of the same section."
                ),
                semester_id=semester_id,
            )

        try:
            repository.update_section_meeting(
                db,
                section_id,
                meeting_id,
                values,
            )
            db.commit()

            return CourseOfferingOperationResult(
                status="updated",
                message="Section meeting updated successfully.",
                semester_id=semester_id,
            )

        except sqlite3.IntegrityError:
            db.rollback()

            return CourseOfferingOperationResult(
                status="error",
                message=(
                    "The meeting update was rejected "
                    "by a database constraint."
                ),
                semester_id=semester_id,
            )


    def remove_section_meeting(
        self,
        db: sqlite3.Connection,
        course_id: int,
        section_id: int,
        meeting_id: int,
    ) -> CourseOfferingOperationResult:
        repository = self.offering_repository

        section = repository.get_section_for_removal(
            db,
            section_id,
            course_id,
        )

        if section is None:
            return CourseOfferingOperationResult(
                status="section_not_found",
                message="The selected section was not found.",
            )

        semester_id = section["semester_id"]

        if not repository.section_meeting_exists(
            db,
            meeting_id,
            section_id,
        ):
            return CourseOfferingOperationResult(
                status="meeting_not_found",
                message="The selected meeting was not found.",
                semester_id=semester_id,
            )

        if repository.is_section_referenced(db, section_id):
            return CourseOfferingOperationResult(
                status="referenced",
                message=(
                    "This section is referenced by a saved student plan or timetable. "
                    "Its meeting cannot be removed."
                ),
                semester_id=semester_id,
            )

        meeting_count = repository.count_section_meetings(
            db,
            section_id,
        )

        if section["is_active"] and meeting_count <= 1:
            return CourseOfferingOperationResult(
                status="last_meeting",
                message=(
                    "The last meeting of an active section cannot be removed. "
                    "Deactivate the section first if it should no longer be offered."
                ),
                semester_id=semester_id,
            )

        repository.delete_section_meeting(
            db,
            meeting_id,
            section_id,
        )
        db.commit()

        return CourseOfferingOperationResult(
            status="removed",
            message="Section meeting removed successfully.",
            semester_id=semester_id,
        )
