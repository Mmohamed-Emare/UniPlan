import unittest

from werkzeug.security import check_password_hash

from admin_user_test_support import create_admin_user_db
from app.repositories.user_repository import UserRepository
from app.services.admin_user_service import AdminUserService


class AdminUserServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = create_admin_user_db()
        self.repository = UserRepository()
        self.service = AdminUserService(self.repository)

    def tearDown(self):
        self.db.close()

    def test_users_page_applies_search_role_and_status_filters(self):
        page = self.service.get_users_page(
            self.db,
            {
                "q": "  ta@example.test  ",
                "role": "ta",
                "status": "active",
            },
        )

        self.assertEqual(page.search_query, "ta@example.test")
        self.assertEqual(page.role_filter, "TA")
        self.assertEqual(page.status_filter, "ACTIVE")
        self.assertEqual(page.total_users, 5)
        self.assertEqual(len(page.users), 1)
        self.assertEqual(page.users[0]["user_id"], 2)

    def test_users_page_normalizes_invalid_filters_and_query_length(self):
        long_query = "x" * 120

        page = self.service.get_users_page(
            self.db,
            {
                "q": long_query,
                "role": "UNKNOWN",
                "status": "UNKNOWN",
            },
        )

        self.assertEqual(len(page.search_query), 100)
        self.assertEqual(page.role_filter, "ALL")
        self.assertEqual(page.status_filter, "ALL")
        self.assertEqual(page.total_users, 5)

    def test_create_staff_user_hashes_password_and_normalizes_values(self):
        result = self.service.create_staff_user(
            self.db,
            full_name="  New TA  ",
            email="  NEW.TA@EXAMPLE.TEST  ",
            role=" ta ",
            password="A-Long-Password-123",
            confirm_password="A-Long-Password-123",
        )

        self.assertEqual(result.status, "created")
        self.assertEqual(result.role, "TA")
        self.assertIsNotNone(result.user_id)

        row = self.db.execute(
            """
            SELECT email, full_name, role, is_active,
                   password_hash, created_at
            FROM USER
            WHERE user_id = ?
            """,
            (result.user_id,),
        ).fetchone()

        self.assertEqual(row["email"], "new.ta@example.test")
        self.assertEqual(row["full_name"], "New TA")
        self.assertEqual(row["role"], "TA")
        self.assertEqual(row["is_active"], 1)
        self.assertTrue(
            check_password_hash(
                row["password_hash"],
                "A-Long-Password-123",
            )
        )
        self.assertNotEqual(
            row["password_hash"],
            "A-Long-Password-123",
        )
        self.assertTrue(row["created_at"])

    def test_create_staff_user_rejects_invalid_role(self):
        result = self.service.create_staff_user(
            self.db,
            full_name="New User",
            email="new@example.test",
            role="STUDENT",
            password="A-Long-Password-123",
            confirm_password="A-Long-Password-123",
        )

        self.assertEqual(result.status, "invalid_role")

    def test_create_staff_user_rejects_invalid_name(self):
        result = self.service.create_staff_user(
            self.db,
            full_name=" " * 3,
            email="new@example.test",
            role="TA",
            password="A-Long-Password-123",
            confirm_password="A-Long-Password-123",
        )

        self.assertEqual(result.status, "invalid_name")

    def test_create_staff_user_rejects_invalid_email(self):
        result = self.service.create_staff_user(
            self.db,
            full_name="New User",
            email="not-an-email",
            role="TA",
            password="A-Long-Password-123",
            confirm_password="A-Long-Password-123",
        )

        self.assertEqual(result.status, "invalid_email")

    def test_create_staff_user_rejects_short_password(self):
        result = self.service.create_staff_user(
            self.db,
            full_name="New User",
            email="new@example.test",
            role="TA",
            password="short",
            confirm_password="short",
        )

        self.assertEqual(result.status, "short_password")

    def test_create_staff_user_rejects_password_mismatch(self):
        result = self.service.create_staff_user(
            self.db,
            full_name="New User",
            email="new@example.test",
            role="TA",
            password="A-Long-Password-123",
            confirm_password="A-Different-Password-123",
        )

        self.assertEqual(result.status, "password_mismatch")

    def test_create_staff_user_rejects_duplicate_email_case_insensitively(self):
        result = self.service.create_staff_user(
            self.db,
            full_name="Another TA",
            email="TA@EXAMPLE.TEST",
            role="TA",
            password="A-Long-Password-123",
            confirm_password="A-Long-Password-123",
        )

        self.assertEqual(result.status, "duplicate_email")

    def test_toggle_user_status_rejects_own_account(self):
        result = self.service.toggle_user_status(
            self.db,
            user_id=1,
            current_admin_id=1,
        )

        self.assertEqual(result.status, "own_account")

        row = self.db.execute(
            "SELECT is_active FROM USER WHERE user_id = 1"
        ).fetchone()

        self.assertEqual(row["is_active"], 1)

    def test_toggle_user_status_cannot_deactivate_last_active_admin(self):
        result = self.service.toggle_user_status(
            self.db,
            user_id=1,
            current_admin_id=2,
        )

        self.assertEqual(result.status, "last_admin")

        row = self.db.execute(
            "SELECT is_active FROM USER WHERE user_id = 1"
        ).fetchone()

        self.assertEqual(row["is_active"], 1)

    def test_toggle_user_status_deactivates_and_reactivates_account(self):
        deactivated = self.service.toggle_user_status(
            self.db,
            user_id=2,
            current_admin_id=1,
        )

        self.assertEqual(deactivated.status, "deactivated")
        self.assertEqual(deactivated.full_name, "TA One")
        self.assertFalse(deactivated.is_active)

        reactivated = self.service.toggle_user_status(
            self.db,
            user_id=2,
            current_admin_id=1,
        )

        self.assertEqual(reactivated.status, "activated")
        self.assertTrue(reactivated.is_active)

    def test_toggle_user_status_returns_not_found_for_unknown_user(self):
        result = self.service.toggle_user_status(
            self.db,
            user_id=999999,
            current_admin_id=1,
        )

        self.assertEqual(result.status, "not_found")


if __name__ == "__main__":
    unittest.main()
