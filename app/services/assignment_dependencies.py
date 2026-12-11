"""Shared Assignment dependencies used by Assignment Controllers."""

from app.repositories.assignment_repository import AssignmentRepository
from app.services.assignment_service import AssignmentService


assignment_repository = AssignmentRepository()
assignment_service = AssignmentService(assignment_repository)


__all__ = [
    "assignment_repository",
    "assignment_service",
]
