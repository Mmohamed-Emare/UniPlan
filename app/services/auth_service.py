from datetime import datetime, timezone
import sqlite3

from werkzeug.security import (
    check_password_hash,
    generate_password_hash,
)

from app.models.student_profile import StudentProfile
from app.models.user import User
from app.repositories.user_repository import UserRepository


class DuplicateEmailError(Exception):
    """Raised when an email address is already registered."""


class DuplicateStudentNumberError(Exception):
    """Raised when a student number is already registered."""


class AuthService:
    """Contains authentication and student-registration business logic."""

    def __init__(self, user_repository: UserRepository):
        self.user_repository = user_repository

    def authenticate(
        self,
        db: sqlite3.Connection,
        email: str,
        password: str,
    ) -> User | None:
        """Return an active user when the supplied credentials are valid."""
        normalized_email = (email or "").strip().lower()

        if not normalized_email or not password:
            return None

        user = self.user_repository.get_by_email(
            db,
            normalized_email,
        )

        if user is None or not user.is_active:
            return None

        if not check_password_hash(user.password_hash, password):
            return None

        return user

    def get_active_user(
        self,
        db: sqlite3.Connection,
        user_id: int | str | None,
    ) -> User | None:
        """Retrieve an active user by ID for an authenticated session."""

        if user_id is None:
            return None

        try:
            normalized_user_id = int(user_id)
        except (TypeError, ValueError):
            return None

        if normalized_user_id <= 0:
            return None

        user = self.user_repository.get_by_id(
            db,
            normalized_user_id,
        )

        if user is None or not user.is_active:
            return None

        return user

    def register_student(
        self,
        db: sqlite3.Connection,
        *,
        full_name: str,
        email: str,
        password: str,
        student_number: str,
        program: str,
        academic_level: int,
    ) -> int:
        """Validate uniqueness, hash the password, and create a student."""
        full_name = (full_name or "").strip()
        email = (email or "").strip().lower()
        student_number = (student_number or "").strip()
        program = (program or "").strip()

        if not all([
            full_name,
            email,
            password,
            student_number,
            program,
        ]):
            raise ValueError("All registration fields are required.")

        if academic_level < 1:
            raise ValueError("Academic level must be positive.")

        if self.user_repository.email_exists(db, email):
            raise DuplicateEmailError

        if self.user_repository.student_number_exists(
            db,
            student_number,
        ):
            raise DuplicateStudentNumberError

        now = datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )

        user = User(
            user_id=None,
            email=email,
            password_hash=generate_password_hash(password),
            full_name=full_name,
            role="STUDENT",
            is_active=True,
            created_at=now,
        )

        profile = StudentProfile(
            user_id=None,
            student_number=student_number,
            program=program,
            academic_level=academic_level,
        )

        return self.user_repository.create_student(
            db,
            user,
            profile,
        )
