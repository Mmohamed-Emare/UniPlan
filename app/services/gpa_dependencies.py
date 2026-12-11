"""
Shared GPA dependencies used by Student and Admin controllers.

Both controllers import the same GPAService instance.
The service uses one shared GPARepository instance.
"""

from app.repositories.gpa_repository import GPARepository
from app.services.gpa_service import GPAService


gpa_repository = GPARepository()
gpa_service = GPAService(gpa_repository)


__all__ = [
    "gpa_repository",
    "gpa_service",
]
