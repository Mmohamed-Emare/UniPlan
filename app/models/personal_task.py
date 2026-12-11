from dataclasses import dataclass
from typing import Any


def _row_value(row: Any, key: str, default=None):
    """Read a value from a SQLite row or dictionary safely."""
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


@dataclass(frozen=True, slots=True)
class PersonalTask:
    """Domain model representing a student's personal task."""

    task_id: int | None
    student_id: int
    course_id: int | None
    title: str
    description: str | None
    due_at: str | None
    priority: str
    status: str
    estimated_minutes: int | None
    created_at: str
    completed_at: str | None

    course_code: str | None = None
    course_title: str | None = None

    @classmethod
    def from_row(cls, row: Any) -> "PersonalTask":
        """Convert a database row into a PersonalTask model."""

        task_id = _row_value(row, "task_id")
        course_id = _row_value(row, "course_id")
        estimated_minutes = _row_value(row, "estimated_minutes")

        return cls(
            task_id=int(task_id) if task_id is not None else None,
            student_id=int(_row_value(row, "student_id")),
            course_id=int(course_id) if course_id is not None else None,
            title=str(_row_value(row, "title", "")),
            description=_row_value(row, "description"),
            due_at=_row_value(row, "due_at"),
            priority=str(_row_value(row, "priority", "MEDIUM")),
            status=str(_row_value(row, "status", "TODO")),
            estimated_minutes=(
                int(estimated_minutes)
                if estimated_minutes is not None
                else None
            ),
            created_at=str(_row_value(row, "created_at", "")),
            completed_at=_row_value(row, "completed_at"),
            course_code=_row_value(row, "course_code"),
            course_title=_row_value(row, "course_title"),
        )


@dataclass(frozen=True, slots=True)
class TaskCourse:
    """Course option displayed in personal task forms."""

    course_id: int
    course_code: str
    title: str

    @classmethod
    def from_row(cls, row: Any) -> "TaskCourse":
        return cls(
            course_id=int(row["course_id"]),
            course_code=str(row["course_code"]),
            title=str(row["title"]),
        )


@dataclass(frozen=True, slots=True)
class TaskCounts:
    """Aggregated task statistics for one student."""

    total: int
    pending: int
    in_progress: int
    completed: int

    @classmethod
    def from_row(cls, row: Any) -> "TaskCounts":
        return cls(
            total=int(row["total"] or 0),
            pending=int(row["pending"] or 0),
            in_progress=int(row["in_progress"] or 0),
            completed=int(row["completed"] or 0),
        )


@dataclass(frozen=True, slots=True)
class TaskFormData:
    """Validated and normalized personal task form data."""

    title: str
    description: str | None
    course_id: int | None
    due_at: str | None
    priority: str
    status: str
    estimated_minutes: int | None


@dataclass(frozen=True, slots=True)
class TaskWorkspace:
    """Data required by the personal tasks index view."""

    tasks: list[PersonalTask]
    courses: list[TaskCourse]
    counts: TaskCounts
    search_query: str
    status_filter: str
    priority_filter: str
    selected_course_id: int | None
    sort_by: str
