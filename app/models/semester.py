from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class SemesterPage:
    semesters: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class SemesterOperationResult:
    status: str
    message: str
