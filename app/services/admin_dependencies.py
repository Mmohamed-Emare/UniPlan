"""Shared services used by the Admin Controllers."""

from app.repositories.admin_dashboard_repository import (
    AdminDashboardRepository,
)
from app.repositories.user_repository import UserRepository
from app.services.admin_dashboard_service import AdminDashboardService
from app.services.admin_user_service import AdminUserService


admin_dashboard_repository = AdminDashboardRepository()
admin_dashboard_service = AdminDashboardService(
    admin_dashboard_repository
)

admin_user_repository = UserRepository()
admin_user_service = AdminUserService(admin_user_repository)


__all__ = [
    "admin_dashboard_repository",
    "admin_dashboard_service",
    "admin_user_repository",
    "admin_user_service",
]
