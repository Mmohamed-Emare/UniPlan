"""
Shared Timetable dependencies used by the Timetable Controller.
"""

from app.repositories.timetable_repository import TimetableRepository
from app.services.timetable_service import TimetableService


timetable_repository = TimetableRepository()
timetable_service = TimetableService(timetable_repository)


__all__ = [
    "timetable_repository",
    "timetable_service",
]
