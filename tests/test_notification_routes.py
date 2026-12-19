import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app


class NotificationRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        source_db = Path(
            os.environ.get(
                "DATABASE_PATH",
                "app/database/uniplan_test.db",
            )
        )

        if not source_db.exists():
            self.fail(f"Test database not found: {source_db}")

        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "notifications_test.db"
        shutil.copy2(source_db, self.db_path)

        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
            DATABASE_PATH=str(self.db_path),
        )

        with sqlite3.connect(self.db_path) as db:
            student = db.execute("""
                SELECT u.user_id
                FROM USER u
                JOIN STUDENT_PROFILE sp ON sp.user_id = u.user_id
                WHERE u.role = 'STUDENT'
                  AND u.is_active = 1
                LIMIT 1
            """).fetchone()

            if student is None:
                self.fail("The test database has no active student.")

            staff = db.execute("""
                SELECT user_id
                FROM USER
                WHERE role IN ('TA', 'INSTRUCTOR', 'ADMIN')
                  AND is_active = 1
                LIMIT 1
            """).fetchone()

            other_student = db.execute("""
                SELECT u.user_id
                FROM USER u
                JOIN STUDENT_PROFILE sp ON sp.user_id = u.user_id
                WHERE u.role = 'STUDENT'
                  AND u.is_active = 1
                  AND u.user_id != ?
                LIMIT 1
            """, (student[0],)).fetchone()

        self.student_id = student[0]
        self.staff_id = staff[0] if staff else None
        self.other_student_id = (
            other_student[0] if other_student else None
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def login_as(self, user_id):
        with self.client.session_transaction() as session:
            session["user_id"] = user_id
            session["server_run_id"] = self.app.config["SERVER_RUN_ID"]

    def create_sent_notification(self, student_id, notification_type):
        with sqlite3.connect(self.db_path) as db:
            cursor = db.execute("""
                INSERT INTO NOTIFICATION (
                    student_id,
                    title,
                    message,
                    notification_type,
                    related_entity_type,
                    related_entity_id,
                    scheduled_at,
                    sent_at,
                    status,
                    channel,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'SENT', 'IN_APP', ?)
            """, (
                student_id,
                "Test notification",
                "Notification route integration test.",
                notification_type,
                "PERSONAL_TASK",
                900000 + student_id,
                "2026-12-19T09:00",
                "2026-12-19T09:00",
                "2026-12-19T08:00",
            ))

            db.commit()
            return cursor.lastrowid

    def get_notification(self, notification_id):
        with sqlite3.connect(self.db_path) as db:
            return db.execute("""
                SELECT student_id, status, sent_at, read_at
                FROM NOTIFICATION
                WHERE notification_id = ?
            """, (notification_id,)).fetchone()

    def test_unauthenticated_user_is_redirected_to_login(self):
        response = self.client.get("/notifications/")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_student_can_open_notification_center(self):
        self.login_as(self.student_id)

        response = self.client.get("/notifications/")

        self.assertEqual(response.status_code, 200)

    def test_non_student_cannot_open_notification_center(self):
        if self.staff_id is None:
            self.skipTest("No active non-student account exists.")

        self.login_as(self.staff_id)

        response = self.client.get("/notifications/")

        self.assertEqual(response.status_code, 403)

    def test_student_can_mark_own_notification_as_read(self):
        notification_id = self.create_sent_notification(
            self.student_id,
            "ROUTE_TEST_OWN_READ",
        )
        self.login_as(self.student_id)

        response = self.client.post(
            f"/notifications/{notification_id}/read"
        )

        self.assertEqual(response.status_code, 302)

        row = self.get_notification(notification_id)

        self.assertEqual(row[0], self.student_id)
        self.assertEqual(row[1], "READ")
        self.assertIsNotNone(row[3])

    def test_student_cannot_mark_another_students_notification_as_read(self):
        if self.other_student_id is None:
            self.skipTest("No second active student exists.")

        notification_id = self.create_sent_notification(
            self.other_student_id,
            "ROUTE_TEST_OTHER_READ",
        )
        self.login_as(self.student_id)

        response = self.client.post(
            f"/notifications/{notification_id}/read"
        )

        self.assertEqual(response.status_code, 302)

        row = self.get_notification(notification_id)

        self.assertEqual(row[0], self.other_student_id)
        self.assertEqual(row[1], "SENT")
        self.assertIsNone(row[3])

    def test_mark_all_as_read_only_affects_current_student(self):
        own_notification_id = self.create_sent_notification(
            self.student_id,
            "ROUTE_TEST_MARK_ALL_OWN",
        )

        if self.other_student_id is None:
            self.skipTest("No second active student exists.")

        other_notification_id = self.create_sent_notification(
            self.other_student_id,
            "ROUTE_TEST_MARK_ALL_OTHER",
        )

        self.login_as(self.student_id)

        response = self.client.post("/notifications/read-all")

        self.assertEqual(response.status_code, 302)

        own_row = self.get_notification(own_notification_id)
        other_row = self.get_notification(other_notification_id)

        self.assertEqual(own_row[1], "READ")
        self.assertIsNotNone(own_row[3])

        self.assertEqual(other_row[1], "SENT")
        self.assertIsNone(other_row[3])


if __name__ == "__main__":
    unittest.main()
