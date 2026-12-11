from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StudentProfile:
    """Domain representation of student-specific profile data."""

    user_id: int | None
    student_number: str
    program: str
    academic_level: int
