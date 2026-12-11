from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class CourseOfferingsPage:
    """Data required to render the Course Offerings page."""

    course: dict[str, Any]
    semesters: list[dict[str, Any]]
    selected_semester: dict[str, Any] | None
    components: list[dict[str, Any]]
    sections: list[dict[str, Any]]
    days: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CourseOfferingOperationResult:
    """Result of a Course Section management operation."""

    status: str
    message: str
    semester_id: int | None = None
