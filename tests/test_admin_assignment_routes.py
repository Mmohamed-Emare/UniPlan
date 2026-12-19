import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.config import Config


class AdminAssignmentRouteIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="uniplan_admin_assignments_"
        )

        self.database_path = (
            Path(self.temp_dir.name) / "admin_assignments_test.db"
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
                LIMIT 1
            """).fetchone()

            student = db.execute("""
                SELECT user_id
                FROM USER
                WHERE role = 'STUDENT'
                  AND is_active = 1
                LIMIT 1
            """).fetchone()

            staff = db.execute("""
                SELECT user_id, role
                FROM USER
                WHERE role IN ('TA', 'INSTRUCTOR')
                  AND is_active = 1
                ORDER BY role, user_id
                LIMIT 1
            """).fetchone()

            semester = db.execute("""
                SELECT semester_id
                FROM SEMESTER
                WHERE is_current = 1
                LIMIT 1
            """).fetchone()

            self.assertIsNotNone(admin)
            self.assertIsNotNone(student)
            self.assertIsNotNone(staff)
            self.assertIsNotNone(semester)

            self.admin_id = admin["user_id"]
            self.student_id = student["user_id"]
            self.staff_id = staff["user_id"]
            self.staff_role = staff["role"]
            self.semester_id = semester["semester_id"]

            candidate = db.execute("""
                SELECT
                    s.section_id,
                    s.course_id,
                    s.semester_id

                FROM SECTION s

                JOIN COURSE c
                    ON c.course_id = s.course_id

                WHERE s.semester_id = ?
                  AND s.is_active = 1
                  AND c.is_active = 1

                  AND EXISTS (
                      SELECT 1
                      FROM SECTION_STAFF_ASSIGNMENT existing_assignment
                      WHERE existing_assignment.section_id = s.section_id
                  )

                  AND NOT EXISTS (
                      SELECT 1
                      FROM SECTION_STAFF_ASSIGNMENT existing
                      WHERE existing.section_id = s.section_id
                        AND existing.user_id = ?
                        AND existing.staff_role = ?
                  )

                ORDER BY s.section_id
                LIMIT 1
            """, (
                self.semester_id,
                self.staff_id,
                self.staff_role,
            )).fetchone()

            self.assertIsNotNone(candidate)

            self.section_id = candidate["section_id"]
            self.course_id = candidate["course_id"]

            existing_assignment = db.execute("""
                SELECT assignment_id
                FROM SECTION_STAFF_ASSIGNMENT
                WHERE section_id = ?
                ORDER BY assignment_id
                LIMIT 1
            """, (self.section_id,)).fetchone()

            self.assertIsNotNone(existing_assignment)
            self.existing_assignment_id = (
                existing_assignment["assignment_id"]
            )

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

    # --------------------------------------------------------
    # Authorization and page display
    # --------------------------------------------------------

    def test_admin_can_open_staff_assignments_page(self):
        self._login(self.admin_id)

        response = self.client.get("/admin/assignments")

        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)

        self.assertIn("Staff Assignments", page)
        self.assertIn("Assign Staff to a Section", page)

    def test_admin_page_preserves_filters(self):
        self._login(self.admin_id)

        response = self.client.get(
            "/admin/assignments"
            f"?semester_id={self.semester_id}"
            f"&course_id={self.course_id}"
            f"&role={self.staff_role}"
        )

        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)

        self.assertIn("Staff Assignments", page)

    def test_student_cannot_open_admin_assignments_page(self):
        self._login(self.student_id)

        response = self.client.get("/admin/assignments")

        self.assertEqual(response.status_code, 403)

    def test_staff_cannot_open_admin_assignments_page(self):
        self._login(self.staff_id)

        response = self.client.get("/admin/assignments")

        self.assertEqual(response.status_code, 403)

    # --------------------------------------------------------
    # Create staff assignment
    # --------------------------------------------------------

    def test_admin_can_assign_staff_to_section(self):
        self._login(self.admin_id)

        response = self.client.post(
            "/admin/assignments/create",
            data={
                "section_id": str(self.section_id),
                "user_id": str(self.staff_id),
                "staff_role": self.staff_role,
                "is_primary": "0",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "was assigned to the section successfully.",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            created = db.execute("""
                SELECT assignment_id
                FROM SECTION_STAFF_ASSIGNMENT
                WHERE section_id = ?
                  AND user_id = ?
                  AND staff_role = ?
            """, (
                self.section_id,
                self.staff_id,
                self.staff_role,
            )).fetchone()
        finally:
            db.close()

        self.assertIsNotNone(created)

    def test_admin_cannot_create_duplicate_staff_assignment(self):
        db = self._connect()
        try:
            db.execute("""
                INSERT INTO SECTION_STAFF_ASSIGNMENT (
                    section_id,
                    user_id,
                    staff_role,
                    is_primary
                )
                VALUES (?, ?, ?, 0)
            """, (
                self.section_id,
                self.staff_id,
                self.staff_role,
            ))
            db.commit()
        finally:
            db.close()

        self._login(self.admin_id)

        response = self.client.post(
            "/admin/assignments/create",
            data={
                "section_id": str(self.section_id),
                "user_id": str(self.staff_id),
                "staff_role": self.staff_role,
                "is_primary": "0",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "already assigned to this section",
            response.get_data(as_text=True),
        )

    # --------------------------------------------------------
    # Remove staff assignment
    # --------------------------------------------------------

    def test_admin_can_remove_staff_assignment(self):
        self._login(self.admin_id)

        response = self.client.post(
            f"/admin/assignments/{self.existing_assignment_id}/remove",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "was removed from",
            response.get_data(as_text=True),
        )

        db = self._connect()
        try:
            remaining = db.execute("""
                SELECT 1
                FROM SECTION_STAFF_ASSIGNMENT
                WHERE assignment_id = ?
            """, (self.existing_assignment_id,)).fetchone()
        finally:
            db.close()

        self.assertIsNone(remaining)

    def test_admin_remove_unknown_assignment_returns_404(self):
        self._login(self.admin_id)

        response = self.client.post(
            "/admin/assignments/999999/remove",
        )

        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
