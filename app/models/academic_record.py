from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class AcademicRecordsPage:
    """All data required to display the Admin Academic Records page."""

    students: list[dict[str, Any]]
    courses: list[dict[str, Any]]
    semesters: list[dict[str, Any]]
    records: list[dict[str, Any]]
    record_stats: dict[str, int]
    selected_student_id: int | None
    selected_course_id: int | None
    selected_semester_id: int | None
    status_filter: str
    search_query: str
    today_utc: str


@dataclass(frozen=True, slots=True)
class AcademicRecordCreationResult:
    """Outcome of an Admin academic-record creation request."""

    status: str
    completion_status: str | None = None
    completion_id: int | None = None
    student_id: int | None = None
    course_id: int | None = None
    semester_id: int | None = None
    student_name: str | None = None
    course_code: str | None = None
