import sqlite3

from app.models.student_profile_details import StudentProfileDetails
from app.repositories.profile_repository import ProfileRepository


class ProfileValidationError(ValueError):
    """Raised when submitted profile data is invalid."""


class DuplicateProfileEmailError(Exception):
    """Raised when another account already uses the submitted email."""


class ProfileService:
    """Contains profile validation and update business rules."""

    def __init__(self, profile_repository: ProfileRepository):
        self.profile_repository = profile_repository

    def get_student_profile(
        self,
        db: sqlite3.Connection,
        user_id: int,
    ) -> StudentProfileDetails | None:

        return self.profile_repository.get_student_profile(
            db,
            user_id,
        )

    def update_student_profile(
        self,
        db: sqlite3.Connection,
        *,
        user_id: int,
        full_name: str,
        email: str,
        program: str,
        academic_level: str,
    ) -> dict:

        full_name = (full_name or "").strip()
        email = (email or "").strip().lower()
        program = (program or "").strip()
        academic_level_text = (academic_level or "").strip()

        if not full_name:
            raise ProfileValidationError(
                "Full name is required."
            )

        if len(full_name) > 120:
            raise ProfileValidationError(
                "Full name must be 120 characters or fewer."
            )

        if (
            not email
            or len(email) > 254
            or any(character.isspace() for character in email)
            or email.count("@") != 1
            or "." not in email.rsplit("@", 1)[-1]
        ):
            raise ProfileValidationError(
                "Please enter a valid email address."
            )

        if not program:
            raise ProfileValidationError(
                "Academic program is required."
            )

        if len(program) > 120:
            raise ProfileValidationError(
                "Academic program must be 120 characters or fewer."
            )

        if not academic_level_text.isdecimal():
            raise ProfileValidationError(
                "Academic level must be a positive whole number."
            )

        academic_level_value = int(academic_level_text)

        if academic_level_value < 1:
            raise ProfileValidationError(
                "Academic level must be a positive whole number."
            )

        if self.profile_repository.email_exists_for_another_user(
            db,
            email,
            user_id,
        ):
            raise DuplicateProfileEmailError

        self.profile_repository.update_student_profile(
            db,
            user_id=user_id,
            full_name=full_name,
            email=email,
            program=program,
            academic_level=academic_level_value,
        )

        return {
            "full_name": full_name,
            "email": email,
            "program": program,
            "academic_level": academic_level_value,
        }
