from datetime import datetime, timedelta, timezone
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.config import Config


class AdminAcademicRecordRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_admin_academic_records_"
        )

        self.database_path = (
            Path(self.temp_dir.name) / "academic_records_test.db"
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
                SELECT u.user_id
                FROM USER u
                JOIN STUDENT_PROFILE sp
                    ON sp.user_id = u.user_id
                WHERE u.role = 'STUDENT'
                ORDER BY u.user_id
                LIMIT 1
            """).fetchone()

            course = db.execute("""
                SELECT course_id
                FROM COURSE
                ORDER BY course_id
                LIMIT 1
            """).fetchone()

            semester = db.execute("""
                SELECT semester_id
                FROM SEMESTER
                ORDER BY semester_id
                LIMIT 1
            """).fetchone()

            self.assertIsNotNone(admin)
            self.assertIsNotNone(student)
            self.assertIsNotNone(course)
            self.assertIsNotNone(semester)

            self.admin_id = admin["user_id"]
            self.student_id = student["user_id"]
            self.course_id = course["course_id"]
            self.semester_id = semester["semester_id"]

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

    def _record_count(self):
        db = self._connect()
        try:
            return db.execute(
                "SELECT COUNT(*) AS total "
                "FROM STUDENT_COMPLETED_COURSE"
            ).fetchone()["total"]
        finally:
            db.close()

    def _post_record(self, status="PASSED", completed_at="2020-01-01"):
        return self.client.post(
            "/admin/academic-records/create",
            data={
                "student_id": str(self.student_id),
                "course_id": str(self.course_id),
                "semester_id": str(self.semester_id),
                "completion_status": status,
                "completed_at": completed_at,
            },
            follow_redirects=True,
        )

    def test_admin_can_open_academic_records_page(self):
        self._login(self.admin_id)

        response = self.client.get("/admin/academic-records")

        self.assertEqual(response.status_code, 200)

    def test_admin_can_filter_academic_records_page(self):
        self._login(self.admin_id)

        response = self.client.get(
            "/admin/academic-records"
            f"?student_id={self.student_id}"
            f"&course_id={self.course_id}"
            f"&semester_id={self.semester_id}"
            "&status=PASSED"
        )

        self.assertEqual(response.status_code, 200)

    def test_student_cannot_open_academic_records_page(self):
        db = self._connect()
        try:
            student = db.execute("""
                SELECT user_id
                FROM USER
                WHERE role = 'STUDENT'
                  AND is_active = 1
                ORDER BY user_id
                LIMIT 1
            """).fetchone()
        finally:
            db.close()

        self._login(student["user_id"])

        response = self.client.get("/admin/academic-records")

        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_passed_academic_record(self):
        self._login(self.admin_id)

        response = self._post_record("PASSED", "2020-01-01")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "PASSED result recorded for",
            response.get_data(as_text=True),
        )
        self.assertIn(
            "This attempt can satisfy the course prerequisite.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            record = db.execute("""
                SELECT completion_status, completed_at
                FROM STUDENT_COMPLETED_COURSE
                WHERE student_id = ?
                  AND course_id = ?
                  AND semester_id = ?
                  AND completed_at = ?
                ORDER BY completion_id DESC
                LIMIT 1
            """, (
                self.student_id,
                self.course_id,
                self.semester_id,
                "2020-01-01T00:00:00+00:00",
            )).fetchone()
        finally:
            db.close()

        self.assertIsNotNone(record)
        self.assertEqual(record["completion_status"], "PASSED")

    def test_admin_can_create_failed_academic_record(self):
        self._login(self.admin_id)

        response = self._post_record("FAILED", "2020-01-02")

        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)

        self.assertIn("FAILED result recorded for", page)
        self.assertIn(
            "do not satisfy prerequisites.",
            page,
        )

        db = self._connect()
        try:
            record = db.execute("""
                SELECT completion_status
                FROM STUDENT_COMPLETED_COURSE
                WHERE student_id = ?
                  AND course_id = ?
                  AND semester_id = ?
                  AND completed_at = ?
                ORDER BY completion_id DESC
                LIMIT 1
            """, (
                self.student_id,
                self.course_id,
                self.semester_id,
                "2020-01-02T00:00:00+00:00",
            )).fetchone()
        finally:
            db.close()

        self.assertIsNotNone(record)
        self.assertEqual(record["completion_status"], "FAILED")

    def test_future_completion_date_is_rejected(self):
        self._login(self.admin_id)

        future_date = (
            datetime.now(timezone.utc).date()
            + timedelta(days=1)
        ).isoformat()

        before = self._record_count()

        response = self._post_record("PASSED", future_date)

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "The completion date cannot be in the future.",
            response.get_data(as_text=True),
        )
        self.assertEqual(self._record_count(), before)

    def test_invalid_student_selection_is_rejected(self):
        self._login(self.admin_id)

        response = self.client.post(
            "/admin/academic-records/create",
            data={
                "student_id": str(self.admin_id),
                "course_id": str(self.course_id),
                "semester_id": str(self.semester_id),
                "completion_status": "PASSED",
                "completed_at": "2020-01-01",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "The selected account is not a valid student",
            response.get_data(as_text=True),
        )


if __name__ == "__main__":
    unittest.main()
