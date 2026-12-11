from dataclasses import dataclass, field
from typing import Any


def _row_value(row: Any, key: str, default=None):
    """Read a value from a SQLite row or dictionary safely."""
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


class CourseTemplateModel:
    """Allow Course models to support existing Jinja dictionary access."""

    def __getitem__(self, key: str) -> Any:
        if not hasattr(self, key):
            raise KeyError(key)
        return getattr(self, key)


@dataclass(frozen=True, slots=True)
class CourseDepartment(CourseTemplateModel):
    """Department value displayed in the course catalog."""

    department: str | None

    @classmethod
    def from_row(cls, row: Any) -> "CourseDepartment":
        return cls(department=_row_value(row, "department"))


@dataclass(frozen=True, slots=True)
class CourseSemester(CourseTemplateModel):
    """Current academic semester used by course planning."""

    semester_id: int
    code: str
    name: str

    @classmethod
    def from_row(cls, row: Any) -> "CourseSemester":
        return cls(
            semester_id=int(row["semester_id"]),
            code=str(row["code"]),
            name=str(row["name"]),
        )


@dataclass(frozen=True, slots=True)
class CoursePrerequisite(CourseTemplateModel):
    """A prerequisite course displayed on catalog and detail pages."""

    prerequisite_course_id: int
    course_code: str
    title: str
    credits: int | None = None
    department: str | None = None

    @classmethod
    def from_row(cls, row: Any) -> "CoursePrerequisite":
        prerequisite_id = _row_value(
            row,
            "prerequisite_course_id",
        )

        credits = _row_value(row, "credits")

        return cls(
            prerequisite_course_id=int(prerequisite_id),
            course_code=str(row["course_code"]),
            title=str(row["title"]),
            credits=int(credits) if credits is not None else None,
            department=_row_value(row, "department"),
        )


@dataclass(frozen=True, slots=True)
class CourseMeeting(CourseTemplateModel):
    """One scheduled meeting belonging to a course section."""

    section_id: int
    day_of_week: str
    start_time: str
    end_time: str
    location: str | None

    @classmethod
    def from_row(cls, row: Any) -> "CourseMeeting":
        return cls(
            section_id=int(row["section_id"]),
            day_of_week=str(row["day_of_week"]),
            start_time=str(row["start_time"]),
            end_time=str(row["end_time"]),
            location=_row_value(row, "location"),
        )


@dataclass(frozen=True, slots=True)
class CourseCatalogSection(CourseTemplateModel):
    """Section summary displayed inside a catalog course card."""

    section_id: int
    course_id: int
    section_code: str
    capacity: int
    enrolled_count: int
    available_seats: int
    meeting_times: str | None
    locations: str | None

    @classmethod
    def from_row(cls, row: Any) -> "CourseCatalogSection":
        return cls(
            section_id=int(row["section_id"]),
            course_id=int(row["course_id"]),
            section_code=str(row["section_code"]),
            capacity=int(row["capacity"]),
            enrolled_count=int(row["enrolled_count"]),
            available_seats=int(row["available_seats"]),
            meeting_times=_row_value(row, "meeting_times"),
            locations=_row_value(row, "locations"),
        )


@dataclass(frozen=True, slots=True)
class CourseSection(CourseTemplateModel):
    """Section displayed on a course detail page."""

    section_id: int
    section_code: str
    capacity: int
    enrolled_count: int
    available_seats: int
    meetings: list[CourseMeeting] = field(default_factory=list)

    @classmethod
    def from_row(cls, row: Any) -> "CourseSection":
        return cls(
            section_id=int(row["section_id"]),
            section_code=str(row["section_code"]),
            capacity=int(row["capacity"]),
            enrolled_count=int(row["enrolled_count"]),
            available_seats=int(row["available_seats"]),
        )


@dataclass(frozen=True, slots=True)
class Course(CourseTemplateModel):
    """Course summary used by catalog and course detail views."""

    course_id: int
    course_code: str
    title: str
    credits: int
    department: str | None

    section_count: int = 0
    available_section_count: int = 0

    sections: list[CourseCatalogSection] = field(default_factory=list)
    prerequisites: list[CoursePrerequisite] = field(default_factory=list)

    @classmethod
    def from_row(cls, row: Any) -> "Course":
        return cls(
            course_id=int(row["course_id"]),
            course_code=str(row["course_code"]),
            title=str(row["title"]),
            credits=int(row["credits"]),
            department=_row_value(row, "department"),
            section_count=int(
                _row_value(row, "section_count", 0) or 0
            ),
            available_section_count=int(
                _row_value(row, "available_section_count", 0) or 0
            ),
        )


@dataclass(frozen=True, slots=True)
class PlannedSection(CourseTemplateModel):
    """Section data needed when validating a plan addition."""

    section_id: int
    course_id: int
    semester_id: int
    capacity: int
    enrolled_count: int

    @classmethod
    def from_row(cls, row: Any) -> "PlannedSection":
        return cls(
            section_id=int(row["section_id"]),
            course_id=int(row["course_id"]),
            semester_id=int(row["semester_id"]),
            capacity=int(row["capacity"]),
            enrolled_count=int(row["enrolled_count"]),
        )


@dataclass(frozen=True, slots=True)
class CourseCatalogData:
    """All data required by the course catalog view."""

    courses: list[Course]
    departments: list[CourseDepartment]
    current_semester: CourseSemester | None
    search_query: str
    selected_department: str
    total_courses: int
    total_sections: int
    available_sections: int


@dataclass(frozen=True, slots=True)
class CourseDetailsData:
    """All data required by the course detail view."""

    course: Course
    current_semester: CourseSemester | None
    prerequisites: list[CoursePrerequisite]
    sections: list[CourseSection]
    planned_section_ids: set[int]


@dataclass(frozen=True, slots=True)
class CoursePlanOperationResult:
    """Outcome of a Student My Plan operation."""

    status: str
