from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class StudentProfileDetails:
    """Combined view of a student's account and academic profile."""

    user_id: int
    full_name: str
    email: str
    student_number: str
    program: str
    academic_level: int

    @classmethod
    def from_row(cls, row: Any) -> "StudentProfileDetails":
        return cls(
            user_id=int(row["user_id"]),
            full_name=str(row["full_name"]),
            email=str(row["email"]),
            student_number=str(row["student_number"]),
            program=str(row["program"]),
            academic_level=int(row["academic_level"]),
        )
