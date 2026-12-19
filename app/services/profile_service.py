import sqlite3
from datetime import datetime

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


    def get_study_settings(self, db, user_id):
        return {
            "preferences": self.profile_repository.get_study_preferences(
                db, user_id
            ),
            "available_days": self.profile_repository.get_available_days(
                db, user_id
            ),
            **self.profile_repository.get_availability_period(
                db, user_id
            ),
        }

    def save_study_settings(
        self, db, user_id, *, values, available_days,
        availability_start, availability_end
    ):
        try:
            session = int(values["preferred_session_minutes"])
            rest = int(values["preferred_break_minutes"])
            daily = int(values["max_daily_study_minutes"])
            days = sorted({int(day) for day in available_days})
        except (ValueError, TypeError):
            raise ProfileValidationError("Please enter valid study settings.")

        if not 15 <= session <= 240 or not 0 <= rest <= 120:
            raise ProfileValidationError("Invalid session or break duration.")

        if not 15 <= daily <= 960:
            raise ProfileValidationError("Invalid daily study limit.")

        if any(day < 0 or day > 6 for day in days):
            raise ProfileValidationError("Invalid availability day.")

        start = values["preferred_study_start"]
        end = values["preferred_study_end"]

        if bool(start) != bool(end):
            raise ProfileValidationError("Enter both preferred study times.")

        for value in (start, end, availability_start, availability_end):
            if value:
                try:
                    datetime.strptime(value, "%H:%M")
                except ValueError:
                    raise ProfileValidationError("Enter valid times.")

        if start and start >= end:
            raise ProfileValidationError("Preferred end must be after start.")

        if days and (
            not availability_start
            or not availability_end
            or availability_start >= availability_end
        ):
            raise ProfileValidationError("Enter a valid availability period.")

        values["preferred_session_minutes"] = session
        values["preferred_break_minutes"] = rest
        values["max_daily_study_minutes"] = daily
        values["reminders_enabled"] = int(bool(values["reminders_enabled"]))

        self.profile_repository.save_study_preferences(
            db, user_id, values
        )
        self.profile_repository.save_available_days(
            db, user_id, days, availability_start, availability_end
        )


    def get_course_profiles(self, db, user_id):
        return self.profile_repository.list_selected_course_profiles(
            db, user_id
        )

    def save_course_profiles(self, db, user_id, form_data):
        courses = self.get_course_profiles(db, user_id)
        profiles = []

        for course in courses:
            course_id = course["course_id"]
            difficulty = (form_data.get(f"difficulty_{course_id}") or "").strip()
            strength = (form_data.get(f"strength_{course_id}") or "").strip()

            if not difficulty and not strength:
                continue

            if not difficulty.isdigit() or not strength.isdigit():
                raise ProfileValidationError(
                    "Enter both course ratings using numbers from 1 to 5."
                )

            difficulty = int(difficulty)
            strength = int(strength)

            if not 1 <= difficulty <= 5 or not 1 <= strength <= 5:
                raise ProfileValidationError(
                    "Course ratings must be between 1 and 5."
                )

            profiles.append((course_id, difficulty, strength))

        self.profile_repository.save_course_profiles(
            db, user_id, profiles
        )
