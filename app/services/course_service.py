from dataclasses import replace
from datetime import datetime
import sqlite3

from app.models.course import (
    Course,
    CourseCatalogData,
    CourseDetailsData,
    CoursePlanOperationResult,
)
from app.repositories.course_repository import CourseRepository


class CourseService:
    """
    Contains course catalog and student planning business workflows.

    Validation and orchestration are handled here.
    SQL statements and transactions remain in CourseRepository.
    """

    def __init__(self, course_repository: CourseRepository):
        self.course_repository = course_repository

    # --------------------------------------------------------
    # Shared helpers
    # --------------------------------------------------------

    @staticmethod
    def _text(value) -> str:
        return (value or "").strip()

    @staticmethod
    def _now() -> str:
        """Preserve the existing local timestamp format."""
        return datetime.now().isoformat(timespec="seconds")

    # --------------------------------------------------------
    # Authorization support
    # --------------------------------------------------------

    def has_student_profile(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> bool:

        return self.course_repository.has_student_profile(
            db,
            student_id,
        )

    # --------------------------------------------------------
    # Course catalog
    # --------------------------------------------------------

    def get_catalog(
        self,
        db: sqlite3.Connection,
        query_params,
    ) -> CourseCatalogData:

        search_query = self._text(
            query_params.get("q", "")
        )

        selected_department = self._text(
            query_params.get("department", "")
        )

        current_semester = (
            self.course_repository.get_current_semester(db)
        )

        semester_id = (
            current_semester.semester_id
            if current_semester is not None
            else None
        )

        departments = self.course_repository.list_departments(db)

        courses = self.course_repository.list_catalog_courses(
            db,
            semester_id,
            search_query,
            selected_department,
        )

        course_ids = [
            course.course_id
            for course in courses
        ]

        sections_by_course = {
            course_id: []
            for course_id in course_ids
        }

        prerequisites_by_course = {
            course_id: []
            for course_id in course_ids
        }

        if semester_id is not None and course_ids:
            catalog_sections = (
                self.course_repository.list_catalog_sections(
                    db,
                    course_ids,
                    semester_id,
                )
            )

            for section in catalog_sections:
                sections_by_course[section.course_id].append(section)

        if course_ids:
            prerequisites_by_course = (
                self.course_repository.list_catalog_prerequisites(
                    db,
                    course_ids,
                )
            )

        courses = [
            replace(
                course,
                sections=sections_by_course[course.course_id],
                prerequisites=prerequisites_by_course[
                    course.course_id
                ],
            )
            for course in courses
        ]

        total_courses = len(courses)

        total_sections = sum(
            course.section_count
            for course in courses
        )

        available_sections = sum(
            course.available_section_count
            for course in courses
        )

        return CourseCatalogData(
            courses=courses,
            departments=departments,
            current_semester=current_semester,
            search_query=search_query,
            selected_department=selected_department,
            total_courses=total_courses,
            total_sections=total_sections,
            available_sections=available_sections,
        )

    # --------------------------------------------------------
    # Course details
    # --------------------------------------------------------

    def get_course_details(
        self,
        db: sqlite3.Connection,
        course_id: int,
        student_id: int,
    ) -> CourseDetailsData | None:

        course = self.course_repository.get_active_course(
            db,
            course_id,
        )

        if course is None:
            return None

        current_semester = (
            self.course_repository.get_current_semester(db)
        )

        prerequisites = (
            self.course_repository.list_course_prerequisites(
                db,
                course_id,
            )
        )

        sections = []
        planned_section_ids = set()

        if current_semester is not None:
            semester_id = current_semester.semester_id

            sections = (
                self.course_repository.list_active_sections(
                    db,
                    course_id,
                    semester_id,
                )
            )

            section_ids = [
                section.section_id
                for section in sections
            ]

            meetings = (
                self.course_repository.list_section_meetings(
                    db,
                    section_ids,
                )
            )

            meetings_by_section = {
                section_id: []
                for section_id in section_ids
            }

            for meeting in meetings:
                meetings_by_section[meeting.section_id].append(
                    meeting
                )

            sections = [
                replace(
                    section,
                    meetings=meetings_by_section[section.section_id],
                )
                for section in sections
            ]

            if self.course_repository.has_student_profile(
                db,
                student_id,
            ):
                plan_id = (
                    self.course_repository.get_student_plan_id(
                        db,
                        student_id,
                        semester_id,
                    )
                )

                if plan_id is not None:
                    planned_section_ids = (
                        self.course_repository.list_plan_section_ids(
                            db,
                            plan_id,
                        )
                    )

        return CourseDetailsData(
            course=course,
            current_semester=current_semester,
            prerequisites=prerequisites,
            sections=sections,
            planned_section_ids=planned_section_ids,
        )

    # --------------------------------------------------------
    # Schedule conflict validation
    # --------------------------------------------------------

    @staticmethod
    def _has_schedule_conflict(
        candidate_meetings,
        existing_meetings,
    ) -> bool:
        """
        Check whether any candidate meeting overlaps an existing one.

        The comparison intentionally preserves the original rule:
        same weekday and start < other end and end > other start.
        Back-to-back meetings are therefore allowed.
        """

        for candidate in candidate_meetings:
            for existing in existing_meetings:
                same_day = (
                    candidate.day_of_week
                    == existing.day_of_week
                )

                overlaps = (
                    existing.start_time < candidate.end_time
                    and existing.end_time > candidate.start_time
                )

                if same_day and overlaps:
                    return True

        return False

    # --------------------------------------------------------
    # Add a section to My Plan
    # --------------------------------------------------------

    def add_section_to_plan(
        self,
        db: sqlite3.Connection,
        student_id: int,
        course_id: int,
        section_id: int,
    ) -> CoursePlanOperationResult:
        """
        Validate and add one section to the student's current plan.

        All validation queries and writes run inside one repository
        transaction so another writer cannot change the plan midway.
        """

        repository = self.course_repository

        with repository.transaction(db):

            if not repository.has_student_profile(
                db,
                student_id,
            ):
                return CoursePlanOperationResult("student_only")

            current_semester = repository.get_current_semester(db)

            if current_semester is None:
                return CoursePlanOperationResult("no_semester")

            semester_id = current_semester.semester_id

            section = repository.get_planning_section(
                db,
                section_id,
                course_id,
                semester_id,
            )

            if section is None:
                return CoursePlanOperationResult("invalid_section")

            plan_id = repository.get_student_plan_id(
                db,
                student_id,
                semester_id,
            )

            # A student can select only one section of a course.
            if (
                plan_id is not None
                and repository.course_already_in_plan(
                    db,
                    plan_id,
                    course_id,
                )
            ):
                return CoursePlanOperationResult("already_planned")

            # Every listed prerequisite must have a PASSED attempt.
            missing_prerequisites = (
                repository.list_missing_prerequisites(
                    db,
                    course_id,
                    student_id,
                )
            )

            if missing_prerequisites:
                return CoursePlanOperationResult("prerequisite")

            # Capacity figures are simulated demo data.
            if section.enrolled_count >= section.capacity:
                return CoursePlanOperationResult("full")

            # Compare meeting times against the student's current plan.
            if plan_id is not None:
                existing_section_ids = (
                    repository.list_plan_section_ids(
                        db,
                        plan_id,
                    )
                )

                existing_meetings = (
                    repository.list_section_meetings(
                        db,
                        sorted(existing_section_ids),
                    )
                )

                candidate_meetings = (
                    repository.list_section_meetings(
                        db,
                        [section_id],
                    )
                )

                if self._has_schedule_conflict(
                    candidate_meetings,
                    existing_meetings,
                ):
                    return CoursePlanOperationResult("conflict")

            # Create the plan only after every validation succeeds.
            now = self._now()

            if plan_id is None:
                plan_id = repository.create_student_plan(
                    db,
                    student_id,
                    semester_id,
                    now,
                )

            repository.add_plan_section(
                db,
                plan_id,
                section_id,
            )

            repository.update_plan_timestamp(
                db,
                plan_id,
                now,
            )

        return CoursePlanOperationResult("added")

    # --------------------------------------------------------
    # Remove a section from My Plan
    # --------------------------------------------------------

    def remove_section_from_plan(
        self,
        db: sqlite3.Connection,
        student_id: int,
        course_id: int,
        section_id: int,
    ) -> CoursePlanOperationResult:

        repository = self.course_repository

        with repository.transaction(db):

            if not repository.has_student_profile(
                db,
                student_id,
            ):
                return CoursePlanOperationResult("student_only")

            current_semester = repository.get_current_semester(db)

            if current_semester is None:
                return CoursePlanOperationResult("no_semester")

            plan_id = repository.get_student_plan_id(
                db,
                student_id,
                current_semester.semester_id,
            )

            if plan_id is None:
                return CoursePlanOperationResult("not_planned")

            removed = repository.remove_plan_section(
                db,
                plan_id,
                section_id,
                course_id,
            )

            if not removed:
                return CoursePlanOperationResult("not_planned")

            repository.update_plan_timestamp(
                db,
                plan_id,
                self._now(),
            )

        return CoursePlanOperationResult("removed")
