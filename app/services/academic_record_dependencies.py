"""Shared Academic Record service used by the Admin Controller."""

from app.repositories.academic_record_repository import (
    AcademicRecordRepository,
)
from app.services.academic_record_service import AcademicRecordService


academic_record_repository = AcademicRecordRepository()
academic_record_service = AcademicRecordService(
    academic_record_repository
)


__all__ = [
    "academic_record_repository",
    "academic_record_service",
]
