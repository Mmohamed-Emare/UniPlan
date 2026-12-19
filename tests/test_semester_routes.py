import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.config import Config


class SemesterRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_semester_routes_"
        )

        self.database_path = (
            Path(self.temp_dir.name) / "semester_routes_test.db"
        )

        source_path = Path(Config.DATABASE_PATH).resolve()

        source = sqlite3.connect(
            f"{source_path.as_uri()}?mode=ro",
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
            admin = db.execute(
                """
                SELECT user_id
                FROM USER
                WHERE role = 'ADMIN'
                  AND is_active = 1
                LIMIT 1
                """
            ).fetchone()

            self.assertIsNotNone(admin)
            self.admin_id = admin["user_id"]

            db.execute(
                """
                INSERT INTO SEMESTER (
                    code,
                    name,
                    start_date,
                    end_date,
                    is_current
                )
                VALUES (?, ?, ?, ?, 0)
                """,
                (
                    "MVC-TARGET-SEM",
                    "MVC Target Semester",
                    "2090-01-01",
                    "2090-05-30",
                ),
            )

            db.commit()

            target = db.execute(
                """
                SELECT semester_id
                FROM SEMESTER
                WHERE code = 'MVC-TARGET-SEM'
                """
            ).fetchone()

            self.target_semester_id = target["semester_id"]

            current = db.execute(
                """
                SELECT semester_id
                FROM SEMESTER
                WHERE is_current = 1
                LIMIT 1
                """
            ).fetchone()

            self.assertIsNotNone(current)
            self.current_semester_id = current["semester_id"]

        finally:
            db.close()

        self._login(self.admin_id)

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

    @staticmethod
    def valid_form(**overrides):
        values = {
            "code": "MVC-CREATED-SEM",
            "name": "MVC Created Semester",
            "start_date": "2028-01-01",
            "end_date": "2028-05-30",
        }
        values.update(overrides)
        return values

    def test_admin_can_open_semester_page(self):
        response = self.client.get("/admin/semesters")

        self.assertEqual(response.status_code, 200)

    def test_admin_can_create_semester(self):
        response = self.client.post(
            "/admin/semesters/create",
            data=self.valid_form(),
        )

        self.assertEqual(response.status_code, 302)

        db = self._connect()
        try:
            row = db.execute(
                """
                SELECT name, is_current
                FROM SEMESTER
                WHERE code = 'MVC-CREATED-SEM'
                """
            ).fetchone()

            self.assertIsNotNone(row)
            self.assertEqual(row["name"], "MVC Created Semester")
            self.assertEqual(row["is_current"], 0)
        finally:
            db.close()

    def test_admin_cannot_create_duplicate_semester_code(self):
        db = self._connect()
        try:
            existing = db.execute(
                """
                SELECT code
                FROM SEMESTER
                LIMIT 1
                """
            ).fetchone()
            existing_code = existing["code"]

            before = db.execute(
                "SELECT COUNT(*) AS total FROM SEMESTER"
            ).fetchone()["total"]
        finally:
            db.close()

        response = self.client.post(
            "/admin/semesters/create",
            data=self.valid_form(code=existing_code),
        )

        self.assertEqual(response.status_code, 302)

        db = self._connect()
        try:
            after = db.execute(
                "SELECT COUNT(*) AS total FROM SEMESTER"
            ).fetchone()["total"]
            self.assertEqual(after, before)
        finally:
            db.close()

    def test_admin_can_update_semester(self):
        response = self.client.post(
            f"/admin/semesters/{self.target_semester_id}/update",
            data=self.valid_form(
                code="MVC-UPDATED-SEM",
                name="MVC Updated Semester",
            ),
        )

        self.assertEqual(response.status_code, 302)

        db = self._connect()
        try:
            row = db.execute(
                """
                SELECT code, name
                FROM SEMESTER
                WHERE semester_id = ?
                """,
                (self.target_semester_id,),
            ).fetchone()

            self.assertEqual(row["code"], "MVC-UPDATED-SEM")
            self.assertEqual(row["name"], "MVC Updated Semester")
        finally:
            db.close()

    def test_invalid_semester_dates_are_not_persisted(self):
        db = self._connect()
        try:
            before = db.execute(
                "SELECT COUNT(*) AS total FROM SEMESTER"
            ).fetchone()["total"]
        finally:
            db.close()

        response = self.client.post(
            "/admin/semesters/create",
            data=self.valid_form(
                start_date="2028-06-01",
                end_date="2028-05-01",
            ),
        )

        self.assertEqual(response.status_code, 302)

        db = self._connect()
        try:
            after = db.execute(
                "SELECT COUNT(*) AS total FROM SEMESTER"
            ).fetchone()["total"]
            self.assertEqual(after, before)
        finally:
            db.close()

    def test_admin_can_change_current_semester(self):
        response = self.client.post(
            (
                f"/admin/semesters/{self.target_semester_id}"
                "/set-current"
            )
        )

        self.assertEqual(response.status_code, 302)

        db = self._connect()
        try:
            current_rows = db.execute(
                """
                SELECT semester_id
                FROM SEMESTER
                WHERE is_current = 1
                """
            ).fetchall()

            self.assertEqual(len(current_rows), 1)
            self.assertEqual(
                current_rows[0]["semester_id"],
                self.target_semester_id,
            )
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
