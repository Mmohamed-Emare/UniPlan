import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.config import Config


class AdminCoreRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_admin_core_"
        )

        self.database_path = (
            Path(self.temp_dir.name) / "admin_core_test.db"
        )

        source = sqlite3.connect(
            f"{Path(Config.DATABASE_PATH).resolve().as_uri()}?mode=ro",
            uri=True,
        )
        destination = sqlite3.connect(str(self.database_path))

        try:
            source.backup(destination)
        finally:
            source.close()
            destination.close()

        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
            DATABASE_PATH=str(self.database_path),
        )

        self.client = self.app.test_client()

        db = self._connect()

        try:
            admin = db.execute("""
                SELECT user_id
                FROM USER
                WHERE role = 'ADMIN'
                  AND is_active = 1
                ORDER BY user_id
                LIMIT 1
            """).fetchone()

            student = db.execute("""
                SELECT user_id
                FROM USER
                WHERE role = 'STUDENT'
                  AND is_active = 1
                ORDER BY user_id
                LIMIT 1
            """).fetchone()

            staff = db.execute("""
                SELECT user_id, role, full_name, is_active
                FROM USER
                WHERE role IN ('TA', 'INSTRUCTOR')
                  AND is_active = 1
                ORDER BY user_id
                LIMIT 1
            """).fetchone()

            self.assertIsNotNone(admin)
            self.assertIsNotNone(student)
            self.assertIsNotNone(staff)

            self.admin_id = admin["user_id"]
            self.student_id = student["user_id"]
            self.staff_id = staff["user_id"]
            self.staff_role = staff["role"]
            self.staff_name = staff["full_name"]

        finally:
            db.close()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _connect(self):
        db = sqlite3.connect(str(self.database_path))
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def _login(self, user_id):
        with self.client.session_transaction() as session:
            session.clear()
            session["user_id"] = user_id
            session["server_run_id"] = (
                self.app.config["SERVER_RUN_ID"]
            )

    def test_admin_can_open_dashboard(self):
        self._login(self.admin_id)

        response = self.client.get("/admin/dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Recently Registered Accounts",
            response.get_data(as_text=True),
        )

    def test_admin_can_open_filtered_users_page(self):
        self._login(self.admin_id)

        response = self.client.get(
            "/admin/users"
            f"?q={self.staff_role.lower()}"
            f"&role={self.staff_role}"
            "&status=ACTIVE"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            self.staff_name,
            response.get_data(as_text=True),
        )

    def test_admin_can_create_staff_account(self):
        self._login(self.admin_id)

        response = self.client.post(
            "/admin/users/create",
            data={
                "full_name": "MVC Test Staff",
                "email": "mvc-admin-created@example.test",
                "role": "TA",
                "password": "A-Long-Password-123",
                "confirm_password": "A-Long-Password-123",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "TA account created successfully.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            created = db.execute("""
                SELECT user_id, role, is_active, password_hash
                FROM USER
                WHERE email = ?
            """, ("mvc-admin-created@example.test",)).fetchone()
        finally:
            db.close()

        self.assertIsNotNone(created)
        self.assertEqual(created["role"], "TA")
        self.assertEqual(created["is_active"], 1)
        self.assertNotEqual(
            created["password_hash"],
            "A-Long-Password-123",
        )

    def test_admin_can_toggle_staff_account_status(self):
        self._login(self.admin_id)

        before_db = self._connect()
        try:
            before = before_db.execute(
                "SELECT is_active FROM USER WHERE user_id = ?",
                (self.staff_id,),
            ).fetchone()["is_active"]
        finally:
            before_db.close()

        response = self.client.post(
            f"/admin/users/{self.staff_id}/toggle-status",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)

        expected_label = (
            "deactivated" if before else "activated"
        )
        self.assertIn(
            f"was {expected_label}.",
            response.get_data(as_text=True),
        )

        after_db = self._connect()
        try:
            after = after_db.execute(
                "SELECT is_active FROM USER WHERE user_id = ?",
                (self.staff_id,),
            ).fetchone()["is_active"]
        finally:
            after_db.close()

        self.assertEqual(after, 0 if before else 1)

    def test_student_cannot_open_admin_users_page(self):
        self._login(self.student_id)

        response = self.client.get("/admin/users")

        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
