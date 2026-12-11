from datetime import datetime, timezone
from collections.abc import Mapping
import sqlite3

from werkzeug.security import generate_password_hash

from app.models.admin_user import (
    AdminUserCreationResult,
    AdminUsersPage,
    AdminUserStatusResult,
)
from app.repositories.user_repository import UserRepository


class AdminUserService:
    """Contains the business rules for Admin user management."""

    MANAGED_STAFF_ROLES = {"TA", "INSTRUCTOR"}
    FILTER_ROLES = {"STUDENT", "TA", "INSTRUCTOR", "ADMIN"}

    def __init__(self, user_repository: UserRepository):
        self.user_repository = user_repository

    def get_users_page(
        self,
        db: sqlite3.Connection,
        query_params: Mapping,
    ) -> AdminUsersPage:
        search_query = (
            query_params.get("q", "").strip()[:100]
        )

        role_filter = (
            query_params.get("role", "ALL").strip().upper()
        )

        status_filter = (
            query_params.get("status", "ALL").strip().upper()
        )

        if role_filter not in self.FILTER_ROLES | {"ALL"}:
            role_filter = "ALL"

        if status_filter not in {"ALL", "ACTIVE", "INACTIVE"}:
            status_filter = "ALL"

        users = self.user_repository.list_admin_users(
            db,
            search_query=search_query,
            role_filter=role_filter,
            status_filter=status_filter,
        )

        total_users = self.user_repository.count_users(db)

        return AdminUsersPage(
            users=users,
            total_users=total_users,
            search_query=search_query,
            role_filter=role_filter,
            status_filter=status_filter,
        )

    def create_staff_user(
        self,
        db: sqlite3.Connection,
        *,
        full_name: str,
        email: str,
        role: str,
        password: str,
        confirm_password: str,
    ) -> AdminUserCreationResult:
        full_name = (full_name or "").strip()
        email = (email or "").strip().lower()
        role = (role or "").strip().upper()
        password = password or ""
        confirm_password = confirm_password or ""

        if role not in self.MANAGED_STAFF_ROLES:
            return AdminUserCreationResult("invalid_role", role)

        if not full_name or len(full_name) > 150:
            return AdminUserCreationResult("invalid_name", role)

        if (
            not email
            or len(email) > 254
            or "@" not in email
            or email.startswith("@")
            or email.endswith("@")
        ):
            return AdminUserCreationResult("invalid_email", role)

        if len(password) < 12:
            return AdminUserCreationResult("short_password", role)

        if password != confirm_password:
            return AdminUserCreationResult("password_mismatch", role)

        try:
            with self.user_repository.transaction(db):
                if self.user_repository.email_exists(db, email):
                    return AdminUserCreationResult(
                        "duplicate_email",
                        role,
                    )

                created_at = datetime.now(timezone.utc).isoformat()
                password_hash = generate_password_hash(password)

                user_id = self.user_repository.create_staff_user(
                    db,
                    email=email,
                    password_hash=password_hash,
                    full_name=full_name,
                    role=role,
                    created_at=created_at,
                )

        except sqlite3.IntegrityError:
            return AdminUserCreationResult("integrity_error", role)

        return AdminUserCreationResult(
            status="created",
            role=role,
            user_id=user_id,
        )

    def toggle_user_status(
        self,
        db: sqlite3.Connection,
        user_id: int,
        current_admin_id: int,
    ) -> AdminUserStatusResult:
        with self.user_repository.transaction(db):
            target_user = (
                self.user_repository.get_user_for_status_change(
                    db,
                    user_id,
                )
            )

            if target_user is None:
                return AdminUserStatusResult("not_found")

            if target_user["user_id"] == current_admin_id:
                return AdminUserStatusResult("own_account")

            was_active = bool(target_user["is_active"])
            new_status = not was_active

            if (
                target_user["role"] == "ADMIN"
                and was_active
                and not new_status
                and self.user_repository.count_active_admins(db) <= 1
            ):
                return AdminUserStatusResult("last_admin")

            self.user_repository.update_user_status(
                db,
                user_id,
                new_status,
            )

        return AdminUserStatusResult(
            status="activated" if new_status else "deactivated",
            full_name=target_user["full_name"],
            is_active=new_status,
        )
