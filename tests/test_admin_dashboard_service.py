import unittest

from admin_dashboard_test_support import create_admin_dashboard_db
from app.repositories.admin_dashboard_repository import (
    AdminDashboardRepository,
)
from app.services.admin_dashboard_service import AdminDashboardService


class AdminDashboardServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = create_admin_dashboard_db()
        self.repository = AdminDashboardRepository()
        self.service = AdminDashboardService(self.repository)

    def tearDown(self):
        self.db.close()

    def test_dashboard_builds_all_original_statistics(self):
        dashboard = self.service.build_dashboard(self.db)

        self.assertEqual(
            dashboard.stats,
            {
                "total_users": 5,
                "active_users": 4,
                "students": 2,
                "tas": 1,
                "instructors": 1,
                "admins": 1,
                "faculties": 2,
                "departments": 3,
                "majors": 2,
                "courses": 2,
                "sections": 2,
                "rooms": 1,
                "staff_assignments": 3,
                "completed_course_records": 4,
            },
        )

    def test_dashboard_returns_current_semester_and_eight_recent_users(self):
        dashboard = self.service.build_dashboard(self.db)

        self.assertEqual(
            dashboard.current_semester["semester_id"],
            1,
        )
        self.assertEqual(
            dashboard.current_semester["code"],
            "FALL-TEST",
        )
        self.assertEqual(len(dashboard.recent_users), 5)
        self.assertEqual(
            dashboard.recent_users[0]["user_id"],
            5,
        )

    def test_dashboard_supports_no_current_semester(self):
        self.db.execute(
            "UPDATE SEMESTER SET is_current = 0"
        )
        self.db.commit()

        dashboard = self.service.build_dashboard(self.db)

        self.assertIsNone(dashboard.current_semester)


if __name__ == "__main__":
    unittest.main()
