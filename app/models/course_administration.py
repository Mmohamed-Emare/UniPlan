from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class AdminCourseCatalogPage:
    """Data required by the Admin Course Catalogue page."""

    courses: list[dict[str, Any]]
    departments: list[dict[str, Any]]
    editing_course: dict[str, Any] | None
    search_query: str
    status_filter: str
    total_courses: int
    active_courses: int
    inactive_courses: int
    filtered_count: int
    page: int
    total_pages: int


@dataclass(frozen=True, slots=True)
class AdminCourseComponentsPage:
    """Data required by the Course Components page."""

    course: dict[str, Any]
    components: list[dict[str, Any]]
    total_components: int
    required_components: int
    total_linked_sections: int


@dataclass(frozen=True, slots=True)
class AdminCoursePrerequisitesPage:
    """Data required by the Course Prerequisites page."""

    course: dict[str, Any]
    prerequisites: list[dict[str, Any]]
    available_courses: list[dict[str, Any]]
    total_prerequisites: int
    active_prerequisites: int
    inactive_prerequisites: int


@dataclass(frozen=True, slots=True)
class CourseAdminOperationResult:
    """Outcome of an Admin course-management operation."""

    status: str
    message: str | None = None
    course_id: int | None = None
    course_code: str | None = None
    component_code: str | None = None
    prerequisite_code: str | None = None
    is_active: bool | None = None
