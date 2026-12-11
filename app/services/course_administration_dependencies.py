"""Shared Course Administration service used by the Admin Controller."""

from app.repositories.course_administration_repository import (
    CourseAdministrationRepository,
)
from app.services.course_administration_service import (
    CourseAdministrationService,
)


course_administration_repository = CourseAdministrationRepository()
course_administration_service = CourseAdministrationService(
    course_administration_repository
)


__all__ = [
    "course_administration_repository",
    "course_administration_service",
]
