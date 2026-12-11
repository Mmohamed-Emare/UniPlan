"""Shared semester management service dependencies."""

from app.repositories.semester_repository import SemesterRepository
from app.services.semester_service import SemesterService


semester_repository = SemesterRepository()
semester_service = SemesterService(semester_repository)


__all__ = [
    "semester_repository",
    "semester_service",
]
