"""Shared dependencies for course offering management."""

from app.repositories.course_offering_repository import (
    CourseOfferingRepository,
)
from app.services.course_offering_service import (
    CourseOfferingService,
)


course_offering_repository = CourseOfferingRepository()
course_offering_service = CourseOfferingService(
    course_offering_repository
)


__all__ = [
    "course_offering_repository",
    "course_offering_service",
]
