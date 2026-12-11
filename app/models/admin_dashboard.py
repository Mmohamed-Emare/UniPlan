from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class AdminDashboardData:
    """Data required to render the Admin Dashboard."""

    stats: dict[str, int]
    current_semester: dict[str, Any] | None
    recent_users: list[dict[str, Any]]
