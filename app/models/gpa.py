from dataclasses import dataclass
from typing import Any


class TemplateModel:
    """Allow dataclass models to support existing Jinja dictionary access."""

    def __getitem__(self, key: str) -> Any:
        if not hasattr(self, key):
            raise KeyError(key)
        return getattr(self, key)


def _optional_float(value):
    return float(value) if value is not None else None


@dataclass(frozen=True, slots=True)
class GPACourse(TemplateModel):
    """An active course available for GPA recording."""

    course_id: int
    course_code: str
    title: str
    credits: int

    @classmethod
    def from_row(cls, row):
        return cls(
            course_id=int(row["course_id"]),
            course_code=str(row["course_code"]),
            title=str(row["title"]),
            credits=int(row["credits"]),
        )


@dataclass(frozen=True, slots=True)
class Semester(TemplateModel):
    """Academic semester."""

    semester_id: int
    code: str
    name: str
    start_date: str
    end_date: str
    is_current: bool

    @classmethod
    def from_row(cls, row):
        return cls(
            semester_id=int(row["semester_id"]),
            code=str(row["code"]),
            name=str(row["name"]),
            start_date=str(row["start_date"]),
            end_date=str(row["end_date"]),
            is_current=bool(row["is_current"]),
        )


@dataclass(frozen=True, slots=True)
class GPAScale(TemplateModel):
    """A numeric grading range and its GPA point value."""

    grade_scale_id: int | None
    letter_grade: str
    min_score: float
    max_score: float
    grade_points: float
    usage_count: int = 0

    @classmethod
    def from_row(cls, row):
        return cls(
            grade_scale_id=(
                int(row["grade_scale_id"])
                if row["grade_scale_id"] is not None
                else None
            ),
            letter_grade=str(row["letter_grade"]),
            min_score=float(row["min_score"]),
            max_score=float(row["max_score"]),
            grade_points=float(row["grade_points"]),
            usage_count=int(row["usage_count"] or 0),
        )


@dataclass(frozen=True, slots=True)
class GPAEntry(TemplateModel):
    """A student's saved grade for a course in an academic semester."""

    gpa_entry_id: int | None
    student_id: int
    course_id: int
    semester_id: int
    input_type: str
    numeric_score: float | None
    grade_scale_id: int
    created_at: str

    letter_grade: str | None = None
    grade_points: float | None = None
    course_code: str | None = None
    course_title: str | None = None
    credits: int | None = None
    semester_code: str | None = None
    semester_name: str | None = None

    @classmethod
    def from_row(cls, row):
        entry_id = row["gpa_entry_id"]

        return cls(
            gpa_entry_id=(
                int(entry_id) if entry_id is not None else None
            ),
            student_id=int(row["student_id"]),
            course_id=int(row["course_id"]),
            semester_id=int(row["semester_id"]),
            input_type=str(row["input_type"]),
            numeric_score=_optional_float(row["numeric_score"]),
            grade_scale_id=int(row["grade_scale_id"]),
            created_at=str(row["created_at"]),
            letter_grade=row["letter_grade"],
            grade_points=_optional_float(row["grade_points"]),
            course_code=row["course_code"],
            course_title=row["course_title"],
            credits=(
                int(row["credits"])
                if row["credits"] is not None
                else None
            ),
            semester_code=row["semester_code"],
            semester_name=row["semester_name"],
        )


@dataclass(frozen=True, slots=True)
class GPASummary:
    """Weighted GPA calculation result."""

    gpa: float | None
    credits: float
    weighted_points: float


@dataclass(frozen=True, slots=True)
class GPACalculatorData:
    """Complete data required by the student GPA calculator view."""

    semesters: list[Semester]
    courses: list[GPACourse]
    grade_scales: list[GPAScale]
    selected_semester: Semester | None
    selected_semester_id: int | None
    entries: list[GPAEntry]
    semester_summary: GPASummary
    cumulative_summary: GPASummary
    grade_scale_available: bool


@dataclass(frozen=True, slots=True)
class GPAScaleOperationResult:
    """Result of an administrative GPA scale operation."""

    status: str
    letter_grade: str | None = None
    usage_count: int = 0


@dataclass(frozen=True, slots=True)
class GPAEntryInput:
    """Validated input used to save a student GPA entry."""

    course_id: int
    semester_id: int
    input_type: str
    numeric_score: float | None
    grade_scale_id: int


@dataclass(frozen=True, slots=True)
class GPARemoveInput:
    """Validated identifiers used to remove a GPA entry."""

    course_id: int
    semester_id: int
