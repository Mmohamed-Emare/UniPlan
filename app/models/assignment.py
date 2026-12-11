from dataclasses import dataclass
from typing import Any


def _row_value(row: Any, key: str, default=None):
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


class AssignmentTemplateModel:
    """Support attribute and dictionary access in existing Jinja templates."""

    def __getitem__(self, key: str) -> Any:
        if not hasattr(self, key):
            raise KeyError(key)
        return getattr(self, key)


@dataclass(frozen=True, slots=True)
class AssignmentRow(AssignmentTemplateModel):
    assignment_id: int
    course_id: int
    semester_id: int
    title: str
    description: str | None
    due_at: str
    allowed_extensions: str
    max_file_size_mb: int
    course_code: str | None = None
    course_title: str | None = None
    semester_name: str | None = None
    submission_count: int = 0
    latest_version: int | None = None

    @classmethod
    def from_row(cls, row: Any) -> "AssignmentRow":
        latest_version = _row_value(row, "latest_version")

        return cls(
            assignment_id=int(row["assignment_id"]),
            course_id=int(row["course_id"]),
            semester_id=int(row["semester_id"]),
            title=str(row["title"]),
            description=_row_value(row, "description"),
            due_at=str(row["due_at"]),
            allowed_extensions=str(row["allowed_extensions"]),
            max_file_size_mb=int(row["max_file_size_mb"]),
            course_code=_row_value(row, "course_code"),
            course_title=_row_value(row, "course_title"),
            semester_name=_row_value(row, "semester_name"),
            submission_count=int(
                _row_value(row, "submission_count", 0) or 0
            ),
            latest_version=(
                int(latest_version)
                if latest_version is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class AssignmentSubmission(AssignmentTemplateModel):
    submission_id: int
    version_number: int
    original_file_name: str
    file_extension: str
    file_size_bytes: int
    receipt_code: str
    submitted_at: str
    full_name: str | None = None
    student_number: str | None = None

    @classmethod
    def from_row(cls, row: Any) -> "AssignmentSubmission":
        return cls(
            submission_id=int(row["submission_id"]),
            version_number=int(row["version_number"]),
            original_file_name=str(row["original_file_name"]),
            file_extension=str(row["file_extension"]),
            file_size_bytes=int(row["file_size_bytes"]),
            receipt_code=str(row["receipt_code"]),
            submitted_at=str(row["submitted_at"]),
            full_name=_row_value(row, "full_name"),
            student_number=_row_value(row, "student_number"),
        )


@dataclass(frozen=True, slots=True)
class AssignedSection(AssignmentTemplateModel):
    section_id: int
    section_code: str
    semester_id: int
    course_id: int
    staff_role: str
    is_primary: int
    course_code: str
    course_title: str
    semester_name: str

    @classmethod
    def from_row(cls, row: Any) -> "AssignedSection":
        return cls(
            section_id=int(row["section_id"]),
            section_code=str(row["section_code"]),
            semester_id=int(row["semester_id"]),
            course_id=int(row["course_id"]),
            staff_role=str(row["staff_role"]),
            is_primary=int(row["is_primary"]),
            course_code=str(row["course_code"]),
            course_title=str(row["course_title"]),
            semester_name=str(row["semester_name"]),
        )


@dataclass(frozen=True, slots=True)
class SemesterOption(AssignmentTemplateModel):
    semester_id: int
    code: str
    name: str
    is_current: int

    @classmethod
    def from_row(cls, row: Any) -> "SemesterOption":
        return cls(
            semester_id=int(row["semester_id"]),
            code=str(row["code"]),
            name=str(row["name"]),
            is_current=int(row["is_current"]),
        )


@dataclass(frozen=True, slots=True)
class CourseOption(AssignmentTemplateModel):
    course_id: int
    course_code: str
    title: str

    @classmethod
    def from_row(cls, row: Any) -> "CourseOption":
        return cls(
            course_id=int(row["course_id"]),
            course_code=str(row["course_code"]),
            title=str(row["title"]),
        )


@dataclass(frozen=True, slots=True)
class SectionOption(AssignmentTemplateModel):
    section_id: int
    section_code: str
    capacity: int
    enrolled_count: int

    @classmethod
    def from_row(cls, row: Any) -> "SectionOption":
        return cls(
            section_id=int(row["section_id"]),
            section_code=str(row["section_code"]),
            capacity=int(row["capacity"]),
            enrolled_count=int(row["enrolled_count"]),
        )


@dataclass(frozen=True, slots=True)
class StaffOption(AssignmentTemplateModel):
    user_id: int
    full_name: str
    email: str
    role: str

    @classmethod
    def from_row(cls, row: Any) -> "StaffOption":
        return cls(
            user_id=int(row["user_id"]),
            full_name=str(row["full_name"]),
            email=str(row["email"]),
            role=str(row["role"]),
        )


@dataclass(frozen=True, slots=True)
class AdminStaffAssignment(AssignmentTemplateModel):
    assignment_id: int
    section_id: int
    user_id: int
    staff_role: str
    is_primary: int
    staff_name: str
    staff_email: str
    staff_is_active: int
    section_code: str
    section_is_active: int
    course_code: str
    course_title: str
    semester_name: str
    semester_id: int
    course_id: int

    @classmethod
    def from_row(cls, row: Any) -> "AdminStaffAssignment":
        return cls(
            assignment_id=int(row["assignment_id"]),
            section_id=int(row["section_id"]),
            user_id=int(row["user_id"]),
            staff_role=str(row["staff_role"]),
            is_primary=int(row["is_primary"]),
            staff_name=str(row["staff_name"]),
            staff_email=str(row["staff_email"]),
            staff_is_active=int(row["staff_is_active"]),
            section_code=str(row["section_code"]),
            section_is_active=int(row["section_is_active"]),
            course_code=str(row["course_code"]),
            course_title=str(row["course_title"]),
            semester_name=str(row["semester_name"]),
            semester_id=int(row["semester_id"]),
            course_id=int(row["course_id"]),
        )


@dataclass(frozen=True, slots=True)
class AssignmentStaffContext:
    semester_id: int
    course_id: int
    section_id: int
    staff_role: str


@dataclass(frozen=True, slots=True)
class AdminAssignmentsPageData:
    semesters: list[SemesterOption]
    courses: list[CourseOption]
    sections: list[SectionOption]
    staff_users: list[StaffOption]
    assignments: list[AdminStaffAssignment]
    total_assignments: int
    selected_semester_id: int | None
    selected_course_id: int | None
    role_filter: str


@dataclass(frozen=True, slots=True)
class StaffDashboardData:
    assigned_sections: list[AssignedSection]
    assignments: list[AssignmentRow]


@dataclass(frozen=True, slots=True)
class AssignmentDetailsData:
    assignment: AssignmentRow
    submissions: list[AssignmentSubmission]


@dataclass(frozen=True, slots=True)
class SubmissionDownload:
    stored_file_path: str
    original_file_name: str


@dataclass(frozen=True, slots=True)
class AssignmentOperationResult:
    status: str
    version_number: int | None = None
    receipt_code: str | None = None
    context: AssignmentStaffContext | None = None
    staff_name: str | None = None
    course_code: str | None = None
    section_code: str | None = None
