"""
Shared Course dependencies used by the Courses Controller.

The controller imports one CourseService instance, which owns
one shared CourseRepository instance.
"""

from app.repositories.course_repository import CourseRepository
from app.services.course_service import CourseService


course_repository = CourseRepository()
course_service = CourseService(course_repository)


__all__ = [
    "course_repository",
    "course_service",
]
