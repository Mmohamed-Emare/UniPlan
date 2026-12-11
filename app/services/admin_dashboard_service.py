import sqlite3

from app.models.admin_dashboard import AdminDashboardData
from app.repositories.admin_dashboard_repository import (
    AdminDashboardRepository,
)


class AdminDashboardService:
    """Coordinates the data displayed on the Admin Dashboard."""

    def __init__(
        self,
        dashboard_repository: AdminDashboardRepository,
    ):
        self.dashboard_repository = dashboard_repository

    def build_dashboard(
        self,
        db: sqlite3.Connection,
    ) -> AdminDashboardData:
        repository = self.dashboard_repository

        return AdminDashboardData(
            stats=repository.get_stats(db),
            current_semester=repository.get_current_semester(db),
            recent_users=repository.list_recent_users(db),
        )
