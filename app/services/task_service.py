from collections.abc import Mapping
from dataclasses import replace
from datetime import date, datetime, timezone
import sqlite3

from app.models.personal_task import (
    PersonalTask,
    TaskFormData,
    TaskWorkspace,
)
from app.repositories.task_repository import TaskRepository


class TaskService:
    """
    Contains personal task business rules and workflow orchestration.

    This service validates incoming data and delegates persistence
    operations to TaskRepository.
    """

    TASK_STATUSES = {
        "TODO",
        "IN_PROGRESS",
        "COMPLETED",
    }

    TASK_PRIORITIES = {
        "LOW",
        "MEDIUM",
        "HIGH",
    }

    def __init__(self, task_repository: TaskRepository):
        self.task_repository = task_repository

    # --------------------------------------------------------
    # Shared normalization helpers
    # --------------------------------------------------------

    @staticmethod
    def _text(value) -> str:
        return (value or "").strip()

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )

    @staticmethod
    def parse_optional_int(value) -> int | None:
        value = (value or "").strip()

        if not value:
            return None

        try:
            number = int(value)
        except (TypeError, ValueError):
            return None

        return number if number > 0 else None

    @staticmethod
    def normalize_status(value) -> str:
        status = (value or "").strip().upper()

        # The database uses TODO while the UI displays Pending.
        if status == "PENDING":
            status = "TODO"

        return status

    # --------------------------------------------------------
    # Student authorization support
    # --------------------------------------------------------

    def has_student_profile(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> bool:

        return self.task_repository.has_student_profile(
            db,
            student_id,
        )

    # --------------------------------------------------------
    # Workspace
    # --------------------------------------------------------

    def get_workspace(
        self,
        db: sqlite3.Connection,
        student_id: int,
        query_params: Mapping,
    ) -> TaskWorkspace:
        """Build the task list, filters, course options, and counts."""

        search_query = self._text(
            query_params.get("q", "")
        )[:100]

        raw_status = self._text(
            query_params.get("status", "")
        ).upper()

        status_filter = self.normalize_status(raw_status)

        if status_filter not in self.TASK_STATUSES:
            status_filter = ""

        raw_priority = self._text(
            query_params.get("priority", "")
        ).upper()

        priority_filter = (
            raw_priority
            if raw_priority in self.TASK_PRIORITIES
            else ""
        )

        course_id = self.parse_optional_int(
            query_params.get("course_id")
        )

        sort_by = self._text(
            query_params.get("sort", "due_asc")
        )

        if sort_by not in self.task_repository.TASK_SORT_OPTIONS:
            sort_by = "due_asc"

        tasks = self.task_repository.list_tasks(
            db,
            student_id,
            search_query=search_query,
            status_filter=status_filter,
            priority_filter=priority_filter,
            course_id=course_id,
            sort_by=sort_by,
        )

        counts = self.task_repository.get_task_counts(
            db,
            student_id,
        )

        courses = self.task_repository.get_active_courses(db)

        return TaskWorkspace(
            tasks=tasks,
            courses=courses,
            counts=counts,
            search_query=search_query,
            status_filter=status_filter,
            priority_filter=priority_filter,
            selected_course_id=course_id,
            sort_by=sort_by,
        )

    # --------------------------------------------------------
    # Task retrieval
    # --------------------------------------------------------

    def get_owned_task(
        self,
        db: sqlite3.Connection,
        task_id: int,
        student_id: int,
    ) -> PersonalTask | None:

        return self.task_repository.get_owned_task(
            db,
            task_id,
            student_id,
        )

    def get_edit_courses(
        self,
        db: sqlite3.Connection,
        current_course_id: int | None = None,
    ):

        return self.task_repository.get_edit_courses(
            db,
            current_course_id,
        )

    # --------------------------------------------------------
    # Form validation
    # --------------------------------------------------------

    def validate_task_form(
        self,
        db: sqlite3.Connection,
        form_data: Mapping,
        *,
        allow_status: bool = False,
        default_status: str = "TODO",
    ) -> tuple[TaskFormData | None, str | None]:
        """
        Validate and normalize task form data.

        Returns:
            (TaskFormData, None) when valid.
            (None, error_message) when invalid.
        """

        title = self._text(form_data.get("title", ""))
        description = self._text(
            form_data.get("description", "")
        )

        raw_course_id = self._text(
            form_data.get("course_id", "")
        )

        raw_due_at = self._text(
            form_data.get("due_at", "")
        )

        raw_estimated = self._text(
            form_data.get("estimated_minutes", "")
        )

        priority = self._text(
            form_data.get("priority", "MEDIUM")
        ).upper()

        status = (
            self.normalize_status(form_data.get("status"))
            if allow_status
            else default_status
        )

        # Title
        if not title:
            return None, "Enter a task title."

        if len(title) > 150:
            return None, "Task title must not exceed 150 characters."

        # Description / notes
        if len(description) > 3000:
            return None, "Task notes must not exceed 3000 characters."

        # Priority
        if priority not in self.TASK_PRIORITIES:
            return None, "Select a valid task priority."

        # Status
        if status not in self.TASK_STATUSES:
            return None, "Select a valid task status."

        # Optional course
        course_id = None

        if raw_course_id:
            course_id = self.parse_optional_int(raw_course_id)

            if course_id is None:
                return None, "Select a valid course."

            if not self.task_repository.course_exists(
                db,
                course_id,
            ):
                return None, "The selected course does not exist."

        # Optional due date
        due_at = None

        if raw_due_at:
            try:
                due_at = date.fromisoformat(raw_due_at).isoformat()
            except (TypeError, ValueError):
                return None, "Enter a valid due date."

        # Optional estimated effort
        estimated_minutes = None

        if raw_estimated:
            try:
                estimated_minutes = int(raw_estimated)
            except (TypeError, ValueError):
                return (
                    None,
                    "Estimated time must be a whole number of minutes.",
                )

            if estimated_minutes <= 0 or estimated_minutes > 1440:
                return (
                    None,
                    "Estimated time must be between 1 and 1440 minutes.",
                )

        return TaskFormData(
            title=title,
            description=description or None,
            course_id=course_id,
            due_at=due_at,
            priority=priority,
            status=status,
            estimated_minutes=estimated_minutes,
        ), None

    # --------------------------------------------------------
    # Create
    # --------------------------------------------------------

    def create_task(
        self,
        db: sqlite3.Connection,
        student_id: int,
        form_data: TaskFormData,
    ) -> PersonalTask | None:

        task = PersonalTask(
            task_id=None,
            student_id=student_id,
            course_id=form_data.course_id,
            title=form_data.title,
            description=form_data.description,
            due_at=form_data.due_at,
            priority=form_data.priority,
            status=form_data.status,
            estimated_minutes=form_data.estimated_minutes,
            created_at=self._utc_now(),
            completed_at=None,
        )

        return self.task_repository.create_task(
            db,
            task,
        )

    # --------------------------------------------------------
    # Edit
    # --------------------------------------------------------

    def update_task(
        self,
        db: sqlite3.Connection,
        current_task: PersonalTask,
        form_data: TaskFormData,
    ) -> PersonalTask | None:

        if form_data.status == "COMPLETED":
            completed_at = (
                current_task.completed_at
                or self._utc_now()
            )
        else:
            completed_at = None

        updated_task = replace(
            current_task,
            course_id=form_data.course_id,
            title=form_data.title,
            description=form_data.description,
            due_at=form_data.due_at,
            priority=form_data.priority,
            status=form_data.status,
            estimated_minutes=form_data.estimated_minutes,
            completed_at=completed_at,
        )

        return self.task_repository.update_task(
            db,
            updated_task,
        )

    # --------------------------------------------------------
    # Status update
    # --------------------------------------------------------

    def update_task_status(
        self,
        db: sqlite3.Connection,
        *,
        task_id: int,
        student_id: int,
        raw_status: str,
    ) -> tuple[PersonalTask | None, str | None]:

        status = self.normalize_status(raw_status)

        if status not in self.TASK_STATUSES:
            return None, "Select a valid task status."

        completed_at = (
            self._utc_now()
            if status == "COMPLETED"
            else None
        )

        updated_task = self.task_repository.update_task_status(
            db,
            task_id=task_id,
            student_id=student_id,
            status=status,
            completed_at=completed_at,
        )

        return updated_task, None

    # --------------------------------------------------------
    # Delete
    # --------------------------------------------------------

    def delete_task(
        self,
        db: sqlite3.Connection,
        task_id: int,
        student_id: int,
    ) -> bool:

        return self.task_repository.delete_task(
            db,
            task_id,
            student_id,
        )
