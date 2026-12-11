from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class StudentDashboard:
    """Aggregated data required to render the student dashboard."""

    profile: dict[str, Any]
    current_semester: dict[str, Any] | None
    active_timetable: dict[str, Any] | None
    dashboard_stats: dict[str, Any]
    task_counts: dict[str, Any]
    recent_tasks: list[dict[str, Any]]
    courses: list[dict[str, Any]]
    weekly_schedule: list[dict[str, Any]]
    upcoming_assignments: list[dict[str, Any]]
