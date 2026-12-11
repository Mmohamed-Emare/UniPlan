from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class AdminUsersPage:
    """Filtered user data displayed on the Admin Users page."""

    users: list[dict[str, Any]]
    total_users: int
    search_query: str
    role_filter: str
    status_filter: str


@dataclass(frozen=True, slots=True)
class AdminUserCreationResult:
    """Outcome of an Admin staff-account creation request."""

    status: str
    role: str
    user_id: int | None = None


@dataclass(frozen=True, slots=True)
class AdminUserStatusResult:
    """Outcome of an Admin account-status change."""

    status: str
    full_name: str | None = None
    is_active: bool | None = None
